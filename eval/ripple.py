"""Step 3 on practice data: disagreements between two cards. Prints every mistake.  python eval/ripple.py"""

import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]


def pairs(file: Path):
    for line in file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            yield row, SimpleNamespace(**row["a"]), SimpleNamespace(**row["b"])


def clashes(file: Path, show: bool = False) -> dict:
    """warned: says that they disagree. asked: asks a person. The baseline: the same words as subject, and another value."""
    from atoll import clash
    from atoll.subjects import subject_key, value_key
    ours, simple = Counter(), Counter()
    for row, a, b in pairs(file):
        same, truth = subject_key(a.subject) == subject_key(b.subject), "yes" if row["disagree"] else "no"
        answer = clash.compare(a, b, same) or "nothing"
        ours[truth, answer] += 1
        simple[truth, "disagree" if same and a.value and b.value and value_key(a.value) != value_key(b.value) else "nothing"] += 1
        if show and (truth == "yes") != (answer != "nothing"):
            print("MISSED" if truth == "yes" else "FALSE " + answer, row.get("kind", ""), "|", a.subject, ":", a.value, "|", b.subject, ":", b.value)

    def total(x: Counter) -> dict:
        return {"disagree": sum(n for (t, _), n in x.items() if t == "yes"), "warned": x["yes", "disagree"], "asked": x["yes", "ask"],
                "missed": x["yes", "nothing"], "do_not": sum(n for (t, _), n in x.items() if t == "no"),
                "warned_wrongly": x["no", "disagree"], "asked_needlessly": x["no", "ask"]}
    return {"atoll": total(ours), "baseline": total(simple)}


if __name__ == "__main__":
    print(json.dumps(clashes(ROOT / "eval/data/dev/clashes.jsonl", show=True), indent=1))
