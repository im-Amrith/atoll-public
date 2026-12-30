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


def main() -> int:
    rest = sorted(p.name for p in TESTS.glob("test_*.py") if p.name not in [*BIG, "test_attack.py", "test_attack_1b.py"])
    start, parts = time.perf_counter(), []
    jobs = [([name], []) for name in BIG] + [(["test_attack.py"], ["-k", "postgres"]),
                                             (["test_attack.py"], ["-k", "not postgres"]), (["test_attack_1b.py"], ["-k", "postgres"]),
                                             (["test_attack_1b.py"], ["-k", "not postgres"]), (rest, [])]
    for files, chosen in jobs:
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
    sys.exit(main())
