import argparse
import atexit
import json
import os
import select
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from assembler import parse_yo, assemble, to_yo, source_text, assembly_editable, build_patches, edit_target, image_bytes

ROOT = Path(__file__).resolve().parent
FRONT = ROOT / 'frontend'
LIMIT = 2_000_000
TIMEOUT = 8

class Simulator:
    def __init__(self):
        self.process = None
        self.tmp = None
        self.name = ''
        self.trace = []
        self.versions = []
        self.live = None
        self.display = None
        self.last_edit = None
        self.pending = None
        self.buffer = b''

    def close(self):
        if self.process:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None
        if self.tmp:
            self.tmp.cleanup()
            self.tmp = None
        self.buffer = b''
        self.live = self.display = None
        self.trace = []
        self.versions = []
        self.last_edit = None
        self.pending = None

    def receive(self):
        import time
        deadline = time.monotonic() + TIMEOUT
        while b'\n' not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.process.stdout],[],[],left)[0]:
                self.close()
                raise ValueError('Execution timed out. The program may contain an infinite loop. Reload the file to start a new session.')
            chunk = os.read(self.process.stdout.fileno(),65536)
            if not chunk:
                self.close()
                raise ValueError('The CPU process terminated. Reload the file.')
            self.buffer += chunk
            if len(self.buffer) > 32_000_000:
                self.close()
                raise ValueError('CPU response exceeded the size limit. Reload the file.')
        line,self.buffer = self.buffer.split(b'\n',1)
        result = json.loads(line)
        if result['event'] == 'error':
            raise ValueError(result.get('message','CPU error'))
        return result

    def command(self, command):
        if not self.process or self.process.poll() is not None:
            raise ValueError('Load a .yo file first')
        try:
            self.process.stdin.write((command+'\n').encode())
            self.process.stdin.flush()
        except BrokenPipeError:
            self.close()
            raise ValueError('The CPU process terminated. Reload the file.') from None
        return self.receive()

    def load(self, name, text):
        if not name.lower().endswith('.yo'):
            raise ValueError('Select a .yo file')
        rows = parse_yo(text)
        if not (ROOT/'cpu').is_file():
            raise ValueError('CPU binary not found. Run make in the repository root.')
        self.close()
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name)/'program.yo'
        path.write_text(text,encoding='utf-8')
        self.name = Path(name).name
        try:
            self.process = subprocess.Popen([str(ROOT/'cpu'),'--interactive',str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=None,bufsize=0)
            ready = self.receive()
        except Exception:
            self.close()
            raise
        self.versions = [(0,rows)]
        self.update(ready)
        return self.snapshot()

    def update(self, result):
        if 'steps' in result:
            start = result['from_step']
            self.trace[start:] = result['steps']
            self.live = result
        self.display = result

    def rows_at(self, step):
        return next(rows for start,rows in reversed(self.versions) if start <= step)

    def displayed_rows(self, step):
        if self.pending is not None and step == self.pending[0]:
            return self.pending[1]
        return self.rows_at(step)

    def resume(self, single_step):
        if self.pending is None:
            self.update(self.command('step' if single_step else 'run'))
            return
        target, rows, patches = self.pending
        if patches:
            cmd = ('patch_step' if single_step else 'patch') + ' ' + str(target) + ' ' + ' '.join(f'{a}:{b.hex()}' for a,b in patches)
        else:
            cmd = 'step' if single_step else 'run'
        result = self.command(cmd)
        self.versions.append((target+1,rows))
        self.pending = None
        self.update(result)

    def snapshot(self):
        if self.display is None:
            return {'loaded':False}
        d = self.display
        n = d['state_step']
        previous = self.command(f'view {n-1}')['state'] if n else None
        rows = self.displayed_rows(n)
        return {'loaded':True,'name':self.name,'step':n,'count':d['step_count'],'state':d['state'],'previous':previous,'flow':self.trace[n-1] if n else None,'live_stat':self.live['state']['stat'],'rows':[r.as_dict() for r in rows],'source':source_text(rows),'object':to_yo(rows),'assembly_editable':assembly_editable(rows),'last_edit':self.last_edit,'pending_edit':self.pending is not None and n == self.pending[0]}

    def action(self, action, body):
        if action == 'load':
            return self.load(body['name'],body['text'])
        if action == 'status':
            return self.snapshot()
        if self.display is None:
            raise ValueError('Load a .yo file first')
        n = self.display['state_step']
        count = self.display['step_count']
        self.last_edit = None
        if action == 'view':
            target = body['step']
            if type(target) is not int or not 0 <= target <= count:
                raise ValueError('Select a recorded step')
            self.update(self.command(f'view {target}'))
        elif action == 'next':
            if n < count:
                self.update(self.command(f'view {n+1}'))
            elif self.live['state']['stat'] == 1:
                self.resume(True)
        elif action == 'end':
            if self.live['state']['stat'] == 1:
                self.resume(False)
            else:
                self.update(self.command(f'view {count}'))
        elif action == 'patch':
            old = self.displayed_rows(n)
            new = assemble(body['text']) if body.get('mode') == 'assembly' else parse_yo(body['text'])
            if image_bytes(old) == image_bytes(new):
                if source_text(old) != source_text(new):
                    raise ValueError('No machine-code changes. Comment-only edits do not require re-execution.')
                raise ValueError('No program changes')
            fallback = count if self.live['state']['stat'] == 1 else max(0, count-1)
            n = edit_target(self.trace,self.versions,new,fallback)
            old = self.rows_at(n)
            patches, mode = build_patches(old,new)
            result = self.command(f'rewind_pause {n}')
            self.versions = [(s,r) for s,r in self.versions if s <= n]
            self.pending = (n,new,patches)
            self.last_edit = {'target':n,'executed':0}
            self.update(result)
        elif action == 'rewind':
            if self.display['state']['stat'] != 1:
                raise ValueError('Choose a step before the CPU stopped')
            if self.pending is not None and n == self.pending[0]:
                self.resume(False)
            else:
                result = self.command(f'rewind {n}')
                self.versions = [(s,r) for s,r in self.versions if s <= n]
                self.pending = None
                self.update(result)
        else:
            raise ValueError('Unknown action')
        return self.snapshot()

SIM = Simulator()
LOCK = threading.Lock()
atexit.register(SIM.close)

class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data,mime):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ('/', '/Y86-Simulator/'):
            self.send_response(302)
            self.send_header('Location','/Y86-Simulator')
            self.send_header('Content-Length','0')
            self.end_headers()
            return
        paths = {'/Y86-Simulator':('index.html','text/html; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8'),'/cat.png':('cat.png','image/png')}
        if path not in paths:
            self.reply(404,b'Not found','text/plain')
            return
        name,mime=paths[path]
        self.reply(200,(FRONT/name).read_bytes(),mime)

    def do_POST(self):
        if not self.path.startswith('/api/'):
            self.reply(404,b'Not found','text/plain')
            return
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0 < length <= LIMIT:
                raise ValueError('Invalid request size')
            body=json.loads(self.rfile.read(length))
            with LOCK:
                result=SIM.action(self.path[5:],body)
            status=200
        except (ValueError, KeyError, TypeError, OSError) as exc:
            result={'error':str(exc),'loaded':SIM.display is not None}
            status=400
        self.reply(status,json.dumps(result).encode(),'application/json; charset=utf-8')

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8664)
    parser.add_argument('--host',default='127.0.0.1',choices=['127.0.0.1','0.0.0.0'])
    args=parser.parse_args()
    server=ThreadingHTTPServer((args.host,args.port),Handler)
    print(f'Open http://localhost:{args.port}/Y86-Simulator',flush=True)
    if args.host == '0.0.0.0':
        print('LAN mode: use only on a trusted private network. All clients share the same CPU session.',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        SIM.close()
