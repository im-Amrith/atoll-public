"""Compares hosted models with the plain rules and with word search. Costs credits, so every call is kept and paid only once.

    python eval/hosted.py once                              unseen data, one time only
    python eval/hosted.py questions|chats|pairs MODEL... [--show]     practice data. --show prints every mistake
"""

import hashlib
import json
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
import httpx  # noqa: E402

from atoll import hosted  # noqa: E402

LEDGER, KEPT = ROOT / ".cache" / "adaption_ledger", ROOT / ".cache" / "adaption_calls"
MOST = 50.0  # dollars, for everything before training
PACE = 2.6  # seconds between two calls. The free plan allows 25 calls a minute for the whole account, so run one of these at a time
STARTED = round(time.time())
lock = threading.Lock()


def key() -> str:
    if os.environ.get("ADAPTION_API_KEY"):
        return os.environ["ADAPTION_API_KEY"]
    lines = (ROOT / ".env").read_text(encoding="utf-8").splitlines()
    return next(x.split("=", 1)[1].strip().strip("\"'") for x in lines if x.startswith("ADAPTION_API_KEY="))


def spent() -> float:
    """Every program writes a file of its own here, because two that write one file at once garble it."""
    return sum(json.loads(x)["cost"] for f in LEDGER.glob("*.jsonl") for x in f.read_text().splitlines())


class Asker:
    """Makes the calls, writes down what each cost, and stops at the limit."""

    def __init__(self, model: str, what: str):
        self.model, self.what, self.web, self.key = model, what, httpx.Client(), key()
        self.cost, self.failed, self.took, self.next = 0.0, 0, [], 0.0
        KEPT.mkdir(parents=True, exist_ok=True)
        LEDGER.mkdir(parents=True, exist_ok=True)

    def __call__(self, rules: str, words: str, shape: dict, tokens: int) -> dict:
        file = KEPT / (hashlib.sha256(json.dumps([self.model, rules, words, shape, tokens]).encode()).hexdigest()[:32] + ".json")
        if file.exists():
            return json.loads(file.read_text(encoding="utf-8"))
        why = ""
        for turn in range(4):
            with lock:
                if spent() > MOST:
                    raise SystemExit("The limit of 50 dollars is reached.")
                self.next = max(self.next + PACE, time.monotonic())
                wait = self.next - time.monotonic()
            time.sleep(wait if wait > 0 else 0)
            began, cost, said = time.perf_counter(), 0.0, None
            try:
                said, cost = hosted.call(self.web, self.key, self.model, rules, words, shape, tokens, 60)
            except hosted.Failed as error:
                cost, why = error.cost, str(error)
            with lock:
                self.took.append(time.perf_counter() - began)
                self.cost += cost
                with (LEDGER / f"{STARTED}-{os.getpid()}.jsonl").open("a") as f:
                    f.write(json.dumps({"at": round(time.time()), "model": self.model, "for": self.what, "cost": cost, "problem": "" if said else why}) + "\n")
            if said is not None:
                file.write_text(json.dumps(said, ensure_ascii=False), encoding="utf-8")
                return said
            if why != "too many calls":
                break
            time.sleep(20)
        self.failed += 1
        raise hosted.Failed(why)

    def about(self) -> dict:
        took = sorted(self.took) or [0]
        return {"dollars": round(self.cost, 5), "failed": self.failed, "seconds_median": round(took[len(took) // 2], 2), "seconds_slowest": round(took[-1], 2)}


def pairs(ask, file: Path, show: bool) -> dict:
    """What the rules say and what the model says about each pair, against the truth."""
    from atoll import clash
    from atoll.subjects import subject_key
    from ripple import pairs as read

    def one(row):
        r, a, b = row
        rule = clash.compare(a, b, subject_key(a.subject) == subject_key(b.subject)) or "nothing"
        try:
            said = hosted.judge(ask, *({k: getattr(x, k) for k in ("type", "subject", "value", "text")} for x in (a, b)))
        except hosted.Failed:
            said = "failed"
        return "yes" if r["disagree"] else "no", rule, said, r.get("kind", ""), f"{a.subject}: {a.value or a.text} | {b.subject}: {b.value or b.text}"
    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(one, list(read(file))))
    if show:
        for truth, rule, said, kind, words in out:
            if (truth == "yes") != (said == "disagree"):
                print("MISSED" if truth == "yes" else "FALSE ", said, "rules:", rule, "|", kind, "|", words)
    return {"truth, rules, model": {" / ".join(k): n for k, n in sorted(Counter(x[:3] for x in out).items())}}


def chats(ask, file: Path, show: bool) -> dict:
    from remember import rows
    data, n = rows(file), Counter()

    def one(chat):
        try:
            return [x["quote"] for x in hosted.decisions(ask, "", chat["text"])]
        except hosted.Failed:
            return None
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(one, data))
    for chat, quotes in zip(data, answers):
        want = [d["evidence"] for d in chat["decisions"]]
        n["decisions"] += len(want)
        if quotes is None:
            n["chats_failed"] += 1
            continue
        got = [w for w in want if any(q in w or w in q for q in quotes)]
        extra = [q for q in quotes if not any(q in w or w in q for w in want)]
        n["found"] += len(got)
        n["proposals"] += len(quotes)
        n["not_a_decision"] += len(extra)
        if show:
            for w in want:
                if w not in got:
                    print("MISSED", chat["id"], w)
            for q in extra:
                print("EXTRA ", chat["id"], q)
    return dict(n)


def questions(ask, file: Path, show: bool) -> dict:
    """The whole way through ask.py, as the site does it. Each worker has a team of its own, because a team has one clock."""
    from types import SimpleNamespace

    import remember
    from sqlalchemy import update

    from atoll import db
    history = next(file.parent.glob("history.json"), ROOT / "eval" / "data" / "dev" / "history.json")
    asked, n = remember.rows(file), Counter()

    def some(part):
        engine = remember.new_engine()
        team, out = remember.Team(engine, json.loads(history.read_text(encoding="utf-8"))), []
        with db.writing(engine) as c:
            c.execute(update(db.team).values(helper_on=True))
            c.execute(update(db.person).values(helper_private=True))
        team.store.helper = SimpleNamespace(key="x", asker=lambda viewer: ask)
        for q in part:
            answer = team.ask(q)
            out.append((q, answer, remember.judge(q, answer)))
        engine.dispose()
        return out
    with ThreadPoolExecutor(4) as pool:
        out = [x for part in pool.map(some, [asked[i::4] for i in range(4)]) for x in part]
    for q, answer, verdict in out:
        n[verdict] += 1
        n["without_model"] += not answer["helped"]
        n["wrong_and_sure"] += verdict == "wrong" and answer["sure"] == "recorded"
        if show and verdict != "right":
            print(f"{verdict:7}{q['mode']:5}{q['question']}  want {q['answer']} got {[c['id'] for c in answer['cards']]} {answer['sure']} {answer['helped']}")
    return {"questions": len(asked), **n}


def once(split: str = "held_out_6") -> None:
    """The rules, word search and the model on sets that nobody has looked at. Only totals, and only one time."""
    import subprocess

    import remember
    import ripple
    import run

    from atoll import helper
    file, data = ROOT / "eval" / "results.json", ROOT / "eval" / "data" / split
    results = json.loads(file.read_text(encoding="utf-8"))
    if "hosted_model" in results:
        raise SystemExit("This was measured already. The set is spent. Write a new one for a new measurement.")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    ask, found = Asker(helper.MODEL, "unseen, once"), {}
    found["questions"] = remember.questions(remember.new_engine(), split) | {"with_model": questions(ask, data / "questions.jsonl", False)}
    found["chats"] = remember.chats(split) | {"with_model": chats(ask, data / "chats.jsonl", False)}
    found["disagreements"] = ripple.clashes(data / "clashes.jsonl") | {"with_model": pairs(ask, data / "clashes.jsonl", False)}
    results["hosted_model"] = {"date": time.strftime("%Y-%m-%d %H:%M"), "machine": run.machine(), "commit": commit, "model": helper.MODEL,
                               "company": hosted.COMPANY, "calls": ask.about(), **found}
    file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results["hosted_model"], indent=1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["once"]:
        raise SystemExit(once())
    what, *names = sys.argv[1:]
    for model in [x for x in names if x != "--show"]:
        ask = Asker(model, what)
        for file in {"questions": ["dev/questions.jsonl", "spent_3/questions.jsonl"], "pairs": ["dev/clashes.jsonl"], "chats": ["dev/chats.jsonl", "spent_3/chats.jsonl"]}[what]:
            work = {"questions": questions, "pairs": pairs, "chats": chats}[what]
            print(model, file, json.dumps(work(ask, ROOT / "eval" / "data" / file, "--show" in names)))
        print(model, json.dumps(ask.about()), "spent in all:", round(spent(), 4), flush=True)
