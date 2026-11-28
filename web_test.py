from assembler import assemble, parse_yo, to_yo, image_bytes, assembly_editable, build_patches, edit_target
from server import Simulator

SOURCE = '''.pos 0
irmovq $10,%rax
irmovq $3,%rbx
addq %rax,%rbx
halt
'''


def register(result, index):
    return int(result['state']['reg'][index],16)


def check_assembler():
    old = assemble(SOURCE)
    assert assembly_editable(parse_yo(to_yo(old)))
    assert image_bytes(old) == image_bytes(parse_yo(to_yo(old)))
    same = assemble(SOURCE.replace('$3','$5'))
    patches, mode = build_patches(old,same)
    assert mode == 'local edit'
    assert [(a,b.hex()) for a,b in patches] == [(10,'30f30500000000000000')]
    longer = assemble(SOURCE.replace('addq %rax,%rbx','irmovq $7,%rax'))
    patches, mode = build_patches(old,longer)
    assert mode == 'layout reload' and patches
    shorter = assemble(SOURCE.replace('irmovq $3,%rbx','nop'))
    patches, mode = build_patches(old,shorter)
    assert mode == 'layout reload'
    assert any(a <= 22 < a+len(b) and b[22-a] == 0 for a,b in patches)
    jump = assemble('jmp done\nnop\ndone: halt')
    assert jump[0].data.hex() == '700a00000000000000'
    print('[PASS] assembler and patch planning')



LOOP = """irmovq $3,%rax
irmovq $1,%rbx
loop: subq %rbx,%rax
jne loop
halt"""


def check_auto_target():
    old = assemble(LOOP)
    trace = [{'step':i+1,'pc_before':hex(pc),'icode':c} for i,(pc,c) in enumerate([(0,3),(10,3),(20,6),(22,7),(20,6),(22,7),(20,6),(22,7),(31,0)])]
    changed = assemble(LOOP.replace('subq %rbx,%rax','subq %rax,%rax'))
    assert edit_target(trace,[(0,old)],changed,6) == 2
    assert edit_target(trace,[(0,old)],assemble(LOOP.replace('jne','jmp')),6) == 3
    assert edit_target(trace[:2],[(0,old)],changed,2) == 2
    assert edit_target(trace,[(0,old)],assemble(LOOP.replace('subq %rbx,%rax','irmovq $0,%rax')),6) == 2
    jump = assemble('jmp done\nnop\ndone: halt')
    moved = assemble('jmp done\nnop\nnop\ndone: halt')
    assert edit_target([{'step':1,'pc_before':'0x0','icode':7}],[(0,jump)],moved,1) == 0
    assert edit_target(trace,[(0,old)],assemble(LOOP+'\n.quad 1'),6) == 0
    assert edit_target(trace,[(0,old),(4,changed)],old,6) == 4
    print('[PASS] automatic rollback: loops, future instructions, relocation, data, source versions')


def assert_paused(result, step):
    assert result['step'] == result['count'] == step
    assert result['live_stat'] == result['state']['stat'] == 1
    assert result['pending_edit'] and result['last_edit']['target'] == step
    assert result['last_edit']['executed'] == 0


def check_loop_simulator():
    sim = Simulator()
    try:
        sim.action('load',{'name':'loop.yo','text':to_yo(assemble(LOOP))})
        process = sim.process
        finished = sim.action('end',{})
        assert finished['step'] == 9 and finished['state']['stat'] == 2
        before = sim.action('view',{'step':2})['state']
        sim.action('view',{'step':9})
        updated = LOOP.replace('subq %rbx,%rax','subq %rax,%rax')
        patched = sim.action('patch',{'mode':'assembly','text':updated})
        assert_paused(patched,2)
        assert patched['state'] == before and len(sim.trace) == 2 and sim.process is process
        assert 'subq %rax,%rax' in patched['source']
        try:
            sim.action('view',{'step':3})
        except ValueError:
            pass
        else:
            raise AssertionError('Old future history still accessible')
        assert sim.command('view 2')['step_count'] == 2
        try:
            sim.command('view 3')
        except ValueError:
            pass
        else:
            raise AssertionError('C backend retained old future history')
        first = sim.action('next',{})
        assert first['step'] == first['count'] == 3 and register(first,0) == 0
        assert not first['pending_edit'] and first['state']['stat'] == 1
        assert 'subq %rax,%rax' in first['source']
        assert 'subq %rbx,%rax' in sim.action('view',{'step':2})['source']
        assert sim.action('end',{})['step'] == 5
        again = sim.action('patch',{'mode':'assembly','text':LOOP})
        assert_paused(again,2)
        assert sim.action('end',{})['step'] == 9
        print('[PASS] real C loop: earliest rollback, truncated history, paused edit, new execution length')
    finally:
        sim.close()


def check_stopped_edit():
    sim = Simulator()
    try:
        src = 'irmovq $1,%rax\nhalt\nirmovq $2,%rbx'
        sim.action('load',{'name':'unused.yo','text':to_yo(assemble(src))})
        process = sim.process
        finished = sim.action('end',{})
        assert finished['step'] == 2 and finished['state']['stat'] == 2
        edited = sim.action('patch',{'mode':'assembly','text':src.replace('$2','$3')})
        assert_paused(edited,1)
        ended = sim.action('end',{})
        assert ended['step'] == 2 and register(ended,0) == 1 and register(ended,3) == 0
        assert ended['state']['stat'] == 2 and sim.process is process
        src = 'irmovq $1,%rax\npushq %rax\nhalt'
        sim.action('load',{'name':'fault.yo','text':to_yo(assemble(src))})
        fault = sim.action('end',{})
        assert fault['state']['stat'] == 3
        fixed = sim.action('patch',{'mode':'assembly','text':src.replace('pushq %rax','nop')})
        assert_paused(fixed,1)
        assert sim.action('end',{})['state']['stat'] == 2
        print('[PASS] real C: edit unexecuted instruction after halt, edit after fault')
    finally:
        sim.close()


def check_simulator():
    sim = Simulator()
    try:
        ready = sim.action('load',{'name':'web-test.yo','text':to_yo(assemble(SOURCE))})
        assert ready['step'] == ready['count'] == 0
        process = sim.process
        first = sim.action('next',{})
        assert first['step'] == 1 and register(first,0) == 10
        second = sim.action('next',{})
        assert second['step'] == 2 and register(second,3) == 3
        ended = sim.action('end',{})
        assert ended['state']['stat'] == 2 and register(ended,3) == 13
        historical = sim.action('view',{'step':1})
        assert historical['state'] == first['state']
        replayed = sim.action('next',{})
        assert replayed['state'] == second['state']
        assert sim.process is process
        patched = sim.action('patch',{'mode':'assembly','text':SOURCE.replace('$3','$5')})
        assert_paused(patched,1)
        assert patched['state'] == first['state']
        assert '$5' in patched['source']
        assert sim.action('view',{'step':0})['count'] == 1
        assert '$5' in sim.action('next',{})['source']
        edited_again = sim.action('patch',{'mode':'assembly','text':SOURCE.replace('$3','$6')})
        assert_paused(edited_again,1)
        assert '$6' in edited_again['source']
        changed = sim.action('next',{})
        assert changed['step'] == changed['count'] == 2 and register(changed,3) == 6
        assert register(sim.action('end',{}),3) == 16
        sim.action('view',{'step':2})
        reexecuted = sim.action('rewind',{})
        assert register(reexecuted,3) == 16
        sim.action('view',{'step':1})
        undone = sim.action('rewind',{})
        assert register(undone,3) == 13 and '$3' in undone['source']
        longer = sim.action('patch',{'mode':'assembly','text':SOURCE.replace('addq %rax,%rbx','irmovq $7,%rax')})
        assert_paused(longer,2)
        longer = sim.action('end',{})
        assert longer['state']['stat'] == 2 and register(longer,0) == 7 and register(longer,3) == 3
        sim.action('view',{'step':1})
        shorter = sim.action('patch',{'mode':'assembly','text':SOURCE.replace('irmovq $3,%rbx','nop')})
        assert_paused(shorter,1)
        shorter = sim.action('end',{})
        assert shorter['state']['stat'] == 2 and register(shorter,3) == 10
        assert sim.process is process
        print('[PASS] real C process: load, step, history, run, rewind, staged edit, relocation')
    finally:
        sim.close()


if __name__ == '__main__':
    check_assembler()
    check_auto_target()
    check_simulator()
    check_loop_simulator()
    check_stopped_edit()
    print('ALL WEB INTEGRATION TESTS PASSED')
