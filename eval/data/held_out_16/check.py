"""Self-check of this set: shape, counts, IDs, time order, and lists recomputed from the cards."""
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
DEV = HERE.parent / "dev"


def load(folder):
    hist = json.loads((folder / "history.json").read_text(encoding="utf-8"))
    lines = (folder / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    return hist, [json.loads(x) for x in lines if x.strip()]


hist, qs = load(HERE)
dev, dev_qs = load(DEV)
people = {p["name"]: p for p in hist["people"]}
cards = {c["id"]: c for c in hist["cards"]}
ts = datetime.fromisoformat

# shape
assert list(hist) == list(dev)
assert all(list(p) == list(dev["people"][0]) for p in hist["people"])
assert all(list(c) == list(dev["cards"][0]) for c in hist["cards"])
assert all(list(q) == list(dev_qs[0]) for q in qs)
assert {c["type"] for c in cards.values()} <= {c["type"] for c in dev["cards"]}

# counts
assert len(people) == 6 and len({p["timezone"] for p in people.values()}) >= 3
assert sum(p["left"] for p in people.values()) == 1
assert len(hist["cards"]) == len(cards) == 60
assert Counter(c["status"] for c in cards.values()) == dict(agreed=42, proposed=10, replaced=4, dropped=2, disputed=2)
assert len(qs) == len({q["question"].lower() for q in qs}) == 60
assert Counter(q["mode"] for q in qs) == dict(one=40, none=12, list=8)


def offset_ok(stamp, person):
    d = ts(stamp)
    return d.utcoffset() == d.astimezone(ZoneInfo(people[person]["timezone"])).utcoffset()


# cards
previous = None
replaced = set()
leaver = next(n for n, p in people.items() if p["left"])
last_day = date(2026, 11, 27)
for c in hist["cards"]:
    made, shared = ts(c["created_at"]), ts(c["shared_at"])
    assert made < shared and offset_ok(c["created_at"], c["owner"]) and offset_ok(c["shared_at"], c["owner"])
    assert date(2026, 10, 1) <= made.date() <= date(2026, 12, 31)
    assert previous is None or previous < made, c["id"]
    previous = made
    assert c["owner"] in people and (c["owner"] != leaver or made.date() <= last_day)
    if c["status"] in ("agreed", "replaced"):
        done = ts(c["agreed_at"])
        assert shared < done, c["id"]
        assert c["agreed_by"] in people and c["agreed_by"] != c["owner"] and offset_ok(c["agreed_at"], c["agreed_by"])
        assert c["agreed_by"] != leaver or done.date() <= last_day
    else:
        assert c["agreed_by"] is None and c["agreed_at"] is None
    if c["replaces"]:
        old = cards[c["replaces"]]
        assert old["status"] == "replaced" and old["subject"] == c["subject"] and ts(old["agreed_at"]) < made
        replaced.add(old["id"])
assert replaced == {c["id"] for c in cards.values() if c["status"] == "replaced"}

# questions
for q in qs:
    asked = ts(q["asked_at"])
    assert q["asked_by"] in people and not people[q["asked_by"]]["left"] and offset_ok(q["asked_at"], q["asked_by"])
    assert {"one": len(q["answer"]) == 1, "none": q["answer"] == [], "list": len(q["answer"]) > 1}[q["mode"]]
    assert len(set(q["answer"])) == len(q["answer"])
    for a in q["answer"]:
        assert ts(cards[a]["agreed_at"] or cards[a]["shared_at"]) < asked, q["question"]


def decided(asker, first, last, by=None):
    zone = ZoneInfo(people[asker]["timezone"])
    return [c["id"] for c in hist["cards"] if c["type"] == "decision" and c["agreed_at"]
            and first <= ts(c["agreed_at"]).astimezone(zone).date() <= last and by in (None, c["agreed_by"])]


seen = 0
for q in (q for q in qs if q["mode"] == "list"):
    text, who, day = q["question"].lower(), q["asked_by"], ts(q["asked_at"]).date()
    monday = day - timedelta(days=day.weekday())
    if "last week" in text:
        want = decided(who, monday - timedelta(days=7), monday - timedelta(days=1))
    elif "yesterday" in text:
        want = decided(who, day - timedelta(days=1), day - timedelta(days=1))
    elif "grethe" in text:
        want = decided(who, date(2026, 10, 1), day, "Grethe")
    elif "otieno" in text:
        want = decided(who, date(2026, 11, 1), date(2026, 11, 30), "Otieno")
    elif "5 to 10 november" in text:
        want = decided(who, date(2026, 11, 5), date(2026, 11, 10))
    elif "waiting for a yes" in text:
        want = [c["id"] for c in hist["cards"] if c["type"] == "decision" and c["status"] == "proposed"]
    else:
        want = [c["id"] for c in hist["cards"] if c["subject"].endswith(" title") and c["status"] == "agreed"]
    assert want == q["answer"], (q["question"], want, q["answer"])
    seen += 1
assert seen == 8
print("OK:", len(cards), "cards,", len(qs), "questions,", seen, "lists recomputed")
