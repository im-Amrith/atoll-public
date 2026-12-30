"""Measures moving a chat. marking: does the code see which answers are right?

    python eval/moves.py marking [--show]        practice data only
"""

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def rows(split: str) -> list[dict]:
    return [json.loads(x) for x in (ROOT / "eval" / "data" / split / "handoffs.jsonl").read_text(encoding="utf-8").splitlines()]


def marking(split: str, show: bool = False) -> dict:
    """Each other right wording and each wrong answer, against the right one. The simple method: the same text."""
    from atoll import pack
    ours, simple = Counter(), Counter()
    for chat in rows(split):
        for q in chat["questions"]:
            for truth, said in [("right", x) for x in q["accept"]] + [("wrong", q["wrong"])]:
                got = pack.mark(q["a"], said)
                ours[f"{truth}, marked {got}"] += 1
                simple[f"{truth}, marked {'right' if said.casefold() == q['a'].casefold() else 'wrong'}"] += 1
                if show and (truth == "wrong") == (got == "right"):
                    print(f"{truth:6}{got:8}{q['a']}  <-  {said}")
    return {"atoll": dict(sorted(ours.items())), "same_text": dict(sorted(simple.items()))}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(marking("dev", "--show" in sys.argv), indent=1))
