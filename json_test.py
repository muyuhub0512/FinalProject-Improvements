
import json
import subprocess
from pathlib import Path

REG_NAMES = [
    "rax", "rcx", "rdx", "rbx", "rsp", "rbp",
    "rsi", "rdi", "r8", "r9", "r10", "r11",
    "r12", "r13", "r14"
]

MASK = (1 << 64) - 1
INTERVALS = [1, 3, 20]
MEM_SIZE = 8192


def signed64(value):
    value &= MASK
    return value if value < (1 << 63) else value - (1 << 64)


def hex64(value):
    return f"0x{value & MASK:016x}"


def initial_state(path):
    memory = {}

    for line in path.read_text().splitlines():
        content = line.split("|", 1)[0].strip()

        if ":" not in content:
            continue

        address, data = content.split(":", 1)

        if not data.strip():
            continue

        start = int(address.strip(), 16)

        for i, value in enumerate(bytes.fromhex(data)):
            if start + i < MEM_SIZE:
                memory[str(start + i)] = value

    memory = {k: v for k, v in memory.items() if v != 0}

    return {
        "pc": hex64(0),
        "stat": 1,
        "cc": {"zf": 1, "sf": 0, "of": 0},
        "reg": [hex64(0)] * 16,
        "fields": {
            "icode": 1,
            "ifun": 0,
            "rA": 15,
            "rB": 15,
            "cnd": 0,
            **{
                name: hex64(0)
                for name in [
                    "valC", "valP", "valA",
                    "valB", "valE", "valM"
                ]
            }
        },
        "memory": memory
    }


def convert_state(state):
    words = {}

    for address, value in state["memory"].items():
        address = int(address)
        base = address // 8 * 8
        offset = address % 8

        words[base] = words.get(base, 0) | (
            value << (offset * 8)
        )

    return {
        "PC": int(state["pc"], 16),
        "STAT": state["stat"],
        "CC": {
            key.upper(): value
            for key, value in state["cc"].items()
        },
        "REG": {
            name: signed64(int(state["reg"][i], 16))
            for i, name in enumerate(REG_NAMES)
        },
        "MEM": {
            str(address): signed64(value)
            for address, value in words.items()
            if value != 0
        }
    }


def check_response(response, event, count, step, interval):
    assert response["event"] == event
    assert response["step_count"] == count
    assert response["state_step"] == step
    assert response["interval"] == interval


def check_trace(trace, states):
    flows = set()

    for i, record in enumerate(trace):
        before = states[i]
        after = states[i + 1]

        assert record["step"] == i + 1
        assert record["pc_before"] == before["pc"]
        assert record["pc_after"] == after["pc"]
        assert record["change_count"] >= 0

        pc = int(before["pc"], 16)

        if pc >= MEM_SIZE:
            icode = -1
            ifun = -1
        else:
            byte = before["memory"].get(str(pc), 0)
            icode = byte >> 4
            ifun = byte & 15

        assert record["icode"] == icode
        assert record["ifun"] == ifun

        if after["stat"] == 2:
            flow = 6
        elif after["stat"] in (3, 4):
            flow = 7
        elif icode == 8:
            flow = 4
        elif icode == 9:
            flow = 5
        elif icode == 7:
            if ifun == 0:
                flow = 1
            elif after["fields"]["cnd"]:
                flow = 2
            else:
                flow = 3
        else:
            flow = 0

        assert record["flow_type"] == flow
        flows.add(flow)

    return flows


def test_program(path, expected, interval, reference):
    count = len(expected)

    commands = [
        f"view {i}"
        for i in range(count + 1)
    ]

    invalid_commands = [
        "view -1",
        f"view {count + 1}",
        "view abc",
        f"rewind {count + 1}",
        "rewind -1",
        "view 0 extra",
        "unknown 0"
    ]

    commands.extend(invalid_commands)
    commands.append(f"view {count}")

    targets = [
        count,
        count // 2,
        min(interval, count),
        0,
        count // 3,
        0
    ]

    for target in targets:
        commands.extend([
            f"rewind {target}",
            f"view {target}",
            f"view {count}"
        ])

    commands.append("quit")

    result = subprocess.run(
        [
            "./cpu",
            "--history",
            str(path),
            "--interval",
            str(interval)
        ],
        input="\n".join(commands) + "\n",
        capture_output=True,
        text=True,
        timeout=30
    )

    assert result.returncode == 0, result.stderr

    responses = [
        json.loads(line)
        for line in result.stdout.splitlines()
    ]

    assert len(responses) == len(commands) + 1

    ready = responses[0]

    check_response(
        ready, "ready", count, count, interval
    )

    assert ready["from_step"] == 0
    assert ready["executed"] == count

    trace = ready["steps"]
    assert len(trace) == count

    cursor = 1
    states = []

    for step in range(count + 1):
        response = responses[cursor]
        cursor += 1

        check_response(
            response, "view", count, step, interval
        )

        assert "steps" not in response

        state = response["state"]
        states.append(state)

        if step == 0:
            assert state == initial_state(path)
        else:
            assert convert_state(state) == expected[step - 1], (
                f"CPU state mismatch at step {step}"
            )

    assert ready["state"] == states[-1]

    flows = check_trace(trace, states)

    if reference is not None:
        assert states == reference

    for command in invalid_commands:
        assert responses[cursor]["event"] == "error", command
        cursor += 1

    check_response(
        responses[cursor], "view", count, count, interval
    )
    assert responses[cursor]["state"] == states[-1]
    cursor += 1

    for target in targets:
        response = responses[cursor]
        cursor += 1

        check_response(
            response, "rewind", count, count, interval
        )

        assert response["from_step"] == target
        assert response["executed"] == count - target
        assert response["steps"] == trace[target:]
        assert response["state"] == states[-1]

        for step in (target, count):
            response = responses[cursor]
            cursor += 1

            check_response(
                response, "view", count, step, interval
            )

            assert response["state"] == states[step]

    assert responses[cursor] == {"event": "quit"}
    assert cursor == len(responses) - 1

    return states, flows


def main():
    answers = sorted(Path("answer").glob("*.json"))
    assert answers

    passed = 0
    total = len(answers) * len(INTERVALS)
    all_flows = set()

    for answer in answers:
        path = Path("test") / f"{answer.stem}.yo"
        expected = json.loads(answer.read_text())
        reference = None

        for interval in INTERVALS:
            try:
                states, flows = test_program(
                    path, expected, interval, reference
                )

                if reference is None:
                    reference = states

                all_flows.update(flows)
                passed += 1

                print(
                    f"[PASS] {path.name}, "
                    f"interval={interval}, "
                    f"steps={len(expected)}"
                )

            except Exception as error:
                print(
                    f"[FAIL] {path.name}, "
                    f"interval={interval}: {error!r}"
                )

    print("=" * 50)
    print(f"JSON TESTS PASSED: {passed}/{total}")
    print(f"FLOW TYPES COVERED: {sorted(all_flows)}")

    if passed == total and set(range(7)) <= all_flows:
        print("ALL JSON TESTS PASSED")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
