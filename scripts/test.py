"""Runs every test, split into parts that run at the same time.

    python scripts/test.py

The same tests as "python -m pytest backend -q", only quicker. Tests that measure speed run at the end, by themselves.
"""

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "backend" / "tests"
AT_ONCE = int(os.environ.get("ATOLL_TEST_PARTS", 12))  # parts at the same time. Fewer need less memory
BIG = ["test_people.py", "test_hosting.py", "test_upgrades.py", "test_cards.py", "test_agents.py", "test_log.py"]
BOTH = ["test_attack.py", "test_attack_1b.py", "test_attack_2.py", "test_ripple.py", "test_clash.py", "test_attack_3.py", "test_connect.py", "test_imports.py", "test_helper.py", "test_handoff.py", "test_attack_7.py", "test_attack_7b.py", "test_demo.py", "test_crew.py", "test_attack_8.py"]  # split in two: one half for each database


def run(number: int, files: list[str], chosen: list[str]) -> tuple[int, str]:
    # A folder of its own, because pytest cleans up the shared one while other parts still use it.
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", *chosen,
               "--basetemp", str(ROOT / ".cache" / "tests" / str(number)), *(str(TESTS / name) for name in files)]
    done = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    print(done.stdout if done.returncode else done.stdout.strip().splitlines()[-1], flush=True)
    return done.returncode, done.stdout


def main() -> int:
    every = sorted(p.name for p in TESTS.glob("test_*.py"))
    rest, start = [n for n in every if n not in [*BIG, *BOTH]], time.perf_counter()
    jobs = [([name], half) for name in BOTH for half in ("postgres", "not postgres")] + [([name], "") for name in BIG] + [(rest, "")]
    (ROOT / ".cache" / "tests").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        parts = list(pool.map(lambda x: run(x[0], x[1][0], ["-m", "not alone", *(["-k", x[1][1]] if x[1][1] else [])]), enumerate(jobs)))
    print("Now the speed tests, with nothing else running:", flush=True)
    parts.append(run(len(jobs), every, ["-m", "alone"]))
    count = lambda word: sum(int(n) for _, out in parts for n in re.findall(rf"(\d+) {word}", out.strip().splitlines()[-1]))
    failed = any(code for code, _ in parts)
    print(f"{'Some tests FAILED' if failed else 'All tests passed'}: {count('passed')} passed, {count('failed')} failed, {count('error')} errors, "
          f"{count('skipped')} skipped, in {time.perf_counter() - start:.0f} s")
    return int(failed)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # a failure can hold any letters
    sys.exit(main())
