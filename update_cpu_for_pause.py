from pathlib import Path

path = Path(__file__).resolve().parent / 'cpu_common.c'
original = path.read_bytes()
newline = b'\r\n' if b'\r\n' in original else b'\n'
text = original.decode('utf-8').replace('\r\n', '\n')
changes = [
    ('static int handle_history_patch(\n    History *history, CPU *cpu, char *line)',
     'static int handle_history_patch(\n    History *history, CPU *cpu, char *line, int single_step)'),
    ('    if(!run_history_until_stop(history,cpu)){\n        output_history_error("Execution failed");\n        return 0;\n    }\n\n    return output_history_result(\n        "patch",history,cpu,\n        history->step_count,target,1);',
     '    if(!single_step&&!run_history_until_stop(history,cpu)){\n        output_history_error("Execution failed");\n        return 0;\n    }\n\n    return output_history_result(\n        single_step?"patch_step":"patch",history,cpu,\n        history->step_count,target,1);'),
    ('if(n>=1&&strcmp(command,"patch")==0){\n    if(!handle_history_patch(&history,cpu,line)){',
     'if(n>=1&&(strcmp(command,"patch")==0||strcmp(command,"patch_step")==0)){\n    if(!handle_history_patch(&history,cpu,line,strcmp(command,"patch_step")==0)){'),
    ('        else if(strcmp(command,"rewind")==0){',
     '        else if(strcmp(command,"rewind_pause")==0){\n            if(!history_rewind(&history,cpu,target)){\n                if(!output_history_error("Rewind failed")){\n                    success=0;\n                    break;\n                }\n                continue;\n            }\n            if(!output_history_result("rewind_pause",&history,cpu,\n                                      target,target,1)){\n                success=0;\n                break;\n            }\n        }\n        else if(strcmp(command,"rewind")==0){'),
]
if all(new in text for _,new in changes):
    print('CPU pause interface already installed.')
else:
    for old,new in changes:
        if text.count(old) != 1:
            raise SystemExit('Unexpected cpu_common.c version. No files changed. Expected commit 62428f9 or compatible source.')
        text = text.replace(old,new,1)
    path.write_bytes(text.encode('utf-8').replace(b'\n',newline))
    print('Installed rewind_pause and patch_step. Run make next.')
