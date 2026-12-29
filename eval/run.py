"""Runs the evaluations. There are none yet: each step of the plan adds its own.

Data goes in eval/data/dev and eval/data/held_out. Only totals are ever printed
for held_out. eval/results.json is written only when something was measured.
"""

import argparse
import sys
from pathlib import Path


def count_files(folder: Path) -> int:
    if not folder.is_dir():
        return 0
    return sum(1 for p in folder.rglob("*") if p.is_file() and p.name != ".gitkeep")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).parent / "data")
    data = parser.parse_args().data

    counts = {split: count_files(data / split) for split in ("dev", "held_out")}
    if not any(counts.values()):
        print("No evaluation data yet. Nothing was measured and no results were written.")
        return 0

    print(f"Found {counts['dev']} dev and {counts['held_out']} held-out files, "
          "but no evaluation is written for them yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
