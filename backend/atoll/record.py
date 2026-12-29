"""The team record. This is the only file that writes cards, links, work items and events."""

import hashlib
import json
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, func, insert, select, update

from . import access, db
from .access import Refused, Viewer
from .live import Live
from .redact import redact
from .subjects import subject_key, value_key

TYPES = ("decision", "fact", "task", "question", "limit")
LIVE = ("proposed", "agreed", "disputed")
LIMITS = {"subject": 80, "value": 120, "text": 500, "reason": 500, "proof": 300, "source": 500, "name": 60}
TASK_LIMIT = 200
RAW_LIMIT = 5000
MINUTE = 60_000


def new_id() -> str:
    return secrets.token_hex(8)


class Store:
    """Everything one running server shares: the database, the clock, limits and open pages."""

    def __init__(self, engine: Engine, secret: str, clock: Callable[[], int] | None = None):
        self.engine, self.secret = engine, secret.encode()
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        self.live, self.limits = Live(), access.Limits(self.clock)


# Text

def tidy(name: str, text: str | None, limit: int | None = None) -> str:
    """Removes secrets, then checks the length. Always in this order."""
    text = (text or "").replace("\x00", "").strip()
    limit = limit or LIMITS[name]
    if len(text) <= RAW_LIMIT:
        text = redact(text)
    if len(text) > limit:
        raise Refused(422, "too_long", f"The {name} is too long. Keep it to {limit} characters.")
    return text


def tidy_task(text: str) -> str:
    text = " ".join(redact(text.replace("\x00", "")[:RAW_LIMIT]).split())
    return text if len(text) <= TASK_LIMIT else text[:TASK_LIMIT - 1].rstrip() + "…"


# The event chain

def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _card_hash(card) -> str:
    return _digest(card.salt, card.id, card.owner_id, card.type, card.subject, card.value, card.text, card.reason,
                   card.proof, card.source, card.status, card.in_force, card.agreed_by, card.shared_at)


def _work_hash(work) -> str:
    return _digest(work.salt, work.id, work.agent_id, work.text, work.state)


CHAINED = ("team_id", "seq", "id", "kind", "actor_kind", "actor_id", "card_id", "other_id", "work_id", "person_id",
           "agent_id", "detail", "only_for", "at", "item_hash", "prev_hash")


def _event_hash(row: dict) -> str:
    return _digest(*(row[name] for name in CHAINED))


class Change:
    """One change to one team. Adds its events to the chain, and remembers who may hear of it."""

    def __init__(self, c: Connection, team, now: int):
        self.c, self.team, self.now = c, team, now
        self.count, self.last_hash = team.events, team.last_hash or ""
        self.audience: set[str | None] = set()

    def event(self, kind: str, actor: tuple[str, str], only_for: str | None = None, **about) -> None:
        item_hash = None
        if kind != "card_deleted" and about.get("card_id"):
            item_hash = _card_hash(self.c.execute(select(db.card).where(db.card.c.id == about["card_id"])).one())
        elif about.get("work_id"):
            item_hash = _work_hash(self.c.execute(select(db.work).where(db.work.c.id == about["work_id"])).one())
        self.count += 1
        row = dict.fromkeys(CHAINED) | about | {
            "team_id": self.team.id, "seq": self.count, "id": new_id(), "kind": kind, "actor_kind": actor[0],
            "actor_id": actor[1], "only_for": only_for, "at": self.now, "item_hash": item_hash,
            "prev_hash": self.last_hash}
        self.last_hash = row["hash"] = _event_hash(row)
        self.c.execute(insert(db.event).values(row))
        self.audience.add(only_for)

    def card(self, card_id: str, **values) -> None:
        self.c.execute(update(db.card).where(db.card.c.id == card_id).values(
            version=new_id(), changed_at=self.now, **values))


@contextmanager
def change(store: Store, team_id: str) -> Iterator[Change]:
    """One writer at a time for each team. People hear of it only after it is saved."""
    with db.writing(store.engine) as c:
        team = c.execute(select(db.team).where(db.team.c.id == team_id).with_for_update()).first()
        if team is None:
            raise access.missing()
        w = Change(c, team, store.clock())
        yield w
        if w.count != team.events:
            c.execute(update(db.team).where(db.team.c.id == team_id).values(events=w.count, last_hash=w.last_hash))
    if w.audience:
        store.live.tell(team_id, w.audience)


def intact(store: Store, team_id: str) -> bool:
    """Checks every event, and that each card still says what its last event recorded."""
    with store.engine.connect() as c:
        team = c.execute(select(db.team).where(db.team.c.id == team_id)).one()
        # Up to the count we just read, so an event added meanwhile does not look like damage.
        rows = c.execute(select(db.event).where(db.event.c.team_id == team_id, db.event.c.seq <= team.events)
                         .order_by(db.event.c.seq)).mappings()
        before, count, items = "", 0, {}
        for row in rows:
            count += 1
            if row["seq"] != count or row["prev_hash"] != before or _event_hash(row) != row["hash"]:
                return False
            before = row["hash"]
            if row["card_id"]:
                items[row["card_id"]] = (row["seq"], row["item_hash"])
            elif row["work_id"]:
                items[row["work_id"]] = (row["seq"], row["item_hash"])
        if count != team.events or before != (team.last_hash or ""):
            return False
        now = c.scalar(select(db.team.c.events).where(db.team.c.id == team_id))
        for table, hashed in ((db.card, _card_hash), (db.work, _work_hash)):
            for row in c.execute(select(table).where(table.c.team_id == team_id)):
                expected = items.pop(row.id, (0, "never recorded"))[1]
                actual = None if table is db.card and row.status == "deleted" else hashed(row)
                if actual != expected and now == team.events:
                    return False
    return not items or now != team.events


# A repeated request must not act twice

def _repeated(w: Change, actor_id: str, key: str, action: str) -> str | None:
    """The result of an earlier request with this key. None the first time."""
    k = db.request_key.c
    row = w.c.execute(select(db.request_key).where(k.actor_id == actor_id, k.key == key)).first()
    if row is None:
        return None
    if row.action != action:
        raise Refused(409, "key_reused", "This request key was already used for something else. Try again.")
    return row.result_id


def once(w: Change, actor_id: str, key: str, action: str, result_id: str) -> None:
    """Saves the key in the same transaction as the change. For things that cannot be shown twice."""
    if _repeated(w, actor_id, key, action):
        raise Refused(409, "already_done", "This was already done. Its key was shown once and cannot be shown again. "
                                           "Reload the page and make a new one if you need it.")
    _remember(w, actor_id, key, action, result_id)


def _remember(w: Change, actor_id: str, key: str, action: str, result_id: str) -> None:
    w.c.execute(insert(db.request_key).values(team_id=w.team.id, actor_id=actor_id, key=key, action=action,
                                              result_id=result_id, at=w.now))


# Reading cards

def _clashing(a, b) -> bool:
    return a.id != b.id and a.subject_key == b.subject_key and a.value_key != b.value_key


def _can_clash():
    c = db.card.c
    return (c.status.in_(LIVE), c.value_key != "", c.type.in_(("decision", "fact", "limit")))


def _in_chunks(c: Connection, query: Callable, ids) -> list:
    ids, rows = list(ids), []
    for i in range(0, len(ids), 500):
        rows += c.execute(query(ids[i:i + 500])).all()
    return rows


def show(c: Connection, viewer: Viewer, rows) -> list[dict]:
    """Cards as this viewer may see them. Links and clashes appear only when both ends are visible."""
    if not rows:
        return []
    ids = {r.id for r in rows}
    names = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all())
    gone = set(c.scalars(select(db.person.c.id).where(db.person.c.team_id == viewer.team_id,
                                                      db.person.c.left_at.is_not(None))))
    agents = dict(c.execute(select(db.agent.c.id, db.agent.c.name).where(db.agent.c.team_id == viewer.team_id)).all())
    leader = c.scalar(select(db.team.c.owner_id).where(db.team.c.id == viewer.team_id))

    near: dict[str, list] = {}
    for r in _in_chunks(c, lambda some: access.cards(viewer, db.card.c.subject_key.in_(some), *_can_clash()),
                        {r.subject_key for r in rows if r.subject_key}):
        near.setdefault(r.subject_key, []).append(r)

    l = db.link.c
    links = {x.id: x for x in
             _in_chunks(c, lambda some: select(db.link).where(l.team_id == viewer.team_id, l.from_kind == "card",
                                                              l.from_id.in_(some)), ids)
             + _in_chunks(c, lambda some: select(db.link).where(l.team_id == viewer.team_id, l.from_kind == "card",
                                                                l.to_card.in_(some)), ids)}.values()
    ends = {r.id: r for r in _in_chunks(c, lambda some: access.cards(viewer, db.card.c.id.in_(some)),
                                        {i for x in links for i in (x.from_id, x.to_card)})}
    pairs = [(ends[x.from_id], ends[x.to_card], x.kind) for x in links if x.from_id in ends and x.to_card in ends]
    out_links: dict[str, list] = {}
    in_links: dict[str, list] = {}
    for a, b, kind in pairs:
        out_links.setdefault(a.id, []).append((b, kind))
        in_links.setdefault(b.id, []).append((a, kind))

    objections: dict[str, list] = {}
    for o in _in_chunks(c, lambda some: select(db.objection).where(
            db.objection.c.card_id.in_(some), db.objection.c.settled_at.is_(None)).order_by(db.objection.c.created_at), ids):
        objections.setdefault(o.card_id, []).append({"by": names[o.person_id], "reason": o.reason, "at": o.created_at})

    def brief(r) -> dict:
        return {"id": r.id, "version": r.version, "type": r.type, "subject": r.subject, "value": r.value,
                "text": r.text, "proof": r.proof, "owner": names[r.owner_id], "status": r.status,
                "in_force": r.in_force, "shared": r.shared_at is not None}

    shown = []
    for r in rows:
        mine = r.owner_id == viewer.person_id
        targets = [b for b, kind in out_links.get(r.id, []) if kind == "replaces"]
        sources = [a for a, kind in in_links.get(r.id, []) if kind == "replaces"]
        replaced = {x.id for x in targets + sources}
        others = near.get(r.subject_key, [])
        may_clash = r.status in LIVE and r.value_key and r.type in ("decision", "fact", "limit")
        would = {}
        if r.type == "decision" and r.status in LIVE and not r.in_force:
            would = {x.id: x for x in others + targets if x.in_force and x.id != r.id}
        settler = leader if r.owner_id in gone else r.owner_id
        shown.append(brief(r) | {
            "subject_key": r.subject_key, "reason": r.reason, "source": r.source, "mine": mine,
            "agent": agents.get(r.agent_id), "agreed_by": names.get(r.agreed_by), "agreed_at": r.agreed_at,
            # Others see only when it was shared. Its owner also sees when it was made.
            "created_at": r.created_at if mine else None, "shared_at": r.shared_at,
            "can_settle": settler == viewer.person_id, "settler": names[settler],
            "objections": objections.get(r.id, []),
            "clashes": [{"other": brief(x)} for x in others if x.id not in replaced and _clashing(r, x)]
            if may_clash else [],
            "would_replace": [brief(x) for x in would.values()],
            "relies_on": [brief(b) for b, kind in out_links.get(r.id, []) if kind == "relies_on"],
            "relied_on_by": [brief(a) for a, kind in in_links.get(r.id, []) if kind == "relies_on"]})
    return shown


def show_one(c: Connection, viewer: Viewer, card_id: str) -> dict:
    return show(c, viewer, [access.find_card(c, viewer, card_id)])[0]


# Writing cards

def _about(row) -> str | None:
    """A change to a private card is an event only its owner can see."""
    return None if row.shared_at else row.owner_id


def _announce_clashes(w: Change, viewer: Viewer, row) -> None:
    """One event for each clash, visible to exactly the people who can see both cards."""
    if row.status not in LIVE or not row.value_key or row.type not in ("decision", "fact", "limit"):
        return
    l = db.link.c
    replaced = set(w.c.scalars(select(l.to_card).where(l.from_id == row.id, l.kind == "replaces"))) | \
        set(w.c.scalars(select(l.from_id).where(l.to_card == row.id, l.kind == "replaces")))
    same = w.c.execute(select(db.card).where(db.card.c.team_id == w.team.id,
                                             db.card.c.subject_key == row.subject_key, *_can_clash())).all()
    for other in same:
        if other.id in replaced or not _clashing(row, other):
            continue
        if row.shared_at and other.shared_at:
            only_for = None
        elif row.shared_at or other.shared_at:
            only_for = other.owner_id if row.shared_at else row.owner_id
        elif row.owner_id == other.owner_id:
            only_for = row.owner_id
        else:
            continue  # two people's private cards: tell nobody
        w.event("clash", viewer.actor, only_for, card_id=row.id, other_id=other.id)


def _link(w: Change, from_kind: str, from_id: str, to_card: str, kind: str) -> None:
    w.c.execute(insert(db.link).values(team_id=w.team.id, id=new_id(), from_kind=from_kind, from_id=from_id,
                                       to_card=to_card, kind=kind, confirmed=True))


def _fields(given: dict) -> dict:
    """Cleaned text for a card. Only the fields that were given."""
    out = {name: tidy(name, given[name]) for name in ("subject", "value", "text", "reason", "proof", "source")
           if name in given}
    for name in ("subject", "text"):
        if name in out and not out[name]:
            raise Refused(422, "empty", f"The {name} is empty. Write a few words.")
    if out.get("source") and not out["source"].startswith(("https://", "http://")):
        raise Refused(422, "bad_source", "The source must be a web address that starts with https://")
    if "subject" in out:
        out["subject_key"] = subject_key(out["subject"])
    if "value" in out:
        out["value_key"] = value_key(out["value"])
    return out


def _same_card(w: Change, viewer: Viewer, type_: str, fields: dict):
    """A live card that already says this, among the cards this viewer can see."""
    c = db.card.c
    rows = w.c.execute(access.cards(viewer, c.type == type_, c.subject_key == fields["subject_key"],
                                    c.value_key == fields["value_key"], c.status.in_(LIVE))
                       .order_by(c.in_force.desc(), c.shared_at.is_(None), c.created_at)).all()
    return next((r for r in rows if r.value_key or r.text == fields["text"]), None)


def add_card(store: Store, viewer: Viewer, given: dict, shared: bool, key: str | None = None,
             reuse: bool = False) -> tuple[dict, bool]:
    """Adds a card. Returns it, and whether it is new. With reuse, a repeat returns the card that exists."""
    if given["type"] not in TYPES:
        raise Refused(422, "bad_type", "The type must be one of: " + ", ".join(TYPES) + ".")
    fields = {"value": "", "reason": "", "proof": "", "source": "", "value_key": ""} | \
        _fields({k: v for k, v in given.items() if k in LIMITS and v is not None})
    relies_on = list(dict.fromkeys(given.get("relies_on") or []))[:50]
    replaces = given.get("replaces") or None
    with change(store, viewer.team_id) as w:
        actor_kind, actor_id = viewer.actor
        if key and (done := _repeated(w, actor_id, key, "add_card")):
            return show_one(w.c, viewer, done), False
        for target in relies_on + ([replaces] if replaces else []):
            access.find_card(w.c, viewer, target)
        found = _same_card(w, viewer, given["type"], fields) if reuse else None
        card_id = found.id if found else new_id()
        if key:
            _remember(w, actor_id, key, "add_card", card_id)
        if found:
            return show_one(w.c, viewer, card_id), False
        w.c.execute(insert(db.card).values(
            team_id=w.team.id, id=card_id, owner_id=viewer.person_id, agent_id=viewer.agent_id, type=given["type"],
            salt=secrets.token_hex(16), version=new_id(), status="proposed", in_force=False, created_at=w.now,
            changed_at=w.now, shared_at=w.now if shared else None, **fields))
        for target in relies_on:
            _link(w, "card", card_id, target, "relies_on")
        if replaces:
            _link(w, "card", card_id, replaces, "replaces")
        row = access.find_card(w.c, viewer, card_id)
        w.event("card_shared" if shared else "card_added", viewer.actor, _about(row), card_id=card_id)
        _announce_clashes(w, viewer, row)
        return show_one(w.c, viewer, card_id), True


@contextmanager
def _acting(store: Store, viewer: Viewer, action: str, card_id: str, version: str, key: str):
    """The steps every action on a card shares. Yields (change, card), or (change, None) for a repeat."""
    assert viewer.agent_id is None, "only a person can act on a card"
    with change(store, viewer.team_id) as w:
        row = access.find_card(w.c, viewer, card_id)  # first, so nothing below can hint at a hidden card
        if _repeated(w, viewer.person_id, key, f"{action} {card_id}"):
            yield w, None
            return
        if row.version != version:
            raise Refused(409, "changed", "This card changed after you opened it. Here is what it says now. "
                                          "Read it, then decide again.", show_one(w.c, viewer, card_id))
        if row.status == "deleted":
            raise Refused(409, "deleted", "This card was deleted.")
        _remember(w, viewer.person_id, key, f"{action} {card_id}", card_id)
        yield w, row


def _may_settle(w: Change, viewer: Viewer, row) -> bool:
    left = w.c.scalar(select(db.person.c.left_at).where(db.person.c.id == row.owner_id))
    return viewer.person_id == (w.team.owner_id if left else row.owner_id)


def _need_settler(w: Change, viewer: Viewer, row) -> None:
    if not _may_settle(w, viewer, row):
        raise Refused(403, "not_yours", f"Someone objected to “{row.subject}”. Only the person who owns that decision "
                                        "can settle it, or the team owner if that person has left.")


def _close_objections(w: Change, card_id: str) -> None:
    o = db.objection.c
    w.c.execute(update(db.objection).where(o.card_id == card_id, o.settled_at.is_(None)).values(settled_at=w.now))


def share(store, viewer, card_id, version, key) -> dict:
    with _acting(store, viewer, "share", card_id, version, key) as (w, row):
        if row:
            if row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only the owner of this card can share it.")
            if row.shared_at:
                raise Refused(409, "already_shared", "This card is already shared.")
            w.card(card_id, shared_at=w.now)
            row = access.find_card(w.c, viewer, card_id)
            w.event("card_shared", viewer.actor, card_id=card_id)
            _announce_clashes(w, viewer, row)
        return show_one(w.c, viewer, card_id)


def edit(store, viewer, card_id, version, key, given: dict) -> dict:
    fields = _fields(given)
    with _acting(store, viewer, "edit", card_id, version, key) as (w, row):
        if row:
            if row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only the owner of this card can edit it.")
            if row.agreed_at:
                raise Refused(409, "agreed_text", "The team agreed this text, so it cannot be edited. "
                                                  "Write a new card that replaces it.")
            if row.status != "proposed":
                raise Refused(409, "closed", "This card can no longer be edited. Write a new one.")
            w.card(card_id, **fields)
            new = access.find_card(w.c, viewer, card_id)
            w.event("card_edited", viewer.actor, _about(new), card_id=card_id)
            if (new.subject_key, new.value_key) != (row.subject_key, row.value_key):
                _announce_clashes(w, viewer, new)
        return show_one(w.c, viewer, card_id)


def agree(store, viewer, card_id, version, key, replacing: list[dict]) -> dict:
    with _acting(store, viewer, "agree", card_id, version, key) as (w, row):
        if row:
            if not row.shared_at:
                raise Refused(409, "not_shared", "This card is private. Share it first, then the team can agree it.")
            if row.type != "decision":
                raise Refused(409, "not_a_decision", "Only a decision can be agreed.")
            if row.status == "disputed":
                raise Refused(409, "disputed", "Someone objected to this. Its owner must settle that first.")
            if row.status != "proposed":
                raise Refused(409, "closed", f"This decision is already {row.status}.")
            now = show_one(w.c, viewer, card_id)
            # The person must have seen exactly what this puts out of force.
            if {(x["id"], x["version"]) for x in replacing} != {(x["id"], x["version"]) for x in now["would_replace"]}:
                raise Refused(409, "changed", "What this decision would replace changed after you opened it. "
                                              "Here is how it stands now. Read it, then decide again.", now)
            old = [access.find_card(w.c, viewer, x["id"]) for x in now["would_replace"]]
            for before in old:
                if before.status == "disputed":
                    _need_settler(w, viewer, before)
            w.card(card_id, status="agreed", in_force=True, agreed_by=viewer.person_id, agreed_at=w.now)
            w.event("card_agreed", viewer.actor, card_id=card_id)
            for before in old:
                w.card(before.id, status="replaced", in_force=False)
                _close_objections(w, before.id)
                l = db.link.c
                if not w.c.scalar(select(l.id).where(l.from_id == card_id, l.to_card == before.id, l.kind == "replaces")):
                    _link(w, "card", card_id, before.id, "replaces")
                w.event("card_replaced", viewer.actor, card_id=before.id, other_id=card_id)
        return show_one(w.c, viewer, card_id)


def object_to(store, viewer, card_id, version, key, reason: str) -> dict:
    reason = tidy("reason", reason, 300)
    if not reason:
        raise Refused(422, "empty", "Say why you object, in a few words.")
    with _acting(store, viewer, "object", card_id, version, key) as (w, row):
        if row:
            if not row.shared_at:
                raise Refused(409, "not_shared", "This card is private, so only you can see it. Edit it instead.")
            if row.type != "decision" or row.status not in LIVE:
                raise Refused(409, "closed", "Only a proposed or agreed decision can be objected to.")
            w.c.execute(insert(db.objection).values(team_id=w.team.id, id=new_id(), card_id=card_id, reason=reason,
                                                    person_id=viewer.person_id, created_at=w.now))
            w.card(card_id, status="disputed")
            w.event("card_objected", viewer.actor, card_id=card_id)
        return show_one(w.c, viewer, card_id)


def settle(store, viewer, card_id, version, key, keep: bool) -> dict:
    with _acting(store, viewer, "settle", card_id, version, key) as (w, row):
        if row:
            if row.status != "disputed":
                raise Refused(409, "closed", "There is no open objection to settle.")
            _need_settler(w, viewer, row)
            _close_objections(w, card_id)
            if keep:
                w.card(card_id, status="agreed" if row.in_force else "proposed")
                w.event("card_kept", viewer.actor, card_id=card_id)
            else:
                w.card(card_id, status="dropped", in_force=False)
                w.event("card_dropped", viewer.actor, card_id=card_id)
        return show_one(w.c, viewer, card_id)


def drop(store, viewer, card_id, version, key) -> dict:
    with _acting(store, viewer, "drop", card_id, version, key) as (w, row):
        if row:
            if row.status not in LIVE:
                raise Refused(409, "closed", f"This card is already {row.status}.")
            if row.status == "disputed":
                _need_settler(w, viewer, row)
            elif not row.in_force and row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only its owner can drop a proposal. You can object to it instead.")
            _close_objections(w, card_id)
            w.card(card_id, status="dropped", in_force=False)
            w.event("card_dropped", viewer.actor, _about(row), card_id=card_id)
        return show_one(w.c, viewer, card_id)


def delete(store, viewer, card_id, version, key) -> dict:
    with _acting(store, viewer, "delete", card_id, version, key) as (w, row):
        if row:
            if row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only the owner of this card can delete it.")
            if row.in_force:
                raise Refused(409, "in_force", "The team agreed this decision. Drop it first, then delete it.")
            blank = dict.fromkeys(("subject", "subject_key", "value", "value_key", "text", "reason", "proof",
                                   "source", "salt"), "")
            w.card(card_id, status="deleted", **blank)
            w.c.execute(update(db.objection).where(db.objection.c.card_id == card_id)
                        .values(reason="", settled_at=func.coalesce(db.objection.c.settled_at, w.now)))
            w.event("card_deleted", viewer.actor, _about(row), card_id=card_id)
        return show_one(w.c, viewer, card_id)


# What an AI reports

ACTIVITIES = {"SessionStart": "started", "UserPromptSubmit": "working", "PostToolUse": "using_tool",
              "Stop": "waiting", "SessionEnd": "ended"}


def connected(store: Store, agent) -> None:
    """The first use of a key, by any route. Tools without hooks show as connected too."""
    if agent.connected_at is None:
        with change(store, agent.team_id) as w:
            a = db.agent.c
            first = w.c.execute(update(db.agent).where(a.id == agent.id, a.connected_at.is_(None))
                                .values(connected_at=w.now)).rowcount
            if first:
                w.event("agent_connected", ("agent", agent.id), agent_id=agent.id)


def _last_activity(c: Connection, agent):
    e = db.event.c
    return c.execute(select(e.detail, e.at).where(e.team_id == agent.team_id, e.actor_id == agent.id,
                                                  e.kind == "activity").order_by(e.seq.desc()).limit(1)).first()


def activity(store: Store, agent, kind: str) -> None:
    """Records the kind of activity only. The same kind again within a minute adds nothing."""
    def repeats(c) -> bool:
        last = _last_activity(c, agent)
        return bool(last and last.detail == kind and store.clock() - last.at < MINUTE)

    with store.engine.connect() as c:
        if repeats(c):
            return
    with change(store, agent.team_id) as w:
        if not repeats(w.c):
            w.event("activity", ("agent", agent.id), agent_id=agent.id, detail=kind)


def set_task(store: Store, viewer: Viewer, task: str, state: str, relies_on: list[str] | None) -> dict:
    if state not in ("working", "blocked", "done"):
        raise Refused(422, "bad_state", "The state must be working, blocked or done.")
    text = tidy_task(task)
    if not text:
        raise Refused(422, "empty", "Say what you are working on in a few words.")
    with change(store, viewer.team_id) as w:
        targets = list(dict.fromkeys(relies_on or []))[:50]
        for target in targets:
            access.find_card(w.c, viewer, target)
        k = db.work.c
        now = w.c.execute(select(db.work).where(k.agent_id == viewer.agent_id)
                          .order_by(k.changed_at.desc(), k.created_at.desc()).limit(1)).first()
        changed = True
        if now and now.text == text:
            work_id = now.id
            changed = now.state != state
            w.c.execute(update(db.work).where(k.id == work_id).values(state=state, changed_at=w.now))
        else:
            work_id = new_id()
            w.c.execute(insert(db.work).values(team_id=w.team.id, id=work_id, agent_id=viewer.agent_id, text=text,
                                               salt=secrets.token_hex(16), state=state, created_at=w.now,
                                               changed_at=w.now))
        l = db.link.c
        have = set(w.c.scalars(select(l.to_card).where(l.from_id == work_id)))
        for target in targets:
            if target not in have:
                _link(w, "work", work_id, target, "relies_on")
        if changed:
            w.event("task_changed", viewer.actor, work_id=work_id, agent_id=viewer.agent_id, detail=state)
        return {"task": text, "state": state}
