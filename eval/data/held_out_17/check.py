"""Self-check of handoffs.jsonl: counts, shape, lengths, and that answers can be found."""
import collections, datetime, json, pathlib, re, sys

STOP = set("a an the of in on at to for with and or it is its they their he she his her them that this no not only by from as be are was would so".split())
rows = [json.loads(x) for x in (pathlib.Path(__file__).parent / "handoffs.jsonl").read_text(encoding="utf-8").splitlines()]
bad = []
KEYS = {"q", "a", "accept", "wrong", "about"}
ABOUT = {"decision": 3, "reason": 2, "changed": 2, "rejected": 1, "detail": 2}
norm = lambda s: " " + " ".join(re.findall(r"\w+", s.lower())) + " "


def found(q, text):
    """Exact words of the answer or an accepted wording, else its digits."""
    for v in [q["a"]] + q["accept"]:
        if norm(v) in norm(text):
            return "exact"
    digits = re.findall(r"\d+", q["a"])
    if digits and all(f" {d} " in norm(text) for d in digits):
        return "digits"
    words = [w for w in norm(q["a"]).split() if w not in STOP]
    return "words" if words and all(w in norm(text).split() for w in words) else ""


if len(rows) != 20: bad.append(("rows", len(rows)))
if len({r["id"] for r in rows}) != len(rows): bad.append("double id")
if len({r["text"] for r in rows}) != len(rows): bad.append("double text")
how = collections.Counter()
for r in rows:
    i, t = r["id"], r["text"]
    if set(r) != {"id", "text", "goal", "next_step", "questions", "later", "questions_later"}: bad.append((i, "keys"))
    n = len(t.split())
    print(i, n, "words")
    if not 900 <= n <= 1600: bad.append((i, "words", n))
    if not r["goal"] or not r["next_step"]: bad.append((i, "goal"))
    stamps = [re.match(r"\[(\d{4}-\d\d-\d\d \d{1,2}:\d\d)\] [^:]+: \S", x) for x in t.split("\n")]
    if not all(stamps): bad.append((i, "line shape")); continue
    times = [datetime.datetime.strptime(m[1], "%Y-%m-%d %H:%M") for m in stamps]
    if times != sorted(times): bad.append((i, "time order"))
    if len(r["questions"]) != 10 or collections.Counter(q["about"] for q in r["questions"]) != ABOUT: bad.append((i, "mix"))
    if len(r["later"]) != 2 or len(r["questions_later"]) != 2: bad.append((i, "later count"))
    for q in r["questions"] + r["questions_later"]:
        if set(q) != KEYS or not 2 <= len(q["accept"]) <= 3 or len(q["a"].split()) > 8: bad.append((i, "shape", q["q"]))
        if norm(q["wrong"]) in [norm(v) for v in [q["a"]] + q["accept"]]: bad.append((i, "wrong is right", q["q"]))
    for q in r["questions"]:
        f = found(q, t); how[f] += 1
        if not f: bad.append((i, "answer not in text", q["q"]))
    for l, q in zip(r["later"], r["questions_later"]):
        if set(l) != {"subject", "old_value", "value", "text", "reason", "agreed_at"}: bad.append((i, "later keys"))
        if norm(l["old_value"]) not in norm(t): bad.append((i, "old value not in text", l["subject"]))
        if norm(l["value"]) in norm(t): bad.append((i, "new value in text", l["subject"]))
        if q["a"] != l["value"] or q["wrong"] != l["old_value"] or q["about"] != "later": bad.append((i, "later question", l["subject"]))
        if not times[-1] < datetime.datetime.fromisoformat(l["agreed_at"]) < datetime.datetime(2026, 12, 28): bad.append((i, "agreed_at"))
print("answers found:", dict(how))
for b in bad: print("BAD", b)
print("FAILED" if bad else "PASSED", len(rows), "chats,", sum(len(r["questions"]) for r in rows), "questions,", sum(len(r["questions_later"]) for r in rows), "later questions")
sys.exit(bool(bad))
