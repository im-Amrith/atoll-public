"""Runs every test, split into parts that run at the same time.

    python scripts/test.py

The same tests as "python -m pytest backend -q", only quicker.
"""

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "backend" / "tests"
BIG = ["test_people.py", "test_hosting.py", "test_upgrades.py", "test_cards.py", "test_agents.py", "test_log.py"]
BOTH = ["test_attack.py", "test_attack_1b.py", "test_attack_2.py", "test_ripple.py", "test_clash.py", "test_attack_3.py", "test_connect.py", "test_imports.py", "test_helper.py", "test_handoff.py"]  # split in two: one half for each database


def main() -> int:
    rest = sorted(p.name for p in TESTS.glob("test_*.py") if p.name not in [*BIG, *BOTH])
    start, parts = time.perf_counter(), []
    jobs = [([name], []) for name in BIG] + [([name], ["-k", half]) for name in BOTH for half in ("postgres", "not postgres")]
    for number, (files, chosen) in enumerate([*jobs, (rest, [])]):
        # A folder of its own, because pytest cleans up the shared one while other parts still use it.
        chosen = [*chosen, "--basetemp", str(ROOT / ".cache" / "tests" / str(number))]
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", *chosen,
                   *(str(TESTS / name) for name in files)]
        parts.append(subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      encoding="utf-8", errors="replace"))
    failed = False
    for part in parts:
        output = part.communicate()[0]
        failed |= part.returncode != 0
        print(output if part.returncode else output.strip().splitlines()[-1])
    print(f"{'Some tests FAILED' if failed else 'All tests passed'} in {time.perf_counter() - start:.0f} s")
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a failure can hold any letters
    sys.exit(main())
