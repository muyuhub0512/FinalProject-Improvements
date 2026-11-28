# Y86-64 Simulator — browser interface

Copy the files in this archive to the root of FinalProject-Improvements (branch ubuntu, C backend commit 62428f9 or compatible). Run update_cpu_for_pause.py once to add two interactive commands to cpu_common.c. The script checks the exact source anchors and refuses to change an unexpected version. CPU stages, history algorithms, and course tests are unchanged. Python 3.10+ and an existing C compiler are required; the web server uses only the standard library.

In the WSL Ubuntu terminal, from the repository root:

```sh
python3 update_cpu_for_pause.py
make
python3 web_test.py
python3 server.py
```

Open http://localhost:8664/Y86-Simulator in the Windows browser. The root URL redirects to /Y86-Simulator. To change the port, use `python3 server.py --port 8080` and open http://localhost:8080/Y86-Simulator. Ctrl+C in the WSL terminal stops the server. Upload a .yo file (e.g. test/asum.yo). Use Open New File in the program header to replace the current .yo file, including after the CPU halts. Loading a new file creates a fresh CPU session at step 0 and discards the old history. Auto Run pauses when the file picker opens. Canceling the picker keeps the old session. Only one active CPU session is maintained by this local server. The server binds to loopback by default. To opt in to access from another device on a trusted private LAN, start `python3 server.py --host 0.0.0.0` and open `http://<host-LAN-IP>:8664/Y86-Simulator` on that device. WSL 2 NAT may require Windows port forwarding and a private-network firewall rule; mirrored mode may require a Hyper-V firewall rule. This service is unauthenticated, single-session, and must not be exposed to the public internet.

- Start: inspect step 0 without truncating history.
- Previous/Next: inspect previous/next recorded state. At the end of recorded history, Next executes a real instruction.
- Run to End: run from the latest live state to termination, or inspect the already-recorded ending state.
- Auto Run: invoke Next at the configured interval. Pause stops sending commands after the current instruction completes.
- Re-execute: restore selected historical CPU state, discard subsequent history and truly execute to termination. Select a step with AOK status.
- Edit: click the pencil or double-click an assembly line to edit directly in the left code panel. Cancel (or Escape) returns to the listing without changes. The same four-column listing stays visible with line numbers. Type into assembly cells (or address/machine/source cells in object mode); Enter inserts/splits a line, Backspace at the start merges, Ctrl+Backspace deletes a line. Addresses and machine code are recalculated on Apply. Apply & Pause automatically finds the earliest recorded instruction whose fetched bytes differ after reassembly, including repeated loop instructions and relocated branch operands. If a changed instruction has never run, it starts from the live frontier if active, otherwise the state immediately before the final (stopping) instruction. Explicit data changes conservatively restore step 0. No-op/comment-only edits are rejected without rerunning. Apply & Pause calls rewind_pause on the same C process, restores the selected state, truncates the later history, and stops without executing any instruction. The left listing shows the new program; the CPU state and memory still represent the unchanged historical checkpoint until the next real instruction. The Python server retains the staged ranges. Next or Auto Run sends patch_step to apply those ranges and execute exactly one instruction. Run to End sends patch to execute the remaining program. The displayed step count is the actual recorded history length, not a predicted total. Editing is allowed after halt or a CPU fault, and the planner automatically chooses a runnable historical state. Editing is disabled only while auto-run or another request is active, or no program is loaded. Source versions follow history: an edit at step n appears in state n+1, and is undone when re-executing from step n or earlier. The planner uses recorded instruction fetch addresses, not a full memory dependency analysis; it assumes ordinary programs do not read code bytes as data or self-modify.

The assembler supports the twelve Y86-64 instruction categories (including conditional moves, branches and ALU variants), labels, .pos, .align, .byte, .word, .long and .quad. For a .yo file whose embedded source cannot be reassembled to its original image, the editor falls back to object-code editing rather than guessing missing assembly. The upload view works independently of assembly editing. The patch planner writes only changed rows when the layout is unchanged; when layout changes it writes all instructions, changed/moved data rows, and clears previously occupied bytes that have no new owner. Runtime register, stack and PC addresses are not relocated.

The server stores control-flow records and source versions, not a full CPU snapshot per instruction. Historical states are recovered by the C backend. Numeric display uses JavaScript BigInt for 64-bit values. The code area retains all parsed file rows, including comments and blank lines.

Style changes: edit frontend/style.css (CSS variables at the top). The entire interface requests Times New Roman, with Liberation Serif and generic serif fallbacks if unavailable. The original cat image is frontend/cat.png.

Limitations: Run to End and Re-execute use synchronous C commands. Apply & Pause does not execute the program. An eight-second response timeout terminates the CPU process if it cannot complete; reload the file to recover. Auto Run remains instruction-by-instruction. This is a local, single-session classroom tool, not a hosted multi-user service. Only the command dispatch in cpu_common.c is extended; the grading workflow and the six CPU stages are unchanged.

The larger-font edition increases the text sizes by 2 CSS pixels and adapts the control strip for narrow screens.
