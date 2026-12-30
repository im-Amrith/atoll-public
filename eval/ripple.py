"""Step 3: disagreements on practice pairs, and a SIMULATION of made-up teams. Prints every mistake.

    python eval/ripple.py            prints
    python eval/ripple.py --write    also writes the simulation to eval/results.json
"""

import json
import random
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


def team(rng: random.Random):
    """A made-up team: who relies on what. "X" is the decision that changes. Older things come first."""
    from atoll.planner import Item
    count = rng.randint(10, 40)
    ids, edges = [f"i{n}" for n in range(count)], []
    for n, item in enumerate(ids):
        for _ in range(rng.choice([0, 1, 1, 1, 2, 2, 3])):
            edges.append((item, rng.choice(["X", "Y", *ids[:n]]), True))  # Y is another decision, which does not change
        if n and rng.random() < 0.05:
            edges.append((ids[rng.randrange(n)], item, True))  # now and then a circle
    ages = list(range(count))
    if rng.random() < 0.5:
        rng.shuffle(ages)  # work is often recorded in another order than it depends on
    items = [Item(i, rng.random() < 0.3, False, False, age) for i, age in zip(ids, ages)]
    return [*items, Item("Y", True, False, False, -1)], sorted(set(edges))


def simulate(teams: int = 100, lost: float = 0.2) -> dict:
    from atoll.planner import plan
    rng = random.Random(20261230)
    redone, out = Counter(), Counter()
    for _ in range(teams):
        items, edges = team(rng)
        full = plan("X", items, edges)
        needed = {i for i, x in full.items.items() if x.group == "must"}
        inside = [(a, b) for a, b, _ in edges if a in needed and b in needed and a != b]

        def twice(order: list[str]) -> int:
            place = {x: n for n, x in enumerate(order)}
            return sum(place[a] < place[b] for a, b in inside)
        mixed = sorted(needed)
        rng.shuffle(mixed)
        redone["atoll"] += twice(full.order)
        redone["oldest_first"] += twice([x.id for x in sorted(items, key=lambda x: x.age) if x.id in needed])
        redone["no_order"] += twice(mixed)
        redone["work_items"] += len(needed)
        kept = [e for e in edges if rng.random() >= lost]
        less = plan("X", items, kept)
        for i in needed:
            out[less.items[i].group] += 1
        out["needless"] += sum(x.group == "check" for i, x in less.items.items() if i not in needed)
        out["truly_not_affected"] += len(less.items) - len(needed)
    return {"SIMULATED": f"{teams} made-up teams, not real work. All links are known in the first part.", "done_twice": dict(redone),
            "links_missing": {"share_removed": lost, "affected": out["must"] + out["check"] + out["none"], "still_must_change": out["must"],
                              "shown_as_should_check": out["check"], "silently_missed": out["none"], "needless_checks": out["needless"],
                              "truly_not_affected": out["truly_not_affected"]}}


if __name__ == "__main__":
    print(json.dumps(clashes(ROOT / "eval/data/dev/clashes.jsonl", show=True)))
    made_up = simulate()
    print(json.dumps(made_up, indent=1))
    if "--write" in sys.argv:
        file = ROOT / "eval/results.json"
        results = json.loads(file.read_text(encoding="utf-8"))
        results["step_3_simulation"] = made_up
        file.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
