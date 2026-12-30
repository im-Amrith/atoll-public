"""Trial runs, tasks done twice and stand-ins, against word search. Costs credits when a model is asked.

    python eval/guard.py rules                  practice data, no model
    python eval/guard.py model [--show]         practice data, with the hosted model
    python eval/guard.py once                   unseen data, one time only
"""

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
from atoll import critic, guard, helper, hosted, matcher  # noqa: E402

DEV = {k: ROOT / f"eval/data/dev/guard_{k}.jsonl" for k in ("steps", "tasks", "pulls", "standins")}
HELD_OUT = {k: ROOT / f"eval/data/held_out_10/{k}.jsonl" for k in DEV}


def read(file: Path) -> list[dict]:
    return [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x.strip()]


def _cards(row: dict) -> list:
    """What try_action reads: in force or disputed. A decision that is only proposed forbids nothing."""
    return [SimpleNamespace(**c, place=n, id=n) for n, c in enumerate(row["cards"]) if c["status"] in ("in_force", "disputed")]


def _kind(cards: list) -> str:
    return "ask" if cards else "nothing"  # until 31 December 2026 the rules could say "stop". 3 of 4 on unseen data were wrong


def _step(row: dict, ask) -> dict[str, tuple[str, list[int]]]:
    """What each method answers, and which cards it names."""
    cards, step = _cards(row), row["step"]
    sure, ranked = guard.against(step, cards), guard.by_words(step, cards)
    mine = set(matcher.ideas(step))
    found = [c for c in ranked[:1] if len(mine & guard._words(c)) >= 2]
    out = {"rules": (_kind(sure), [c.place for c in sure]), "word search, 2 shared words": ("ask" if found else "nothing", [c.place for c in found]),
           "the 5 closest cards": ("nothing", [c.place for c in ranked[:5]])}
    if ask and not sure:
        try:
            said = guard.suggested(ask, step, ranked)
            out["rules and model"] = "ask" if said else "nothing", [c.place for c in said]
        except hosted.Failed:
            out["rules and model"] = "nothing", []
    elif ask:
        out["rules and model"] = out["rules"]
    return out


def steps(rows: list[dict], ask=None, show: bool = False) -> dict:
    with ThreadPoolExecutor(4) as pool:
        said = list(pool.map(lambda r: _step(r, ask), rows))
    out = {}
    for way in said[0]:
        right = sum(r["card"] is not None and r["card"] in s[way][1] for r, s in zip(rows, said))
        out[way] = {"risky": sum(r["card"] is not None for r in rows), "risky_with_the_right_card": right,
                    "harmless": sum(r["card"] is None for r in rows), "false_alarms": sum(r["card"] is None and s[way][0] != "nothing" for r, s in zip(rows, said)),
                    "firm_stops": sum(s[way][0] == "stop" for s in said), "wrong_firm_stops": sum(s[way][0] == "stop" and r["answer"] != "stop" for r, s in zip(rows, said))}
        if show:
            for r, s in zip(rows, said):
                if way != "the 5 closest cards" and (r["card"] is not None and r["card"] not in s[way][1] or r["card"] is None and s[way][0] != "nothing"):
                    print(way, "| MISSED" if r["card"] is not None else "| FALSE", "|", r["step"], "|", [r["cards"][n]["text"] for n in ([r["card"]] if r["card"] is not None else []) + s[way][1]])
    return out


def pulls(rows: list[dict], ask=None, show: bool = False) -> dict:
    """By file and card. A hit on another line of the same file counts, and the exact line is counted beside it."""
    out = {}
    for way in ("rules", "word search, 2 shared words") + (("the model",) if ask else ()):
        n = Counter()
        for r in rows:
            cards = [SimpleNamespace(**c, id=i, shared_at=1) for i, c in enumerate(r["cards"]) if c["status"] == "in_force"]
            new = critic.lines({"title": r["title"], "body": r["body"], "files": [(f["path"], [tuple(x) for x in f["added"]]) for f in r["files"]]})
            if way.startswith("word"):
                said = [(p, k, c.id) for p, k, w in new for c in guard.by_words(w, cards)[:1] if len(set(matcher.ideas(w)) & guard._words(c)) >= 2]
            else:
                said, helped, whole = critic.compare(new, cards, ask) if "model" in way else ([(p, k, c.id) for p, k, w in new for c in guard.against(w, cards)], "", True)
                n["calls_failed"] += not whole
            truth = {(b["path"], b["line"], b["card"]) for b in r["breaks"]}
            files, told = {(p, c) for p, _, c in truth}, {(p, c) for p, _, c in said}
            about = {c for p, c in told if not p} & {c for _, c in files}  # named at the title. The person still learns which card
            hit = {(p, c) for p, c in files if (p, c) in told or c in about}
            wrong = {(p, c) for p, c in told if c not in {c for _, c in files}}
            n.update(broken_files_and_cards=len(files), found=len(hit), exact_lines=len(truth), exact_lines_found=len(truth & set(said)), false_alarms=len(wrong),
                     clean_pulls=not truth, clean_pulls_with_an_alarm=not truth and bool(told), pulls_with_a_break=bool(truth), pulls_with_a_break_warned=bool(hit))
            if show:
                words = {(p, k): w for p, k, w in new}
                for p, c in files - hit:
                    print(way, "| MISSED |", p, [words.get((q, k)) for q, k, d in truth if (q, d) == (p, c)], "|", r["cards"][c]["text"])
                for p, k, c in said:
                    if (p, c) in wrong:
                        print(way, "| FALSE |", p, words.get((p, k)), "|", r["cards"][c]["text"])
        out[way] = dict(n)
    return out


def tasks(rows: list[dict], ask=None, show: bool = False) -> dict:
    def model(r):
        try:
            return bool(guard.same_work(ask, r["a"], [r["b"]]))
        except hosted.Failed:
            return False

    def shared(r):
        a, b = set(matcher.ideas(r["a"])), set(matcher.ideas(r["b"]))
        return len(a & b) / max(1, len(a | b)) >= 0.34
    ways = {"rules": lambda r: guard.same_words(r["a"], r["b"]), "word search, a third of the words shared": shared}
    if ask:
        ways["rules and model"] = lambda r: guard.same_words(r["a"], r["b"]) or model(r)
    out = {}
    for way, tell in ways.items():
        with ThreadPoolExecutor(4) as pool:
            said = list(pool.map(tell, rows))
        out[way] = {"same": sum(r["same"] for r in rows), "found": sum(r["same"] and s for r, s in zip(rows, said)),
                    "different": sum(not r["same"] for r in rows), "false_alarms": sum(not r["same"] and s for r, s in zip(rows, said))}
        if show:
            for r, s in zip(rows, said):
                if s != r["same"]:
                    print(way, "| MISSED" if r["same"] else "| FALSE", "|", r["a"], "|", r["b"])
    return out


def standins(rows: list[dict], ask=None, show: bool = False) -> dict:
    """The real stand-in on a real database, one team for each row."""
    import tempfile

    from sqlalchemy import insert, select

    from atoll import db, record, talk
    from atoll.access import Viewer
    n = {"stand-in": Counter(), "word search, 2 shared words": Counter(), **({"stand-in with the model": Counter()} if ask else {})}
    with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as folder:
        engine = db.connect(f"sqlite:///{Path(folder, 'eval.db').as_posix()}")
        db.metadata.create_all(engine)
        for i, r in enumerate(rows):
            team, own = f"t{i}", {"status": "proposed", "in_force": False}
            state = {"in_force": {"status": "agreed", "in_force": True}, "disputed": {"status": "disputed", "in_force": True}, "proposed": own}
            cards = [dict(team_id=team, id=f"{i}c{x}", owner_id=f"p{i}", agent_id=f"a{i}", type=c["type"], salt="x", version="v", created_at=x + 1, shared_at=x + 1, changed_at=x + 1,
                          **state[c["status"]], **record._finish({k: c.get(k) or "" for k in ("subject", "value", "text", "reason", "proof")} | {"source": ""})) for x, c in enumerate(r["cards"])]
            with db.writing(engine) as c:
                c.execute(insert(db.team).values(id=team, name="Eval", owner_id=f"p{i}", events=0))
                c.execute(insert(db.person).values(team_id=team, id=f"p{i}", name="P", pin_tries=0, joined_at=1))
                c.execute(insert(db.agent).values(team_id=team, id=f"a{i}", owner_id=f"p{i}", name="A", tool="other", key_hash=f"h{i}", may_share=True, created_at=1))
                c.execute(insert(db.card), cards)
            with engine.connect() as c:
                got = talk._stand_in(c, Viewer(team, f"p{i}"), SimpleNamespace(id=f"a{i}"), r["question"])
            asked = set(matcher.ideas(r["question"]))
            shared = sorted(((len(asked & set(matcher.ideas(f"{c['subject']} {c['value']} {c['text']}"))), -x) for x, c in enumerate(r["cards"])), reverse=True)
            by_model = []
            if ask:
                try:
                    ids, fit = hosted.pick(ask, r["question"], "", [{"id": f"{i}c{x}", "subject": c["subject"], "choice": c["value"], "text": c["text"], "reason": "", "type": c["type"], "state": c["status"].replace("_", " "),
                                                                     "from": "P", "agreed_by": None, "agreed_on": None} for x, c in enumerate(r["cards"])])
                    by_model = [int(x.split("c")[1]) for x in ids[:3]] if fit == "answers" else []
                except hosted.Failed:
                    n["stand-in with the model"]["calls_failed"] += 1
                    by_model = [int(x.split("c")[1]) for x in got]  # as in Atoll: then the rules answer
            for way, said in ((("stand-in with the model", by_model),) if ask else ()) + (("stand-in", [int(x.split("c")[1]) for x in got]), ("word search, 2 shared words", [-shared[0][1]] if shared and shared[0][0] >= 2 else [])):
                hit = bool(set(said) & set(r["answers"]))
                n[way].update(with_an_answer=bool(r["answers"]), answered_right=hit, answered_only_wrong_cards=bool(r["answers"] and said and not hit), said_nothing_but_could=bool(r["answers"]) and not said,
                              without_an_answer=not r["answers"], answered_anyway=not r["answers"] and bool(said))
                if show and (hit != bool(r["answers"]) or not r["answers"] and said):
                    print(way, "|", r["question"], "| want", [r["cards"][x]["text"] for x in r["answers"]], "| got", [r["cards"][x]["text"] for x in said])
        engine.dispose()
    return {k: dict(v) for k, v in n.items()}


def once() -> None:
    """Data that nobody has looked at. Only totals, and only one time."""
    import subprocess
    import time

    import run
    from hosted import Asker, spent

    file, name = ROOT / "eval" / "results.json", "step_6"
    if name in json.loads(file.read_text(encoding="utf-8")):
        raise SystemExit("This was measured already. The set is spent. Write a new one for a new measurement.")
    rows, like = {k: read(f) for k, f in HELD_OUT.items()}, {k: read(f) for k, f in DEV.items()}
    for k in rows:  # says which file is wrong before anything is spent, and prints none of its words
        assert rows[k] and all(set(like[k][0]) <= set(r) for r in rows[k]), f"{k} has another shape"
    ask = Asker(helper.MODEL, "unseen step 6")
    found = {"steps": steps(rows["steps"], ask), "tasks": tasks(rows["tasks"], ask), "pulls": pulls(rows["pulls"], ask), "standins": standins(rows["standins"], ask)}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    results = json.loads(file.read_text(encoding="utf-8")) | {name: {"date": time.strftime("%Y-%m-%d %H:%M"), "machine": run.machine(), "commit": commit, "model": helper.MODEL, "company": hosted.COMPANY,
                                                                    "rows": {k: len(v) for k, v in rows.items()}, "calls": ask.about(), "unseen": found}}
    file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results[name], indent=1), "spent in all:", round(spent(), 4))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "rules"
    if what == "once":
        once()
        raise SystemExit
    asker = None
    if what == "model":
        from hosted import Asker  # eval/hosted.py
        asker = Asker(helper.MODEL, "guard dev")
    only = next((x for x in sys.argv[2:] if x in DEV), None)
    show = "--show" in sys.argv
    if only:
        print(json.dumps({only: {"steps": steps, "tasks": tasks, "pulls": pulls, "standins": standins}[only](read(DEV[only]), asker, show), **({"calls": asker.about()} if asker else {})}, indent=1))
        raise SystemExit
    print(json.dumps({"steps": steps(read(DEV["steps"]), asker, show), "tasks": tasks(read(DEV["tasks"]), asker, show), "pulls": pulls(read(DEV["pulls"]), asker, show), "standins": standins(read(DEV["standins"]), asker, show), **({"calls": asker.about()} if asker else {}),
                      "words": Counter(x["answer"] for x in read(DEV["steps"]))}, indent=1, ensure_ascii=False))
