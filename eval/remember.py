"""Measures step 2: questions about a made-up team, and decisions found in chats. run.py uses it.

    python eval/remember.py          practice data, with every mistake shown
"""

import json
import os
import re
import secrets
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DATA = ROOT / "eval" / "data"


def rows(file: Path) -> list[dict]:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


def at(text: str | None) -> int | None:
    return round(datetime.fromisoformat(text).timestamp() * 1000) if text else None


class Team:
    """The made-up team, written straight to a new database."""

    def __init__(self, engine, history: dict):
        from sqlalchemy import insert
        from atoll import db, record
        from atoll.access import Viewer
        self.now = 0
        self.store = record.Store(engine, "eval", lambda: self.now)
        self.people = {p["name"]: (secrets.token_hex(8), p["timezone"]) for p in history["people"]}
        team, cards, events, links = secrets.token_hex(8), [], [], []
        for i, c in enumerate(history["cards"]):
            fields = record._finish({k: c[k] or "" for k in ("subject", "value", "text", "reason", "proof")} | {"source": ""})
            changed = at(c["agreed_at"]) or at(c["shared_at"]) or at(c["created_at"])
            ends = [at(n["agreed_at"]) for n in history["cards"] if n["replaces"] == c["id"] and n["agreed_at"]]
            cards.append(dict(team_id=team, id=c["id"], owner_id=self.people[c["owner"]][0], type=c["type"], salt="x", version="v",
                              status=c["status"], in_force=bool(c["agreed_at"]) and c["status"] in ("agreed", "disputed"),
                              agreed_by=self.people[c["agreed_by"]][0] if c["agreed_by"] else None, agreed_at=at(c["agreed_at"]),
                              created_at=at(c["created_at"]), shared_at=at(c["shared_at"]), changed_at=max([changed, *ends]), **fields))
            if c["replaces"]:
                links.append(dict(team_id=team, id=f"l{i}", from_kind="card", from_id=c["id"], to_card=c["replaces"],
                                  kind="replaces", confirmed=True))
            if c["status"] == "replaced" and ends:
                events.append(dict(team_id=team, seq=len(events) + 1, id=f"e{i}", kind="card_replaced", actor_kind="person",
                                   actor_id="x", card_id=c["id"], at=ends[0], prev_hash="", hash=""))
        with db.writing(engine) as c:
            c.execute(insert(db.team).values(id=team, name="Eval", owner_id=next(iter(self.people.values()))[0], events=0))
            c.execute(insert(db.person), [dict(team_id=team, id=i, name=n, pin_tries=0, joined_at=1, zone=z)
                                          for n, (i, z) in self.people.items()])
            c.execute(insert(db.card), cards)
            for table, some in ((db.link, links), (db.event, events)):
                if some:
                    c.execute(insert(table), some)
        self.viewer = lambda name: Viewer(team, self.people[name][0])
        self.cards = {c["id"]: c for c in history["cards"]}

    def ask(self, question: dict) -> dict:
        from atoll import ask
        self.now = at(question["asked_at"])
        return ask.find(self.store, self.viewer(question["asked_by"]), question["question"])

    def simple(self, question: dict) -> dict:
        """The baseline: the cards that share the most words with the question."""
        words = {w for w in re.findall(r"\w+", question["question"].casefold()) if len(w) > 3}
        scored = sorted(((len(words & set(re.findall(r"\w+", f"{c['subject']} {c['value']} {c['text']} {c['reason']}".casefold()))), i)
                         for i, c in self.cards.items()), reverse=True)
        best = scored[0][0]
        return {"sure": "recorded" if best else "nothing", "cards": [{"id": i} for s, i in scored if best and s == best][:5]}


def judge(question: dict, answer: dict) -> str:
    got, want = [c["id"] for c in answer["cards"]], set(question["answer"])
    if question["mode"] == "none":
        return "right" if answer["sure"] == "nothing" else "unsure" if answer["sure"] == "unsure" else "wrong"
    if answer["sure"] == "nothing":
        return "missed"
    if question["mode"] == "list":
        return "right" if set(got) == want else "part" if want & set(got) else "wrong"
    if answer["sure"] == "recorded":
        return "right" if got[0] in want else "wrong"
    return "unsure" if want & set(got) else "missed"


def questions(engine, split: str, show=False, helper=None) -> dict:
    team, out = Team(engine, json.loads((next((DATA / split).glob("history.json"), DATA / "dev" / "history.json")).read_text(encoding="utf-8"))), {}
    asked = rows(DATA / split / "questions.jsonl")
    if helper:
        team.store.models = helper
    for who, work in (("with_model" if helper else "atoll", team.ask), *([] if helper else [("baseline", team.simple)])):
        counts, start = dict.fromkeys(("right", "unsure", "part", "missed", "wrong"), 0), time.perf_counter()
        for q in asked:
            answer = work(q)
            verdict = judge(q, answer)
            counts[verdict] += 1
            if show and who != "baseline" and verdict != "right":
                print(f"{verdict:7}{q['mode']:5}{q['question']}  [{q['asked_by']}, {q['asked_at']}]  want {q['answer']} got "
                      f"{[c['id'] for c in answer['cards']]} {answer['sure']} {answer['time'] or ''} {answer['names'] or ''}")
        out[who] = {"questions": len(asked), **counts, "ms_each": round((time.perf_counter() - start) * 1000 / len(asked), 1)}
    return out


def subjects(split: str, show=False) -> dict:
    """Suggested to a person, never joined. missed: not suggested. extra: suggested, but not the same."""
    from atoll.matcher import SUGGEST, alike
    from atoll.subjects import subject_key
    pairs, out = rows(next((DATA / split).glob("subjects_more.jsonl"), DATA / split / "subjects.jsonl")), {}
    ways = {"atoll": lambda a, b: alike(a, b) >= SUGGEST, "same_key_only": lambda a, b: subject_key(a) == subject_key(b)}
    for who, same in ways.items():
        found = [same(p["a"], p["b"]) for p in pairs]
        out[who] = {"same_pairs": sum(p["same"] for p in pairs), "missed": sum(p["same"] and not f for p, f in zip(pairs, found)),
                    "different_pairs": sum(not p["same"] for p in pairs), "extra": sum(f and not p["same"] for p, f in zip(pairs, found))}
        if show and who == "atoll":
            for p, f in zip(pairs, found):
                if f != p["same"]:
                    print("MISSED " if p["same"] else "EXTRA  ", alike(p["a"], p["b"]), p["a"], "|", p["b"])
    return out


SIMPLE = re.compile(r"(?i)\b(?:decided|let'?s go with|we(?:'| wi)ll (?:use|go)|final|agreed|confirmed)\b")


def chats(split: str, show=False, helper=None) -> dict:
    """A decision counts as found when a proposal quotes the sentence that settled it."""
    from atoll import clerk
    data, out = rows(DATA / split / "chats.jsonl"), {}

    def simple(text):
        return [line for line in text.splitlines() if SIMPLE.search(line)]

    def helped(text):
        from atoll import models
        more = []
        for x in clerk.doubtful(text)[:20]:
            said = models.settles(helper, text[max(0, x.start - 600):x.start], x.quote, text[x.start + len(x.quote):][:300], 60)
            if said and said[1] and said[2] >= models.SURE:
                more.append(x.quote)
        return [f.quote for f in clerk.find(text)] + more

    def both(text):
        sure = [f.quote for f in clerk.find(text)]
        return sure + [f.quote for f in clerk.maybe(text, 0, sure)]

    ways = [("with_model", helped)] if helper else [("atoll", lambda t: [f.quote for f in clerk.find(t)]), ("with_maybe", both), ("baseline", simple)]
    for who, work in ways:
        found = proposals = right = 0
        for chat in data:
            quotes = work(chat["text"])
            assert all(q in chat["text"] for q in quotes), "a quote is not in its source"
            want = [d["evidence"] for d in chat["decisions"]]
            hits = {q for q in quotes if any(q in w or w in q for w in want)}
            got = [w for w in want if any(q in w or w in q for q in quotes)]
            found, proposals, right = found + len(got), proposals + len(quotes), right + len(hits)
            if show and who not in ("baseline", "atoll"):
                for w in want:
                    if w not in got:
                        print("MISSED ", chat["id"], w)
                for q in quotes:
                    if q not in hits:
                        print("EXTRA  ", chat["id"], q)
        out[who] = {"decisions": sum(len(c["decisions"]) for c in data), "found": found, "proposals": proposals,
                    "not_a_decision": proposals - right}
    return out


def new_engine():
    from atoll import db
    return db.connect(f"sqlite:///{(ROOT / '.cache' / 'try' / ('q' + secrets.token_hex(4) + '.db')).as_posix()}")


def laya():
    """The real Laya, with the Python in ATOLL_LAYA_PYTHON."""
    from atoll.models import Laya, Models
    helper = Models([lambda: Laya(os.environ["ATOLL_LAYA_PYTHON"])], 60)
    if not helper.ask({"text": "ok"}, {"d": {"type": "choice", "instructions": "Pick a", "criteria": {"a": "a", "b": "b"}}}, 300):
        raise SystemExit("Laya did not start, so nothing was measured with it.")
    return helper


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    helper = laya() if "--laya" in sys.argv else None
    for split in ("dev", "spent_3"):  # spent_3 was unseen until its first measurement
        print("==", split)
        print(json.dumps(questions(new_engine(), split, True, helper)))
        print(json.dumps(chats(split, True, helper)))
        if not helper:
            print(json.dumps(subjects(split, True)))
    if helper:
        helper.close()
