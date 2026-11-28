
import json
import subprocess
import tempfile
from pathlib import Path


ORIGINAL = (
    "0x000: 30f00a00000000000000\n"
    "0x00a: 30f30300000000000000\n"
    "0x014: 6003\n"
    "0x016: 00\n"
)


def execute(path, interval, commands):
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

    return responses


def make_command(target, patches):
    return (
        f"patch {target} "
        + " ".join(
            f"{addr}:{data}"
            for addr, data in patches
        )
    )


def normalize_trace(trace):
    return [
        {
            key: value
            for key, value in record.items()
            if key != "change_count"
        }
        for record in trace
    ]


def test_patch(name, target, patches, expected, interval):
    with tempfile.TemporaryDirectory() as directory:
        original = Path(directory) / "original.yo"
        modified = Path(directory) / "modified.yo"

        original.write_text(ORIGINAL)

        content = ORIGINAL

        for addr, data in patches:
            content += f"0x{addr:x}: {data}\n"

        modified.write_text(content)

        old_ready = execute(
            original, interval, ["quit"]
        )[0]

        new_ready = execute(
            modified, interval, ["quit"]
        )[0]

        new_count = new_ready["step_count"]

        reference = execute(
            modified,
            interval,
            [
                f"view {i}"
                for i in range(new_count + 1)
            ] + ["quit"]
        )

        reference_states = [
            item["state"]
            for item in reference[1:-1]
        ]

        patch_command = make_command(
            target, patches
        )

        commands = [
            f"view {target}",
            f"patch {target} 8192:ff",
            f"patch {target} 0:zz",
            f"patch {target} 0:123",
            f"patch {target} 0:0102 1:ff",
            f"view {target}",
            patch_command,
            f"view {target}"
        ]

        commands += [
            f"view {i}"
            for i in range(target + 1, new_count + 1)
        ]

        commands += [
            f"rewind {target + 1}",
            f"rewind {target}",
            patch_command,
            "quit"
        ]

        responses = execute(
            original, interval, commands
        )

        original_state = responses[1]["state"]

        for response in responses[2:6]:
            assert response["event"] == "error"

        assert responses[6]["state"] == original_state

        patched = responses[7]

        assert patched["event"] == "patch"
        assert patched["from_step"] == target
        assert patched["step_count"] == new_count
        assert patched["state_step"] == new_count
        assert patched["executed"] == new_count - target
        assert patched["state"] == reference_states[-1]

        assert patched["state"]["stat"] == 2

        for register, value in expected.items():
            assert int(
                patched["state"]["reg"][register], 16
            ) == value

        assert normalize_trace(
            patched["steps"]
        ) == normalize_trace(
            new_ready["steps"][target:]
        )

        assert responses[8]["state"] == original_state

        cursor = 9

        for step in range(target + 1, new_count + 1):
            response = responses[cursor]

            assert response["event"] == "view"
            assert response["state_step"] == step

            assert response["state"] == reference_states[step], (
                f"Restore mismatch at step {step}"
            )

            cursor += 1

        after_patch = responses[cursor]
        cursor += 1

        assert after_patch["event"] == "rewind"
        assert after_patch["state"] == patched["state"]
        assert after_patch["steps"] == patched["steps"][1:]

        before_patch = responses[cursor]
        cursor += 1

        assert before_patch["event"] == "rewind"
        assert before_patch["state"] == old_ready["state"]
        assert before_patch["steps"] == old_ready["steps"][target:]

        repeated_patch = responses[cursor]
        cursor += 1

        assert repeated_patch == patched
        assert responses[cursor] == {"event": "quit"}

        print(
            f"[PASS] {name}, "
            f"interval={interval}, "
            f"steps={old_ready['step_count']}->{new_count}"
        )


def main():
    tests = [
        (
            "equal_length",
            1,
            [
                (10, "30f30500000000000000")
            ],
            {0: 10, 3: 15}
        ),
        (
            "longer_instruction",
            2,
            [
                (20, "30f00700000000000000"),
                (30, "00")
            ],
            {0: 7, 3: 3}
        ),
        (
            "shorter_instruction",
            1,
            [
                (10, "10"),
                (11, "6003"),
                (13, "00"),
                (14, "00" * 9)
            ],
            {0: 10, 3: 10}
        )
    ]

    intervals = [1, 3, 20]
    passed = 0
    total = len(tests) * len(intervals)

    for name, target, patches, expected in tests:
        for interval in intervals:
            try:
                test_patch(
                    name,
                    target,
                    patches,
                    expected,
                    interval
                )

                passed += 1

            except Exception as error:
                print(
                    f"[FAIL] {name}, "
                    f"interval={interval}: {error!r}"
                )

    print("=" * 50)
    print(f"PATCH TESTS PASSED: {passed}/{total}")
    if passed == total:
        print("ALL PATCH TESTS PASSED")
        return 0
    return 1
if __name__ == "__main__":
    raise SystemExit(main())
