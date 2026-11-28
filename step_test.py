
import json
import subprocess
from pathlib import Path
from json_test import convert_state, initial_state, check_trace


def execute(path, commands):
    result = subprocess.run(
        [
            "./cpu",
            "--interactive",
            str(path),
            "--interval",
            "3"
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

    return responses


def test_single_step(path, expected):
    count = len(expected)

    commands = ["view 0"] + ["step"] * count
    commands += ["step", "run", "quit"]

    responses = execute(path, commands)

    ready = responses[0]

    assert ready["event"] == "ready"
    assert ready["step_count"] == 0
    assert ready["executed"] == 0
    assert ready["steps"] == []
    assert ready["state"] == initial_state(path)

    assert responses[1]["event"] == "view"
    assert responses[1]["state"] == ready["state"]

    states = [ready["state"]]
    trace = []

    for i in range(count):
        response = responses[i + 2]

        assert response["event"] == "step"
        assert response["step_count"] == i + 1
        assert response["state_step"] == i + 1
        assert response["from_step"] == i
        assert response["executed"] == 1
        assert len(response["steps"]) == 1

        assert convert_state(
            response["state"]
        ) == expected[i]

        states.append(response["state"])
        trace.extend(response["steps"])

    check_trace(trace, states)

    assert responses[-3]["event"] == "error"
    assert responses[-2]["event"] == "error"
    assert responses[-1] == {"event": "quit"}

    return states, trace


def test_mixed(path, states, trace):
    count = len(trace)

    if count < 2:
        return

    commands = [
        "step",
        "view 0",
        "run",
        "rewind 0",
        "quit"
    ]

    responses = execute(path, commands)

    assert responses[1]["event"] == "step"
    assert responses[1]["state"] == states[1]

    assert responses[2]["event"] == "view"
    assert responses[2]["step_count"] == 1
    assert responses[2]["state"] == states[0]

    run = responses[3]

    assert run["event"] == "run"
    assert run["from_step"] == 1
    assert run["executed"] == count - 1
    assert run["step_count"] == count
    assert run["steps"] == trace[1:]
    assert run["state"] == states[-1]

    rewind = responses[4]

    assert rewind["event"] == "rewind"
    assert rewind["from_step"] == 0
    assert rewind["executed"] == count
    assert rewind["steps"] == trace
    assert rewind["state"] == states[-1]

    assert responses[5] == {"event": "quit"}


def main():
    answers = sorted(Path("answer").glob("*.json"))
    assert answers

    passed = 0

    for answer in answers:
        path = Path("test") / f"{answer.stem}.yo"
        expected = json.loads(answer.read_text())

        try:
            states, trace = test_single_step(path, expected)
            test_mixed(path, states, trace)

            passed += 1
            print(f"[PASS] {path.name}")

        except Exception as error:
            print(f"[FAIL] {path.name}: {error!r}")

    print("=" * 50)
    print(f"STEP TESTS PASSED: {passed}/{len(answers)}")

    if passed == len(answers):
        print("ALL STEP TESTS PASSED")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
