"""The governor: who is asking, what they may see, limits and the stop button.

visible_cards() is the one rule for who may see a card. Every query that returns a card uses it.
"""

import hashlib
import threading
from collections import deque
from dataclasses import dataclass

from sqlalchemy import Connection, Select, and_, or_, select

from . import db


class Refused(Exception):
    """A plain refusal that a person or an AI can read."""

    def __init__(self, status: int, code: str, message: str, card: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.card = status, code, message, card


def missing() -> Refused:
    """The same words for "does not exist" and "you may not see it"."""
    return Refused(404, "missing", "There is nothing here with that ID, or you may not see it.")


@dataclass(frozen=True)
class Viewer:
    team_id: str
    person_id: str
    agent_id: str | None = None  # set when an AI is asking. It sees what its person sees
    session: str | None = None  # the hash of the sign-in a person is using

    @property
    def actor(self) -> tuple[str, str]:
        return ("agent", self.agent_id) if self.agent_id else ("person", self.person_id)


def still_allowed(c: Connection, viewer: Viewer) -> bool:
    """Asked again inside each change, in case access ended while the request was on its way."""
    p, a, s = db.person.c, db.agent.c, db.session.c
    if not c.scalar(select(p.id).where(p.id == viewer.person_id, p.left_at.is_(None))):
        return False
    if viewer.agent_id and not c.scalar(select(a.id).where(a.id == viewer.agent_id, a.stopped_at.is_(None))):
        return False
    return not viewer.session or bool(c.scalar(select(s.person_id).where(s.token_hash == viewer.session)))


def digest(secret: str) -> str:
    """For long random keys only. PINs need the slow hash in keys.py."""
    return hashlib.sha256(secret.encode()).hexdigest()


def visible_cards(viewer: Viewer):
    c = db.card.c
    return and_(c.team_id == viewer.team_id, or_(c.shared_at.is_not(None), c.owner_id == viewer.person_id))


def visible_events(viewer: Viewer):
    e = db.event.c
    return and_(e.team_id == viewer.team_id, or_(e.only_for.is_(None), e.only_for == viewer.person_id))


def cards(viewer: Viewer, *where) -> Select:
    return select(db.card).where(visible_cards(viewer), *where)


def _first(c: Connection, query: Select, item_id: str):
    # Postgres cannot even look for text with a null character in it.
    return None if "\0" in item_id else c.execute(query).first()


def find_card(c: Connection, viewer: Viewer, card_id: str):
    row = _first(c, cards(viewer, db.card.c.id == card_id), card_id)
    if row is None:
        raise missing()
    return row


def person_in(c: Connection, viewer: Viewer, person_id: str):
    p = db.person.c
    row = _first(c, select(db.person).where(p.id == person_id, p.team_id == viewer.team_id), person_id)
    if row is None:
        raise missing()
    return row


def agent_in(c: Connection, viewer: Viewer, agent_id: str):
    a = db.agent.c
    row = _first(c, select(db.agent).where(a.id == agent_id, a.team_id == viewer.team_id), agent_id)
    if row is None:
        raise missing()
    return row


def owns_team(c: Connection, viewer: Viewer) -> bool:
    return c.scalar(select(db.team.c.owner_id).where(db.team.c.id == viewer.team_id)) == viewer.person_id


def session(c: Connection, token: str | None, now: int):
    """The signed-in person's session, or None."""
    if not token:
        return None
    s, p, t = db.session.c, db.person.c, db.team.c
    return c.execute(
        select(db.session, p.name, p.pin_hash, t.demo_until, t.events).join(db.person, p.id == s.person_id).join(db.team, t.id == s.team_id)
        .where(s.token_hash == digest(token), s.expires_at > now, p.left_at.is_(None), or_(t.demo_until.is_(None), t.demo_until > now))).first()


def agent(c: Connection, key: str | None, now: int):
    """The AI with this key, or None. A stopped AI, one whose person left, and one of a demo copy that ended, is None."""
    if not key:
        return None
    a, p, t = db.agent.c, db.person.c, db.team.c
    return c.execute(
        select(db.agent, t.demo_until, t.events).join(db.person, p.id == a.owner_id).join(db.team, t.id == a.team_id)
        .where(a.key_hash == digest(key), a.stopped_at.is_(None), p.left_at.is_(None), or_(t.demo_until.is_(None), t.demo_until > now))).first()


class Limits:
    """At most `most` calls a minute for each AI. Kept in memory: one server process runs Atoll."""

    def __init__(self, clock, most: int = 120):
        self._clock, self._most, self._lock = clock, most, threading.Lock()
        self._calls: dict[str, deque[int]] = {}

    def use(self, agent_id: str) -> None:
        now = self._clock()
        with self._lock:
            calls = self._calls.setdefault(agent_id, deque())
            while calls and calls[0] <= now - 60_000:
                calls.popleft()
            if len(calls) >= self._most:
                raise Refused(429, "too_many", f"That is more than {self._most} calls in a minute. "
                                               "Wait a minute, then try again.")
            calls.append(now)
