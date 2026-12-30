"""The team record. This is the only file that writes cards, links, work items and events."""

import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, and_, func, insert, or_, select, update
from sqlalchemy import delete as delete_rows

from . import access, db
from .access import Refused, Viewer
from .joins import ANYONE, Joined
from .live import Live
from .redact import GONE, redact
from .subjects import _words, subject_key, value_key

TYPES = ("decision", "fact", "task", "question", "limit")
LIVE = ("proposed", "agreed", "disputed")
LIMITS = {"subject": 80, "value": 120, "text": 500, "reason": 500, "proof": 300, "source": 500, "name": 60}
TASK_LIMIT = 200
RAW_LIMIT = 5000
MOST_SUGGESTED = 3
MOST_LINKS = 50
MINUTE = 60_000


def new_id() -> str:
    return secrets.token_hex(8)


class Store:
    """Everything one running server shares: the database, the clock, limits and open pages."""

    def __init__(self, engine: Engine, secret: str, clock: Callable[[], int] | None = None):
        self.engine, self.secret = engine, secret.encode()
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        self.live, self.limits = Live(), access.Limits(self.clock)
        self.code_tries = access.Limits(self.clock, 10)
        self.right_pins: set[str] = set()  # people whose PIN was right, but the database went away before that was saved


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
    text = " ".join(text.replace("\x00", "").split())
    if len(text) > RAW_LIMIT:  # cut between words, so half a key is never left for redact() to miss
        text = text[:RAW_LIMIT].rsplit(" ", 1)[0]
    text = redact(text)
    return text if len(text) <= TASK_LIMIT else text[:TASK_LIMIT - 1].rstrip() + "…"


def _hide_split_secrets(fields: dict) -> None:
    """Subject "Staging password" with value "sunshine9": neither looks like a secret alone, but together they do."""
    for name in ("value", "text", "reason", "proof"):
        text = fields.get(name, "")
        if text and len(text.split()) == 1 and re.search(r"\d|\w[@!#$%^&*?+]", text):
            if redact(f"{fields['subject']}: {text}") != f"{fields['subject']}: {text}":
                fields[name] = GONE


def search_words(text: str) -> str:
    """The same tidy words for a card and for a question, in any script."""
    return " ".join(_words(text))


# The event chain

def _digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _card_hash(card, links, objections) -> str:
    return _digest(card.salt, card.id, card.owner_id, card.agent_id, card.type, card.subject, card.value, card.text,
                   card.reason, card.proof, card.source, card.status, card.in_force, card.agreed_by, card.agreed_at,
                   card.created_at, card.shared_at, links, objections)


def _work_hash(work, links, _objections) -> str:
    return _digest(work.salt, work.id, work.agent_id, work.text, work.state, links)


def _attached(c: Connection, *, item: str | None = None, team: str | None = None) -> tuple[dict, dict]:
    """The links and objections of one item, or of a whole team, by the item they belong to."""
    l, o = db.link.c, db.objection.c
    links: dict[str, list] = {}
    objections: dict[str, list] = {}
    for x in c.execute(select(db.link).where(l.from_id == item if item else l.team_id == team)):
        links.setdefault(x.from_id, []).append([x.id, x.to_card, x.kind, x.confirmed])
    for x in c.execute(select(db.objection).where(o.card_id == item if item else o.team_id == team)):
        objections.setdefault(x.card_id, []).append([x.id, x.person_id, x.reason, x.created_at, x.settled_at])
    for found in (*links.values(), *objections.values()):
        found.sort()
    return links, objections


CHAINED = ("team_id", "seq", "id", "kind", "actor_kind", "actor_id", "card_id", "other_id", "work_id", "person_id",
           "agent_id", "detail", "only_for", "at", "item_hash", "prev_hash")


def _event_hash(row: dict) -> str:
    return _digest(*(row[name] for name in CHAINED))


class Change:
    """One change to one team. Adds its events to the chain, and remembers who may hear of it."""

    def __init__(self, c: Connection, team, now: int, secret: bytes):
        self.c, self.team, self.now, self.secret = c, team, now, secret
        self.count, self.last_hash = team.events, team.last_hash or ""
        self.audience: set[str | None] = set()
        self.changed: list[str] = []  # cards that were shared, or got other words
        self.follow: list[str] = []  # ripples that can move on once this is saved

    def event(self, kind: str, actor: tuple[str, str], only_for: str | None = None, **about) -> None:
        item_hash = about.pop("hash", None)
        for name, table, hashed in (("card_id", db.card, _card_hash), ("work_id", db.work, _work_hash)):
            if about.get(name) and kind != "card_deleted":
                item = self.c.execute(select(table).where(table.c.id == about[name])).one()
                if name == "card_id" and item.status == "deleted":  # its words and salt are gone, but a change about it can still go on
                    item_hash = None
                    continue
                links, objections = _attached(self.c, item=item.id)
                item_hash = hashed(item, links.get(item.id, []), objections.get(item.id, []))
        self.count += 1
        row = dict.fromkeys(CHAINED) | about | {
            "team_id": self.team.id, "seq": self.count, "id": new_id(), "kind": kind, "actor_kind": actor[0],
            "actor_id": actor[1], "only_for": only_for, "at": self.now, "item_hash": item_hash,
            "prev_hash": self.last_hash}
        self.last_hash = row["hash"] = _event_hash(row)
        self.c.execute(insert(db.event).values(row))
        self.audience.add(only_for)
        if kind in ("card_shared", "card_edited"):
            self.changed.append(about["card_id"])

    def save(self) -> None:
        if self.count != self.team.events:
            self.c.execute(update(db.team).where(db.team.c.id == self.team.id)
                           .values(events=self.count, last_hash=self.last_hash))

    def card(self, card_id: str, **values) -> None:
        self.c.execute(update(db.card).where(db.card.c.id == card_id).values(
            version=new_id(), changed_at=self.now, **values))


@contextmanager
def change(store: Store, team_id: str, viewer: Viewer | None = None) -> Iterator[Change]:
    """One writer at a time for each team. People hear of it only after it is saved."""
    if viewer:
        team_id = viewer.team_id
    with db.writing(store.engine) as c:
        team = c.execute(select(db.team).where(db.team.c.id == team_id).with_for_update()).first()
        if team is None:
            raise access.missing()
        if viewer and not access.still_allowed(c, viewer):
            raise Refused(401, "bad_key" if viewer.agent_id else "signed_out", "Your access ended before this was "
                                                                               "saved, so nothing was changed.")
        w = Change(c, team, store.clock(), store.secret)
        yield w
        w.save()
    if w.audience:
        store.live.tell(team_id, w.audience)
    if w.changed and viewer:
        from . import helper
        helper.check_related(store, viewer, list(dict.fromkeys(w.changed)))
    for ripple_id in dict.fromkeys(w.follow):
        ripple.follow(store, ripple_id)


def intact(store: Store, team_id: str) -> bool:
    """Checks every event, and that each card still says what its last event recorded."""
    with db.reading(store.engine) as c:
        team = c.execute(select(db.team).where(db.team.c.id == team_id)).one()
        rows = c.execute(select(db.event).where(db.event.c.team_id == team_id).order_by(db.event.c.seq)).mappings()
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
        links, objections = _attached(c, team=team_id)
        for table, hashed in ((db.card, _card_hash), (db.work, _work_hash)):
            for row in c.execute(select(table).where(table.c.team_id == team_id)):
                expected = items.pop(row.id, (0, "never recorded"))[1]
                actual = hashed(row, links.get(row.id, []), objections.get(row.id, []))
                if table is db.card and row.status == "deleted" and expected is None:
                    continue  # before 31 December 2026, an event after the deletion kept the hash of the blanked card
                if actual != expected:
                    return False
    return not items


# A repeated request must not act twice

def keyed(secret: bytes, *parts) -> str:
    """A hash that is useless without the server's secret. Request keys can hold anything, even card text."""
    return hmac.new(secret, json.dumps(parts, default=str).encode(), "sha256").hexdigest()


def _repeated(w: Change, actor_id: str, key: str, action: str, body: tuple = ()) -> str | None:
    """The result of an earlier request with this key. None the first time."""
    k = db.request_key.c
    row = w.c.execute(select(db.request_key).where(k.actor_id == actor_id, k.key == keyed(w.secret, key))).first()
    if row is None:
        return None
    # The body is blank once its card was deleted. Then the key alone decides.
    if row.action != action or row.body and row.body != keyed(w.secret, *body):
        raise Refused(409, "key_reused", "This request key was already used for something else. Try again.")
    return row.result_id


def once(w: Change, actor_id: str, key: str, action: str, result_id: str) -> None:
    """Saves the key in the same transaction as the change. For things that cannot be shown twice."""
    if _repeated(w, actor_id, key, action):
        raise Refused(409, "already_done", "This was already done. Its key was shown once and cannot be shown again. "
                                           "Reload the page and make a new one if you need it.")
    _remember(w, actor_id, key, action, result_id)


def _remember(w: Change, actor_id: str, key: str, action: str, result_id: str, body: tuple = ()) -> None:
    w.c.execute(insert(db.request_key).values(team_id=w.team.id, actor_id=actor_id, key=keyed(w.secret, key),
                                              action=action, body=keyed(w.secret, *body), result_id=result_id, at=w.now))


# Reading cards

def _clashing(a, b, said: dict) -> bool:
    """For two cards on the same subject, by name or because a person joined the subjects. A person's answer wins."""
    if a.id == b.id:
        return False
    answer = said.get(frozenset((a.id, b.id)))
    return answer.disagree if answer else a.value_key != b.value_key and clash.judge(a, b, True) == "disagree"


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

    joined, said = Joined(c, viewer.team_id), clash.answers(c, viewer.team_id)
    told: dict[str, set] = {}  # pairs that a person said do disagree, whatever their subjects are called
    for pair, answer in said.items():
        if answer.disagree:
            for one in pair & ids:
                told.setdefault(one, set()).update(pair - {one})
    pointed = {r.id: r for r in _in_chunks(c, lambda some: access.cards(viewer, db.card.c.id.in_(some), *_can_clash()[::2]),
                                           {i for some in told.values() for i in some})}
    near: dict[str, list] = {}
    for r in _in_chunks(c, lambda some: access.cards(viewer, db.card.c.subject_key.in_(some),
                                                     or_(and_(*_can_clash()), db.card.c.in_force.is_(True))),
                        {key for r in rows if r.subject_key for key in joined.group(viewer.person_id, r.subject_key)}):
        near.setdefault(r.subject_key, []).append(r)

    l = db.link.c
    links = {x.id: x for x in
             _in_chunks(c, lambda some: select(db.link).where(l.team_id == viewer.team_id, l.from_kind == "card",
                                                              l.from_id.in_(some)), ids)
             + _in_chunks(c, lambda some: select(db.link).where(l.team_id == viewer.team_id, l.from_kind == "card",
                                                                l.to_card.in_(some)), ids)}.values()
    ends = {r.id: r for r in _in_chunks(c, lambda some: access.cards(viewer, db.card.c.id.in_(some)),
                                        {i for x in links for i in (x.from_id, x.to_card)})}
    pairs = [(ends[x.from_id], ends[x.to_card], x.kind if x.confirmed else "maybe") for x in links if x.from_id in ends and x.to_card in ends]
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
        same = joined.group(viewer.person_id, r.subject_key) if r.subject_key else ()
        others = [x for key in same for x in near.get(key, [])]
        team_same = joined.group(None, r.subject_key)
        may_clash = r.status in LIVE and r.value_key and r.type in ("decision", "fact", "limit")
        would = {}
        if r.type == "decision" and r.status in LIVE and not r.in_force:
            would = {x.id: x for x in others + targets if x.in_force and x.id != r.id
                     # What the team loses must not depend on a join that only this person can see.
                     and (x in targets or x.subject_key in team_same and not _both_hold(said, r, x))}
        against = {x.id: x for x in others if x.value_key and _clashing(r, x, said)} | {i: pointed[i] for i in told.get(r.id, ()) if i in pointed}
        settler = leader if r.owner_id in gone else r.owner_id
        shown.append(brief(r) | {
            "subject_key": r.subject_key, "also": sorted({x.subject for x in others if x.subject_key != r.subject_key}),
            "reason": r.reason, "source": r.source, "mine": mine,
            "agent": agents.get(r.agent_id), "agent_id": r.agent_id, "agreed_by": names.get(r.agreed_by), "agreed_at": r.agreed_at,
            # Others see only when it was shared. Its owner also sees when it was made.
            "created_at": r.created_at if mine else None, "shared_at": r.shared_at,
            "can_settle": settler == viewer.person_id, "settler": names[settler],
            "objections": objections.get(r.id, []),
            "clashes": [{"other": brief(x)} for x in against.values() if x.id not in replaced]
            if may_clash or r.id in told and r.status in LIVE else [],
            "would_replace": [brief(x) for x in would.values()],
            "relies_on": [brief(b) for b, kind in out_links.get(r.id, []) if kind == "relies_on"],
            "may_rely_on": [brief(b) for b, kind in out_links.get(r.id, []) if kind == "maybe"],
            "relied_on_by": [brief(a) for a, kind in in_links.get(r.id, []) if kind == "relies_on"]})
    return shown


def show_one(c: Connection, viewer: Viewer, card_id: str) -> dict:
    return show(c, viewer, [access.find_card(c, viewer, card_id)])[0]


# Writing cards

def _about(row) -> str | None:
    """A change to a private card is an event only its owner can see."""
    return None if row.shared_at else row.owner_id


def _clashes_of(w: Change, row) -> dict[str, str | None]:
    """What this card disagrees with now, and who may hear of each: one person, or None for the whole team."""
    if row.status not in LIVE:
        return {}
    l, k, joined, said, out = db.link.c, db.card.c, Joined(w.c, w.team.id), clash.answers(w.c, w.team.id), {}
    replaced = set(w.c.scalars(select(l.to_card).where(l.from_id == row.id, l.kind == "replaces"))) | \
        set(w.c.scalars(select(l.from_id).where(l.to_card == row.id, l.kind == "replaces")))
    named = {i for pair, answer in said.items() if answer.disagree and row.id in pair for i in pair - {row.id}}  # a person said so, whatever they are called
    pointed = w.c.execute(select(db.card).where(k.team_id == w.team.id, k.id.in_(named), *_can_clash()[::2])).all() if named else []
    same = w.c.execute(select(db.card).where(k.team_id == w.team.id, k.subject_key.in_(joined.group(ANYONE, row.subject_key)),
                                             *_can_clash())).all() if row.value_key and row.type in ("decision", "fact", "limit") else []
    for other in [*pointed, *same]:
        if other.id in replaced or other.id in out or other.id not in named and not _clashing(row, other, said):
            continue
        if not row.shared_at and not other.shared_at and row.owner_id != other.owner_id:
            continue  # two people's private cards: tell nobody
        only_for = None if row.shared_at and other.shared_at else other.owner_id if row.shared_at else row.owner_id
        # The person who will hear of it must be able to see the join, too.
        if other.id in named or other.subject_key in joined.group(only_for, row.subject_key):
            out[other.id] = only_for
    return out


def _announce_clashes(w: Change, viewer: Viewer, row) -> None:
    """One event for each clash, visible to exactly the people who can see both cards."""
    for other_id, only_for in _clashes_of(w, row).items():
        w.event("clash", viewer.actor, only_for, card_id=row.id, other_id=other_id)


def _both_hold(said: dict, a, b) -> bool:
    """A person said that these two do not disagree, so agreeing one does not end the other."""
    answer = said.get(frozenset((a.id, b.id)))
    return bool(answer and not answer.disagree and a.shared_at and b.shared_at)


def _link(w: Change, from_kind: str, from_id: str, to_card: str, kind: str, confirmed: bool = True) -> None:
    w.c.execute(insert(db.link).values(team_id=w.team.id, id=new_id(), from_kind=from_kind, from_id=from_id,
                                       to_card=to_card, kind=kind, confirmed=confirmed))


def _suggest_links(w: Change, from_kind: str, item_id: str, words: str, subject: str = "") -> None:
    """Up to 3 decisions in force that these words name. Only a suggestion, so no event: nobody did anything."""
    k, l = db.card.c, db.link.c
    have = set(w.c.scalars(select(l.to_card).where(l.from_id == item_id)))
    force = w.c.execute(select(k.id, k.subject, k.subject_key, k.value).where(
        k.team_id == w.team.id, k.in_force.is_(True), k.type == "decision").order_by(k.agreed_at.desc()).limit(2000)).all()
    for found in matcher.named(words, [r for r in force if r.id not in have and r.id != item_id and r.subject_key != subject])[:MOST_SUGGESTED]:
        _link(w, from_kind, item_id, found.id, "relies_on", confirmed=False)


def answer_link(store: Store, viewer: Viewer, link_id: str, right: bool) -> None:
    """Confirms or removes a suggested link. A removed one is remembered, so it is not suggested again."""
    with change(store, viewer.team_id, viewer) as w:
        l = db.link.c
        row = w.c.execute(select(db.link).where(l.id == link_id, l.team_id == w.team.id, l.kind.in_(("relies_on", "unrelated")))).first()
        if row is None:
            raise access.missing()
        _answer_link(w, viewer, row, right)


def _answer_link(w: Change, viewer: Viewer, row, right: bool) -> None:
    target = access.find_card(w.c, viewer, row.to_card)
    if row.from_kind == "card":
        item = access.find_card(w.c, viewer, row.from_id)
        shared, owner = item.shared_at is not None, item.owner_id
    else:
        work = w.c.execute(select(db.work).where(db.work.c.id == row.from_id)).one()
        shared, owner = True, w.c.scalar(select(db.agent.c.owner_id).where(db.agent.c.id == work.agent_id))
    if right == (row.kind == "relies_on") and (row.confirmed or not right):
        return  # someone answered this already, in the same way
    if row.confirmed and row.kind == "relies_on":
        raise Refused(409, "confirmed", "Someone confirmed this link already.")
    w.c.execute(update(db.link).where(db.link.c.id == row.id).values(confirmed=True, kind="relies_on" if right else "unrelated"))
    w.event("link_added" if right else "link_refused", viewer.actor, None if shared and target.shared_at else owner,
            **{f"{row.from_kind}_id": row.from_id, "other_id": row.to_card})


def not_related(store: Store, viewer: Viewer, item_id: str, card_ids: list[str]) -> None:
    """An AI says that its own work or card does not rely on these. Only suggestions can be removed this way."""
    with change(store, viewer.team_id, viewer) as w:
        l = db.link.c
        for row in w.c.execute(select(db.link).where(l.team_id == w.team.id, l.from_id == item_id, l.to_card.in_(card_ids[:MOST_LINKS]),
                                                     l.kind == "relies_on", l.confirmed.is_(False))).all():
            _answer_link(w, viewer, row, False)


def suggested_links(c: Connection, viewer: Viewer, most: int = 5) -> list[dict]:
    """Links that nobody confirmed yet, the person's own work first."""
    l, k, t, a = db.link.c, db.card.c, db.work.c, db.agent.c
    rows = c.execute(select(db.link).where(l.team_id == viewer.team_id, l.confirmed.is_(False), l.kind == "relies_on")).all()
    cards = {r.id: r for r in _in_chunks(c, lambda some: access.cards(viewer, k.id.in_(some)), {i for x in rows for i in (x.from_id, x.to_card)})}
    works = {}
    for r in c.execute(select(db.work, a.name, a.owner_id).join(db.agent, a.id == t.agent_id).where(
            t.team_id == viewer.team_id, a.stopped_at.is_(None)).order_by(t.changed_at, t.created_at)):
        works[r.agent_id] = r  # only the newest work of each AI
    works = {r.id: r for r in works.values() if r.state != "done"}
    out = []
    for x in rows:
        item, target = works.get(x.from_id) if x.from_kind == "work" else cards.get(x.from_id), cards.get(x.to_card)
        if item is None or target is None or target.status not in LIVE or x.from_kind == "card" and item.status not in LIVE:
            continue
        name = item.text if x.from_kind == "work" else item.subject + (f": {item.value}" if item.value else "")
        out.append({"id": x.id, "name": name, "agent": item.name if x.from_kind == "work" else None, "mine": item.owner_id == viewer.person_id,
                    "at": item.changed_at, "to": {"id": target.id, "subject": target.subject, "value": target.value}})
    out.sort(key=lambda x: (not x["mine"], -x["at"], x["id"]))
    return out[:most]


def _targets(w: Change, viewer: Viewer, relies_on: list[str] | None) -> list:
    """The cards named in relies_on. Never quietly drops one, because the ripple follows these links."""
    ids = list(dict.fromkeys(relies_on or []))
    if len(ids) > MOST_LINKS:
        raise Refused(422, "too_many_links", f"That relies on too many cards. Name at most {MOST_LINKS}.")
    return [access.find_card(w.c, viewer, i) for i in ids]


def _add_links(w: Change, viewer: Viewer, from_kind: str, item_id: str, owner_id: str, shared: bool, targets) -> int:
    """Adds the links that are new, with one event each. Only people who can see both ends see the event."""
    l, added = db.link.c, 0
    have = {x.to_card: x for x in w.c.execute(select(db.link).where(l.from_id == item_id, l.kind.in_(("relies_on", "unrelated"))))}
    for target in targets:
        if target.id != item_id and not ((old := have.get(target.id)) and old.confirmed and old.kind == "relies_on"):
            if old:  # it was only suggested, or someone had said no
                w.c.execute(update(db.link).where(l.id == old.id).values(confirmed=True, kind="relies_on"))
            else:
                _link(w, from_kind, item_id, target.id, "relies_on")
            w.event("link_added", viewer.actor, None if shared and target.shared_at else owner_id,
                    **{f"{from_kind}_id": item_id, "other_id": target.id})
            added += 1
    return added


def _fields(given: dict) -> dict:
    """Cleaned text for a card. Only the fields that were given."""
    out = {name: tidy(name, given[name]) for name in ("subject", "value", "text", "reason", "proof", "source")
           if name in given}
    for name in ("subject", "text"):
        if name in out and not out[name]:
            raise Refused(422, "empty", f"The {name} is empty. Write a few words.")
    if out.get("source") and not out["source"].startswith(("https://", "http://")):
        raise Refused(422, "bad_source", "The source must be a web address that starts with https://")
    return out


def _finish(fields: dict) -> dict:
    """Everything worked out from the full text of a card."""
    _hide_split_secrets(fields)
    return fields | {"subject_key": subject_key(fields["subject"]), "value_key": value_key(fields["value"]),
                     "search": search_words(" ".join(fields[f] for f in ("subject", "value", "text", "reason", "proof")))}


def _same_card(w: Change, viewer: Viewer, type_: str, fields: dict):
    """A live card that already says this, among the cards this viewer can see."""
    c = db.card.c
    rows = w.c.execute(access.cards(viewer, c.type == type_, c.subject_key == fields["subject_key"],
                                    c.value_key == fields["value_key"], c.status.in_(LIVE))
                       .order_by(c.in_force.desc(), c.shared_at.is_(None), c.created_at)).all()
    return next((r for r in rows if r.value_key or r.text == fields["text"]), None)


def add_card(store: Store, viewer: Viewer, given: dict, shared: bool, key: str | None = None,
             reuse: bool = False, also: Callable | None = None, said: str = "") -> tuple[dict, bool | str]:
    """Adds a card. Returns it, and whether it is new. With reuse, a repeat returns the card that exists,
    and "linked" if the repeat added links to it."""
    if given["type"] not in TYPES:
        raise Refused(422, "bad_type", "The type must be one of: " + ", ".join(TYPES) + ".")
    fields = _finish({"value": "", "reason": "", "proof": "", "source": ""} |
                     _fields({k: v for k, v in given.items() if k in LIMITS and v is not None}))
    if said:  # an import says who said it, where and when. Everyone else may only give a web address
        fields["source"] = tidy("source", said)
    replaces, body = given.get("replaces") or None, (sorted(given.items()), shared)
    with change(store, viewer.team_id, viewer) as w:
        actor_kind, actor_id = viewer.actor
        if key and (done := _repeated(w, actor_id, key, "add_card", body)):
            return show_one(w.c, viewer, done), False
        targets = _targets(w, viewer, given.get("relies_on"))
        if replaces:
            access.find_card(w.c, viewer, replaces)
        found = _same_card(w, viewer, given["type"], fields) if reuse else None
        card_id = found.id if found else new_id()
        if key:
            _remember(w, actor_id, key, "add_card", card_id, body)
        if found:
            added = found.owner_id == viewer.person_id and _add_links(
                w, viewer, "card", card_id, viewer.person_id, found.shared_at is not None, targets)
            return show_one(w.c, viewer, card_id), "linked" if added else False
        w.c.execute(insert(db.card).values(
            team_id=w.team.id, id=card_id, owner_id=viewer.person_id, agent_id=viewer.agent_id, type=given["type"],
            salt=secrets.token_hex(16), version=new_id(), status="proposed", in_force=False, created_at=w.now,
            changed_at=w.now, shared_at=w.now if shared else None, **fields))
        for target in targets:
            _link(w, "card", card_id, target.id, "relies_on")
        if replaces:
            _link(w, "card", card_id, replaces, "replaces")
        if given["type"] != "question":
            _suggest_links(w, "card", card_id, f"{fields['subject']} . {fields['value']} . {fields['text']}", fields["subject_key"])
        row = access.find_card(w.c, viewer, card_id)
        w.event("card_shared" if shared else "card_added", viewer.actor, _about(row), card_id=card_id)
        _announce_clashes(w, viewer, row)
        if also:  # what must be saved together with the card, or not at all
            also(w, card_id)
        return show_one(w.c, viewer, card_id), True


@contextmanager
def _acting(store: Store, viewer: Viewer, action: str, card_id: str, version: str, key: str, *body):
    """The steps every action on a card shares. Yields (change, card), or (change, None) for a repeat."""
    assert viewer.agent_id is None, "only a person can act on a card"
    with change(store, viewer.team_id, viewer) as w:
        row = access.find_card(w.c, viewer, card_id)  # first, so nothing below can hint at a hidden card
        if _repeated(w, viewer.person_id, key, f"{action} {card_id}", (version, *body)):
            yield w, None
            return
        if row.version != version:
            raise Refused(409, "changed", "This card changed after you opened it. Here is what it says now. "
                                          "Read it, then decide again.", show_one(w.c, viewer, card_id))
        if row.status == "deleted":
            raise Refused(409, "deleted", "This card was deleted.")
        _remember(w, viewer.person_id, key, f"{action} {card_id}", card_id, (version, *body))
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
            for match, a, b in Joined(w.c, w.team.id).rows:  # a join made while it was private now works for everyone
                if card_id in (a.id, b.id) and a.shared_at and b.shared_at:
                    w.event("subjects_joined" if match.same else "subjects_kept_apart", viewer.actor, card_id=a.id,
                            other_id=b.id, person_id=match.person_id)
            for pair, answer in clash.answers(w.c, w.team.id).items():  # only the owner of a private card could answer, so this is their own word, told now
                if card_id in pair and not answer.disagree:
                    a, b = (w.c.execute(select(db.card).where(db.card.c.id == i)).one() for i in (answer.card_a, answer.card_b))
                    if a.shared_at and b.shared_at and "deleted" not in (a.status, b.status):
                        w.event("clash_denied", viewer.actor, card_id=a.id, other_id=b.id, person_id=answer.person_id)
            _announce_clashes(w, viewer, row)  # also a pair that this person already called a disagreement
            l, k, a = db.link.c, db.work.c, db.agent.c
            for x in w.c.execute(select(l.from_id, k.agent_id).join(db.work, k.id == l.from_id).join(db.agent, a.id == k.agent_id).where(
                    l.to_card == card_id, l.from_kind == "work", l.kind == "relies_on", l.confirmed.is_(True), a.stopped_at.is_(None))).all():
                w.event("link_added", viewer.actor, work_id=x.from_id, other_id=card_id, agent_id=x.agent_id)  # the team sees this link from now on, so it is told now
            guard.note_reasons(w, viewer, [card_id])
        return show_one(w.c, viewer, card_id)


def edit(store, viewer, card_id, version, key, given: dict) -> dict:
    fields = _fields(given)
    with _acting(store, viewer, "edit", card_id, version, key, sorted(given.items())) as (w, row):
        if row:
            if row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only the owner of this card can edit it.")
            if row.agreed_at:
                raise Refused(409, "agreed_text", "The team agreed this text, so it cannot be edited. "
                                                  "Write a new card that replaces it.")
            if row.status != "proposed":
                raise Refused(409, "closed", "This card can no longer be edited. Write a new one.")
            whole = {name: getattr(row, name) for name in ("subject", "value", "text", "reason", "proof", "source")}
            if fields.get("proof", row.proof) != row.proof and not row.source.startswith("http"):
                whole["source"] = ""  # it says who said these exact words, in an import. Other words need another source
            before = _clashes_of(w, row)
            w.card(card_id, **_finish(whole | fields))
            new = access.find_card(w.c, viewer, card_id)
            w.event("card_edited", viewer.actor, _about(new), card_id=card_id,
                    detail=None if any(getattr(new, f) != getattr(row, f) for f in ("subject", "value", "text")) else "only why")
            if new.subject_key != row.subject_key:  # the person joined the old words, not the new ones
                for match, a, b in Joined(w.c, w.team.id).rows:
                    if card_id in (a.id, b.id):
                        _undo(w, viewer, match, a, b)
            if any(getattr(new, f) != getattr(row, f) for f in ("subject", "value", "text")):  # so was an answer about them
                for pair, answer in clash.answers(w.c, w.team.id).items():
                    if card_id in pair:
                        w.c.execute(delete_rows(db.clash_answer).where(db.clash_answer.c.id == answer.id))
                        a, b = (w.c.execute(select(db.card).where(db.card.c.id == i)).one() for i in (card_id, *(pair - {card_id})))
                        _pair_event(w, viewer, "clash_reopened", a, b)
            if (new.subject_key, new.value_key) != (row.subject_key, row.value_key):
                _announce_clashes(w, viewer, new)
            now = _clashes_of(w, new)
            for other_id, only_for in now.items():
                if other_id not in before and (new.subject_key, new.value_key) == (row.subject_key, row.value_key):
                    w.event("clash", viewer.actor, only_for, card_id=card_id, other_id=other_id)
            for other_id, only_for in before.items():
                if other_id not in now:
                    w.event("clash_over", viewer.actor, only_for, card_id=card_id, other_id=other_id)
        return show_one(w.c, viewer, card_id)


def agree(store, viewer, card_id, version, key, replacing: list[dict]) -> dict:
    with _acting(store, viewer, "agree", card_id, version, key, replacing) as (w, row):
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
            for before in old:
                l = db.link.c
                if not w.c.scalar(select(l.id).where(l.from_id == card_id, l.to_card == before.id, l.kind == "replaces")):
                    _link(w, "card", card_id, before.id, "replaces")
            w.event("card_agreed", viewer.actor, card_id=card_id)  # after its links, which its hash covers
            for before in old:
                w.card(before.id, status="replaced", in_force=False)
                _close_objections(w, before.id)
                w.event("card_replaced", viewer.actor, card_id=before.id, other_id=card_id)
            if old:
                ripple.opened(w, viewer, card_id, "replaced")
        return show_one(w.c, viewer, card_id)


def object_to(store, viewer, card_id, version, key, reason: str) -> dict:
    reason = tidy("reason", reason, 300)
    if not reason:
        raise Refused(422, "empty", "Say why you object, in a few words.")
    with _acting(store, viewer, "object", card_id, version, key, reason) as (w, row):
        if row:
            if not row.shared_at:
                raise Refused(409, "not_shared", "This card is private, so only you can see it. Edit it instead.")
            if row.type != "decision" or row.status not in LIVE:
                raise Refused(409, "closed", "Only a proposed or agreed decision can be objected to.")
            w.c.execute(insert(db.objection).values(team_id=w.team.id, id=new_id(), card_id=card_id, reason=reason,
                                                    person_id=viewer.person_id, created_at=w.now))
            w.card(card_id, status="disputed")
            w.event("card_objected", viewer.actor, card_id=card_id)
            if row.in_force:
                ripple.paused(w, viewer, card_id)
        return show_one(w.c, viewer, card_id)


def settle(store, viewer, card_id, version, key, keep: bool) -> dict:
    with _acting(store, viewer, "settle", card_id, version, key, keep) as (w, row):
        if row:
            if row.status != "disputed":
                raise Refused(409, "closed", "There is no open objection to settle.")
            _need_settler(w, viewer, row)
            _close_objections(w, card_id)
            if keep:
                w.card(card_id, status="agreed" if row.in_force else "proposed")
                w.event("card_kept", viewer.actor, card_id=card_id)
                ripple.resumed(w, viewer, card_id)
            else:
                w.card(card_id, status="dropped", in_force=False)
                w.event("card_dropped", viewer.actor, card_id=card_id)
                if row.in_force and not ripple.turned_back(w, viewer, card_id):
                    ripple.opened(w, viewer, card_id, "dropped")
        return show_one(w.c, viewer, card_id)


def drop(store, viewer, card_id, version, key) -> dict:
    with _acting(store, viewer, "drop", card_id, version, key) as (w, row):
        if row:
            if row.status not in LIVE:
                raise Refused(409, "closed", f"This card is already {row.status}.")
            if row.status == "disputed":
                _need_settler(w, viewer, row)
            elif not row.in_force and not _may_settle(w, viewer, row) and row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only its owner can drop a proposal. You can object to it instead.")
            _close_objections(w, card_id)
            w.card(card_id, status="dropped", in_force=False)
            w.event("card_dropped", viewer.actor, _about(row), card_id=card_id)
            guard.note_reasons(w, viewer, [card_id])
            # Dropping a disputed decision settles the objection, so the earlier one counts again.
            if row.in_force and not (row.status == "disputed" and ripple.turned_back(w, viewer, card_id)):
                ripple.opened(w, viewer, card_id, "dropped")
            ripple.went(w, card_id)
        return show_one(w.c, viewer, card_id)


def delete(store, viewer, card_id, version, key) -> dict:
    with _acting(store, viewer, "delete", card_id, version, key) as (w, row):
        if row:
            if row.owner_id != viewer.person_id:
                raise Refused(403, "not_yours", "Only the owner of this card can delete it.")
            if row.in_force:
                raise Refused(409, "in_force", "The team agreed this decision. Drop it first, then delete it.")
            blank = dict.fromkeys(("subject", "subject_key", "value", "value_key", "text", "reason", "proof",
                                   "source", "salt", "search"), "")
            w.card(card_id, status="deleted", **blank)
            w.c.execute(update(db.request_key).where(db.request_key.c.result_id == card_id).values(body=""))
            w.c.execute(update(db.objection).where(db.objection.c.card_id == card_id)
                        .values(reason="", settled_at=func.coalesce(db.objection.c.settled_at, w.now)))
            w.event("card_deleted", viewer.actor, _about(row), card_id=card_id)
            ripple.went(w, card_id)
            if row.status not in ("dropped", "replaced"):  # else it was told then
                guard.note_reasons(w, viewer, [card_id])
        return show_one(w.c, viewer, card_id)


# Joined subjects

def _pair_event(w: Change, viewer: Viewer, kind: str, a, b) -> None:
    hidden = next((x for x in (a, b) if x.shared_at is None), None)
    w.event(kind, viewer.actor, hidden.owner_id if hidden else None, card_id=a.id, other_id=b.id)


def _undo(w: Change, viewer: Viewer, match, a, b) -> None:
    w.c.execute(update(db.subject_match).where(db.subject_match.c.id == match.id).values(undone_at=w.now))
    _pair_event(w, viewer, "join_undone" if match.same else "kept_apart_undone", a, b)


def join(store: Store, viewer: Viewer, card_a: str, card_b: str, same: bool, key: str) -> None:
    """A person says that two cards are about the same subject, or are not. The cards stay as they are."""
    assert viewer.agent_id is None, "only a person can join subjects"
    with change(store, viewer.team_id, viewer) as w:
        a, b = access.find_card(w.c, viewer, card_a), access.find_card(w.c, viewer, card_b)
        if _repeated(w, viewer.person_id, key, "join", (card_a, card_b, same)):
            return
        if "deleted" in (a.status, b.status):
            raise Refused(409, "deleted", "One of these cards was deleted.")
        if a.subject_key == b.subject_key:
            raise Refused(409, "same_name", "These two already have the same subject.")
        joined, who = Joined(w.c, w.team.id), viewer.person_id
        for match, x, y in joined.rows:  # a new answer about the same two subjects takes the place of the old one
            if joined._sees(who, x, y) and {x.subject_key, y.subject_key} == {a.subject_key, b.subject_key}:
                if match.same == same:
                    return
                _undo(w, viewer, match, x, y)
        joined = Joined(w.c, w.team.id)
        if not same and b.subject_key in joined.group(who, a.subject_key):
            raise Refused(409, "joined", "These subjects are joined through another one. Undo that join first.")
        if same and joined.answered(who, a.subject_key, b.subject_key):
            raise Refused(409, "kept_apart", "Someone said that two of these subjects are different, and this join would make them one. "
                                             "Undo that answer first.")
        match_id = new_id()
        w.c.execute(insert(db.subject_match).values(team_id=w.team.id, id=match_id, card_a=a.id, card_b=b.id, same=same,
                                                    person_id=who, at=w.now))
        _remember(w, who, key, "join", match_id, (card_a, card_b, same))
        _pair_event(w, viewer, "subjects_joined" if same else "subjects_kept_apart", a, b)
        if same and all(x.status in LIVE and x.value_key and x.type in ("decision", "fact", "limit") for x in (a, b)) \
                and _clashing(a, b, clash.answers(w.c, w.team.id)):
            _pair_event(w, viewer, "clash", a, b)


def undo_join(store: Store, viewer: Viewer, match_id: str) -> None:
    """Anyone who can see both cards may undo it."""
    assert viewer.agent_id is None, "only a person can join subjects"
    with change(store, viewer.team_id, viewer) as w:
        joined = Joined(w.c, w.team.id)
        for match, a, b in joined.rows:
            if match.id == match_id and joined._sees(viewer.person_id, a, b):
                return _undo(w, viewer, match, a, b)
        raise access.missing()


def say_disagree(store: Store, viewer: Viewer, card_a: str, card_b: str, disagree: bool, key: str) -> None:
    """A person says whether two cards disagree. Anyone who can see both may change the answer."""
    assert viewer.agent_id is None, "only a person can answer this"
    with change(store, viewer.team_id, viewer) as w:
        a, b = access.find_card(w.c, viewer, card_a), access.find_card(w.c, viewer, card_b)
        if _repeated(w, viewer.person_id, key, "disagree", (card_a, card_b, disagree)):
            return
        if a.id == b.id:
            raise Refused(409, "same_card", "Choose two different cards.")
        if not {a.status, b.status} <= set(LIVE):
            raise Refused(409, "closed", "One of these cards is no longer in use.")
        before = clash.answers(w.c, w.team.id).get(frozenset((a.id, b.id)))
        answer_id = before.id if before else new_id()
        q = db.clash_answer
        if before:
            w.c.execute(update(q).where(q.c.id == before.id).values(disagree=disagree, person_id=viewer.person_id, at=w.now))
        else:
            w.c.execute(insert(q).values(team_id=w.team.id, id=answer_id, card_a=a.id, card_b=b.id, disagree=disagree,
                                         person_id=viewer.person_id, at=w.now))
        _remember(w, viewer.person_id, key, "disagree", answer_id, (card_a, card_b, disagree))
        if before is None or before.disagree != disagree:
            _pair_event(w, viewer, "clash_confirmed" if disagree else "clash_denied", a, b)
            guard.note_reasons(w, viewer, [a.id, b.id])


# What an AI reports

ACTIVITIES = {"SessionStart": "started", "UserPromptSubmit": "working", "PostToolUse": "using_tool",
              "Stop": "waiting", "SessionEnd": "ended"}


def connected(store: Store, agent) -> None:
    """The first use of a key, by any route. Tools without hooks show as connected too."""
    if agent.connected_at is None:
        with change(store, agent.team_id, _as_viewer(agent)) as w:
            a = db.agent.c
            first = w.c.execute(update(db.agent).where(a.id == agent.id, a.connected_at.is_(None))
                                .values(connected_at=w.now)).rowcount
            if first:
                w.event("agent_connected", ("agent", agent.id), agent_id=agent.id)


def _last_activity(c: Connection, agent):
    e = db.event.c
    return c.execute(select(e.detail, e.at).where(e.team_id == agent.team_id, e.actor_id == agent.id,
                                                  e.kind == "activity").order_by(e.seq.desc()).limit(1)).first()


def _as_viewer(agent) -> Viewer:
    return Viewer(agent.team_id, agent.owner_id, agent.id)


def activity(store: Store, agent, kind: str) -> None:
    """Records the kind of activity only. The same kind again within a minute adds nothing."""
    def repeats(c) -> bool:
        last = _last_activity(c, agent)
        return bool(last and last.detail == kind and store.clock() - last.at < MINUTE)

    with store.engine.connect() as c:
        if repeats(c):
            return
    with change(store, agent.team_id, _as_viewer(agent)) as w:
        if not repeats(w.c):
            w.event("activity", ("agent", agent.id), agent_id=agent.id, detail=kind)


def set_task(store: Store, viewer: Viewer, task: str, state: str, relies_on: list[str] | None, unrelated: list[str] | None = None) -> dict:
    if state not in ("working", "blocked", "done"):
        raise Refused(422, "bad_state", "The state must be working, blocked or done.")
    text = tidy_task(task)
    if not text:
        raise Refused(422, "empty", "Say what you are working on in a few words.")
    with change(store, viewer.team_id, viewer) as w:
        targets = _targets(w, viewer, relies_on)
        k = db.work.c
        now = w.c.execute(select(db.work).where(k.agent_id == viewer.agent_id)
                          .order_by(k.changed_at.desc(), k.created_at.desc()).limit(1)).first()
        if now and now.text == text:
            work_id = now.id
            if now.state != state:
                w.c.execute(update(db.work).where(k.id == work_id).values(state=state, changed_at=w.now))
                w.event("task_changed", viewer.actor, work_id=work_id, agent_id=viewer.agent_id, detail=state)
            _add_links(w, viewer, "work", work_id, viewer.person_id, True, targets)
        else:
            work_id = new_id()
            w.c.execute(insert(db.work).values(team_id=w.team.id, id=work_id, agent_id=viewer.agent_id, text=text,
                                               salt=secrets.token_hex(16), state=state, created_at=w.now,
                                               changed_at=w.now))
            for target in targets:
                _link(w, "work", work_id, target.id, "relies_on")
            _suggest_links(w, "work", work_id, text)
            w.event("task_changed", viewer.actor, work_id=work_id, agent_id=viewer.agent_id, detail=state)
        l, k = db.link.c, db.card.c
        for row in w.c.execute(select(db.link).where(l.from_id == work_id, l.to_card.in_((unrelated or [])[:MOST_LINKS]), l.kind == "relies_on",
                                                     l.confirmed.is_(False))).all():
            _answer_link(w, viewer, row, False)
        maybe = w.c.execute(access.cards(viewer, k.id.in_(select(l.to_card).where(
            l.from_id == work_id, l.kind == "relies_on", l.confirmed.is_(False))))).all()
        return {"task": text, "state": state, "may_rely_on": [{"id": r.id, "subject": r.subject, "value": r.value} for r in maybe]}


from . import clash, guard, matcher, ripple  # noqa: E402  (it needs the functions above)
