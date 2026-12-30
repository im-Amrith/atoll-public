"""Subjects that a person joined, and pairs that Atoll suggests. Reading only: record.py writes.

A join belongs to two cards. It works for a person only while they can see both of them. So a private card's subject
is joined for its owner alone until that card is shared, and nobody else can learn that it exists.
"""

from sqlalchemy import Connection, select

from . import access, db
from .access import Viewer
from .matcher import SUGGEST, alike, ideas

ANYONE = object()  # every join of the team, for finding what might matter. Never show what comes from it
MOST_SUBJECTS = 400


class Joined:
    def __init__(self, c: Connection, team_id: str):
        m, k = db.subject_match.c, db.card.c
        rows = c.execute(select(db.subject_match).where(m.team_id == team_id, m.undone_at.is_(None))).all()
        ids = {i for r in rows for i in (r.card_a, r.card_b)}
        ends = {}
        some = list(ids)
        for i in range(0, len(some), 500):
            for r in c.execute(select(k.id, k.subject_key, k.owner_id, k.shared_at, k.status).where(k.id.in_(some[i:i + 500]))):
                if r.status != "deleted":
                    ends[r.id] = r
        self.rows = [(r, ends[r.card_a], ends[r.card_b]) for r in rows if r.card_a in ends and r.card_b in ends]
        self._groups: dict = {}

    @staticmethod
    def _sees(who, *cards) -> bool:
        """who: a person's ID, None for what the whole team can see, or ANYONE."""
        return who is ANYONE or all(x.shared_at is not None or x.owner_id == who for x in cards)

    def group(self, who, key: str) -> frozenset[str]:
        """Every subject key that is the same as this one, for this person."""
        if who not in self._groups:
            near: dict[str, set[str]] = {}
            for row, a, b in self.rows:
                if row.same and self._sees(who, a, b):
                    near.setdefault(a.subject_key, set()).add(b.subject_key)
                    near.setdefault(b.subject_key, set()).add(a.subject_key)
            groups: dict[str, frozenset[str]] = {}
            for start in near:
                if start not in groups:
                    found, todo = {start}, [start]
                    while todo:
                        for other in near[todo.pop()] - found:
                            found.add(other)
                            todo.append(other)
                    groups.update(dict.fromkeys(found, frozenset(found)))
            self._groups[who] = groups
        return self._groups[who].get(key, frozenset((key,)))

    def answered(self, who, a: str, b: str) -> bool:
        """Did a person say already whether these two subjects are the same?"""
        if b in self.group(who, a):
            return True
        x, y = self.group(who, a), self.group(who, b)
        return any(not row.same and self._sees(who, p, q) and
                   (p.subject_key in x and q.subject_key in y or p.subject_key in y and q.subject_key in x)
                   for row, p, q in self.rows)


def _end(row, names) -> dict:
    return {"id": row.id, "subject": row.subject, "value": row.value, "owner": names[row.owner_id],
            "shared": row.shared_at is not None, "in_force": row.in_force, "status": row.status}


def suggested(c: Connection, viewer: Viewer, most: int = 5) -> list[dict]:
    """Pairs of cards that look alike, best first. Only cards that this person can see."""
    from .record import LIVE
    k = db.card.c
    rows = c.execute(access.cards(viewer, k.status.in_(LIVE), k.type != "task")
                     .order_by(k.in_force.desc(), k.changed_at.desc()).limit(2000)).all()
    first = {}
    for r in rows:
        if r.subject_key not in first and len(first) < MOST_SUBJECTS:
            first[r.subject_key] = r
    by_idea: dict[str, list[str]] = {}
    for key, r in first.items():
        for word in ideas(r.subject):
            by_idea.setdefault(word, []).append(key)
            if len(word) > 4:
                by_idea.setdefault(word[:4], []).append(key)
    joined, tried, found = Joined(c, viewer.team_id), set(), []
    for keys in by_idea.values():
        if len(keys) > 60:
            continue  # a word that is in everything says nothing
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                pair = (a, b) if a < b else (b, a)
                if a == b or pair in tried:
                    continue
                tried.add(pair)
                score = alike(first[a].subject, first[b].subject)
                if score >= SUGGEST and not joined.answered(viewer.person_id, a, b):
                    found.append((score, pair))
    found.sort(key=lambda x: (-x[0], x[1]))
    names = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all())
    return [{"a": _end(first[a], names), "b": _end(first[b], names)} for _, (a, b) in found[:most]]


def made(c: Connection, viewer: Viewer) -> list[dict]:
    """What people joined or kept apart, as far as this person can see both cards."""
    joined = Joined(c, viewer.team_id)
    seen = [(row, a, b) for row, a, b in joined.rows if joined._sees(viewer.person_id, a, b)]
    ids = {i for _, a, b in seen for i in (a.id, b.id)}
    cards = {r.id: r for r in c.execute(access.cards(viewer, db.card.c.id.in_(ids)))} if ids else {}
    names = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all())
    return [{"id": row.id, "same": row.same, "by": names[row.person_id], "at": max(row.at, a.shared_at or 0, b.shared_at or 0),  # never earlier than both could be seen
            
             "only_you": a.shared_at is None or b.shared_at is None,
             "a": _end(cards[a.id], names), "b": _end(cards[b.id], names)}
            for row, a, b in sorted(seen, key=lambda x: -max(x[0].at, x[1].shared_at or 0, x[2].shared_at or 0))]
