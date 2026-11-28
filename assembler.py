import re
from dataclasses import dataclass
from functools import lru_cache

MEM_SIZE = 8192
REG = {n: i for i, n in enumerate('%rax %rcx %rdx %rbx %rsp %rbp %rsi %rdi %r8 %r9 %r10 %r11 %r12 %r13 %r14'.split())}
OPS = {'halt': (0x00, 1), 'nop': (0x10, 1), 'ret': (0x90, 1), 'irmovq': (0x30, 10), 'rmmovq': (0x40, 10), 'mrmovq': (0x50, 10), 'call': (0x80, 9), 'pushq': (0xa0, 2), 'popq': (0xb0, 2)}
OPS.update({n: (0x20+i, 2) for i,n in enumerate('rrmovq cmovle cmovl cmove cmovne cmovge cmovg'.split())})
OPS.update({n: (0x60+i, 2) for i,n in enumerate('addq subq andq xorq'.split())})
OPS.update({n: (0x70+i, 9) for i,n in enumerate('jmp jle jl je jne jge jg'.split())})
DIRECTIVES = {'.byte':1, '.word':2, '.long':4, '.quad':8}
LABEL = r'[A-Za-z_.$][\w.$]*'

@dataclass(frozen=True)
class Row:
    addr: int | None
    data: bytes
    source: str
    kind: str = 'none'

    def as_dict(self):
        return {'address': self.addr, 'machine': self.data.hex(), 'assembly': self.source, 'kind': self.kind}


def clean(source):
    return source.split('#', 1)[0].split('//', 1)[0].strip()


def split_label(source):
    match = re.match(r'^('+LABEL+r')\s*:\s*(.*)$', source)
    return (match.group(1), match.group(2)) if match else (None, source)


def kind_for(source, data):
    if not data:
        return 'none'
    _, body = split_label(clean(source))
    if body and body.split(maxsplit=1)[0].lower() in DIRECTIVES:
        return 'data'
    return 'instruction' if body else 'raw'


def parse_yo(text):
    rows = []
    for i, line in enumerate(text.splitlines(), 1):
        left, sep, right = line.partition('|')
        source = right.strip() if sep else ''
        left = left.strip()
        if not left or (not sep and ':' not in left):
            rows.append(Row(None, b'', source if sep else line))
            continue
        match = re.fullmatch(r'(?:0[xX])?([0-9a-fA-F]+)\s*:\s*([0-9a-fA-F\s]*)', left)
        if not match:
            raise ValueError(f'Line {i}: invalid .yo format')
        addr = int(match.group(1), 16)
        try:
            data = bytes.fromhex(re.sub(r'\s+', '', match.group(2)))
        except ValueError:
            raise ValueError(f'Line {i}: invalid machine code') from None
        if addr > MEM_SIZE or addr + len(data) > MEM_SIZE:
            raise ValueError(f'Line {i}: address outside simulated memory')
        rows.append(Row(addr, data, source, kind_for(source, data)))
    if not any(r.data for r in rows):
        raise ValueError('The file contains no machine code')
    return rows


def to_yo(rows):
    return '\n'.join(f'{("0x%03x:" % r.addr) if r.addr is not None else "":<8} {r.data.hex():<20} | {r.source}' for r in rows) + '\n'


def value(text, labels):
    s = text.strip().removeprefix('$').strip()
    if s in labels:
        return labels[s]
    try:
        return int(s, 0)
    except ValueError:
        if re.fullmatch(r'[+-]?\d+', s):
            return int(s, 10)
        raise ValueError(f'Unknown label or number: {s}') from None


def packed(n, size):
    if not -(1 << (size*8-1)) <= n < (1 << (size*8)):
        raise ValueError(f'Value {n} does not fit in {size} bytes')
    return (n % (1 << (size*8))).to_bytes(size, 'little')


def register(s):
    if s not in REG:
        raise ValueError(f'Invalid register: {s}')
    return REG[s]


def mem_operand(s, labels):
    m = re.fullmatch(r'\s*(.*?)\s*\(\s*(%\w+)\s*\)', s)
    if not m:
        raise ValueError(f'Invalid memory operand: {s}')
    return value(m.group(1) or '0', labels), register(m.group(2))


def encode(op, operands, labels):
    opcode, size = OPS[op]
    args = [s.strip() for s in operands.split(',')] if operands else []
    expected = 0 if size == 1 else 1 if op in ('call','pushq','popq') or opcode >> 4 == 7 else 2
    if len(args) != expected or any(not s for s in args):
        raise ValueError(f'{op} expects {expected} operands')
    out = bytes([opcode])
    if size == 1:
        return out
    if opcode >> 4 in (7,8):
        return out + packed(value(args[0], labels), 8)
    if op in ('pushq','popq'):
        return out + bytes([register(args[0])*16+15])
    if op == 'irmovq':
        return out + bytes([240+register(args[1])]) + packed(value(args[0], labels),8)
    if op in ('rmmovq','mrmovq'):
        reg, mem = args if op == 'rmmovq' else args[::-1]
        disp, base = mem_operand(mem, labels)
        return out + bytes([register(reg)*16+base]) + packed(disp,8)
    return out + bytes([register(args[0])*16+register(args[1])])


def assemble(source):
    labels, plan = {}, []
    pc = 0
    for i, raw in enumerate(source.splitlines(), 1):
        try:
            body = clean(raw)
            if body.startswith('/*') and body.endswith('*/'):
                body = ''
            label, body = split_label(body)
            if label:
                if label in labels:
                    raise ValueError(f'Duplicate label: {label}')
                labels[label] = pc
            if not body:
                plan.append((pc if label else None, '', '', raw, 'none'))
                continue
            parts = body.split(maxsplit=1)
            op, operands = parts[0].lower(), parts[1] if len(parts)>1 else ''
            if op in ('.pos','.align'):
                n = value(operands, labels)
                if op == '.align' and n <= 0:
                    raise ValueError('Alignment must be positive')
                pc = n if op == '.pos' else (pc+n-1)//n*n
                if not 0 <= pc <= MEM_SIZE:
                    raise ValueError('Address outside simulated memory')
                plan.append((pc, '', '', raw, 'none'))
                continue
            if op in DIRECTIVES:
                size, kind = DIRECTIVES[op], 'data'
            elif op in OPS:
                size, kind = OPS[op][1], 'instruction'
            else:
                raise ValueError(f'Unsupported instruction or directive: {op}')
            if pc+size > MEM_SIZE:
                raise ValueError('Program exceeds simulated memory')
            plan.append((pc, op, operands, raw, kind))
            pc += size
        except ValueError as e:
            raise ValueError(f'Line {i}: {e}') from None
    rows, occupied = [], set()
    for i,(addr,op,operands,raw,kind) in enumerate(plan,1):
        try:
            data = packed(value(operands,labels), DIRECTIVES[op]) if op in DIRECTIVES else encode(op,operands,labels) if op else b''
            if data:
                addresses = set(range(addr,addr+len(data)))
                if occupied & addresses:
                    raise ValueError('Overlapping assembled regions')
                occupied.update(addresses)
            rows.append(Row(addr,data,raw,kind))
        except ValueError as e:
            raise ValueError(f'Line {i}: {e}') from None
    if not occupied:
        raise ValueError('The program contains no machine code')
    return rows


def source_text(rows):
    return '\n'.join(r.source for r in rows)


def assembly_editable(rows):
    return _assembly_editable(tuple(rows))


@lru_cache(maxsize=32)
def _assembly_editable(rows):
    try:
        rebuilt = assemble(source_text(rows))
        return image_bytes(rebuilt) == image_bytes(rows)
    except ValueError:
        return False


def image_bytes(rows):
    return {r.addr+i:b for r in rows if r.data for i,b in enumerate(r.data)}


def build_patches(old, new):
    old_emitted = [r for r in old if r.data]
    new_emitted = [r for r in new if r.data]
    layout = lambda rows: [(r.addr,len(r.data),r.kind) for r in rows]
    moved = layout(old_emitted) != layout(new_emitted)
    old_by_range = {(r.addr,len(r.data)):r.data for r in old_emitted}
    writes = {}
    old_map, new_map = image_bytes(old), image_bytes(new)
    overlapping = (sum(len(r.data) for r in old_emitted) != len(old_map) or sum(len(r.data) for r in new_emitted) != len(new_map))
    for r in new_emitted:
        if (moved and r.kind in ('instruction','raw')) or old_by_range.get((r.addr,len(r.data))) != r.data:
            writes.update({r.addr+i:b for i,b in enumerate(r.data)})
    if overlapping:
        for addr, b in new_map.items():
            if addr in writes or old_map.get(addr) != b:
                writes[addr] = b
    for addr in old_map.keys() - new_map.keys():
        writes[addr] = 0
    patches = []
    for addr,b in sorted(writes.items()):
        if patches and addr == patches[-1][0]+len(patches[-1][1]):
            patches[-1][1].append(b)
        else:
            patches.append((addr,bytearray([b])))
    return patches, 'layout reload' if moved else 'local edit'


def changed_bytes(old, new):
    a, b = image_bytes(old), image_bytes(new)
    return {i for i in a.keys() | b.keys() if a.get(i) != b.get(i)}


def edit_target(trace, versions, new, fallback):
    new_data = {r.addr+i:b for r in new if r.kind == 'data' for i,b in enumerate(r.data)}
    differences = []
    for start, rows in versions:
        old_data = {r.addr+i:b for r in rows if r.kind == 'data' for i,b in enumerate(r.data)}
        if old_data != new_data:
            return 0
        differences.append((start, changed_bytes(rows, new)))
    index = 0
    sizes = {0:1, 1:1, 2:2, 3:10, 4:10, 5:10, 6:2, 7:9, 8:9, 9:1, 10:2, 11:2}
    for record in trace:
        step = record['step']
        while index+1 < len(differences) and differences[index+1][0] <= step:
            index += 1
        pc = int(record['pc_before'], 16)
        size = sizes.get(record['icode'], 1)
        if any(addr in differences[index][1] for addr in range(pc, pc+size)):
            return step-1
    return fallback
