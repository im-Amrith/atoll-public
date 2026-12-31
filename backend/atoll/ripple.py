"""What happens after a decision changes: the plan, telling the AIs, confirmations, objections and corrections.

planner.py decides what is affected. This file keeps the plan, and passes each AI a note about its own part only.
docs/plans/step-3.md has the rules.

A part that comes from a private card carries only_for, its owner. Nothing about it may reach anyone else: no name, no
count, no order and no sign in the plan's fingerprint.
"""

import json
import logging
import threading
from dataclasses import dataclass

from sqlalchemy import Connection, and_, insert, or_, select, update

from . import access, db, planner, record
from .access import Refused, Viewer
from .joins import Joined
from .subjects import _words

log = logging.getLogger("atoll")
SERVER = ("server", "atoll")
OPEN = ("planned", "running", "back")
# planned: waits for a person. running: AIs are being told. back: the change lost, corrections are out.
# done: every part is settled. taken: a newer change of the same decision took over


# Working out the plan

@dataclass
class Found:
    plan: planner.Plan
    rows: dict  # item ID -> its card or work row
    agents: dict  # agent ID -> its row, for works
    changed: list  # the cards that are no longer in force


def _before(c: Connection, team_id: str, card_ids: list[str]) -> list[str]:
    """These cards and every decision they replaced, however long ago. Whoever still relies on one of them is behind."""
    l, found, todo = db.link.c, list(card_ids), list(card_ids)
    while todo:
        todo = [i for i in c.scalars(select(l.to_card).where(l.team_id == team_id, l.kind == "replaces", l.from_id.in_(todo)))
                if i not in found]
        found += dict.fromkeys(todo)
    return found


def _changed(c: Connection, r) -> list[str]:
    ids = _before(c, r.team_id, [r.card_id])
    return ids[1:] if r.kind == "replaced" else ids


def work_out(c: Connection, team_id: str, changed: list[str], new: str | None, person: str | None = None) -> Found:
    """The plan, from what the whole team can see. With a person, also from that person's private cards."""
    k, w, l, a, p = db.card.c, db.work.c, db.link.c, db.agent.c, db.person.c
    seen = and_(k.team_id == team_id, or_(k.shared_at.is_not(None), k.owner_id == person) if person else k.shared_at.is_not(None))
    cards = {r.id: r for r in c.execute(select(k.id, k.type, k.subject, k.value, k.subject_key, k.value_key, k.status, k.in_force,
                                               k.owner_id, k.agent_id, k.shared_at, k.created_at).where(seen))}
    agents = {r.id: r for r in c.execute(select(db.agent, p.left_at).join(db.person, p.id == a.owner_id).where(a.team_id == team_id))}
    works, latest = {}, {}
    for r in c.execute(select(db.work).where(w.team_id == team_id).order_by(w.changed_at, w.created_at)):
        works[r.id] = r
        latest[r.agent_id] = r.id
    gone, joined = set(changed), Joined(c, team_id)
    about = [cards[i] for i in changed if i in cards]
    keys = {x for r in about for x in joined.group(person, r.subject_key)}
    said = [set(_words(r.subject)) for r in about] + [set(_words(r.value)) for r in about if r.value]
    said = [s for s in said if s]

    items, old, dead = [], set(), set()
    for r in cards.values():
        if r.id in gone or r.id == new or r.status == "deleted":
            continue
        if r.status not in record.LIVE:
            dead.add(r.id)
        items.append(planner.Item(r.id, r.type == "decision", r.subject_key in keys, False, r.created_at))
    for r in works.values():
        agent = agents.get(r.agent_id)
        if latest[r.agent_id] != r.id:
            old.add(r.id)
        elif agent is None or agent.stopped_at or agent.left_at:
            old.add(r.id)
        words = set(_words(r.text))
        items.append(planner.Item(r.id, False, any(s <= words for s in said), r.state == "done" or r.id in old, r.created_at))
    edges = []
    for x in c.execute(select(l.from_id, l.to_card, l.confirmed).where(l.team_id == team_id, l.kind == "relies_on")):
        # A replaced card may have carried the old choice on. That is a reason to look, not proof.
        edges.append((x.from_id, "X" if x.to_card in gone else x.to_card, x.confirmed and x.from_id not in dead and x.to_card not in dead))
    plan = planner.plan("X", items, edges)
    for i in dead:
        plan.items.pop(i, None)
    for i in old:  # earlier or finished work says something only if a link leads to it
        if plan.items[i].why not in ("finished", "suggested"):
            plan.items.pop(i)
    return Found(plan, cards | works, agents, about)


def _extra(team: Found, own: Found, person: str) -> list[planner.Placed]:
    """What a person's own private cards add to the plan. Only for that person, and only about their own work."""
    out = []
    for i, x in own.plan.items.items():
        if _who(own, i)[1] != person:
            continue
        before = team.plan.items.get(i)
        if x.group == "must" and (before is None or before.group != "must") or \
                x.group == "check" and x.why != "unknown" and (before is None or before.group == "none"):
            out.append(x)
    return out


def _fingerprint(found: Found) -> str:
    """Changes when the team's plan does. A private card can never change it."""
    return record._digest([(i, x.group, x.why, x.via, x.place, x.after, _who(found, i)) for i, x in sorted(found.plan.items.items())])[:16]


def _who(found: Found, item_id: str) -> tuple[str | None, str]:
    """The AI and the person who look after an item. Only a person can change a decision, so a decision has no AI."""
    row = found.rows[item_id]
    if hasattr(row, "text"):
        return row.agent_id, found.agents[row.agent_id].owner_id
    agent = found.agents.get(row.agent_id)
    alive = agent is not None and row.type != "decision" and not agent.stopped_at and not agent.left_at
    return (agent.id if alive else None), row.owner_id


# Opening, pausing and turning back. Called by record.py inside the person's own change

def _rows(c: Connection, *where):
    return c.execute(select(db.ripple).where(*where)).all()


def _parts(c: Connection, ripple_id: str) -> list:
    q = db.ripple_part.c
    return c.execute(select(db.ripple_part).where(q.ripple_id == ripple_id).order_by(q.place, q.id)).all()


def opened(w, viewer: Viewer, card_id: str, kind: str) -> None:
    """A decision was replaced or dropped. The plan waits for a person. Nobody is told yet."""
    r = db.ripple.c
    ripple_id = record.new_id()
    w.c.execute(insert(db.ripple).values(team_id=w.team.id, id=ripple_id, card_id=card_id, kind=kind, person_id=viewer.person_id,
                                         state="planned", opened_at=w.now))
    row = _rows(w.c, r.id == ripple_id)[0]
    changed = _changed(w.c, row)
    carried = {}  # one part for each item, even if two changes became one
    for before in _rows(w.c, r.team_id == w.team.id, r.state.in_(OPEN), r.id != ripple_id, r.card_id.in_([*changed, card_id])):
        w.c.execute(update(db.ripple).where(r.id == before.id).values(state="taken", done_at=w.now))
        for p in _parts(w.c, before.id):
            if p.note and not p.confirmed_at and not p.ended and (p.item_id, p.only_for) not in carried:  # it acts on news that is old now
                values = {k: getattr(p, k) for k in ("item_kind", "item_id", "agent_id", "person_id", "only_for", "told_at")}
                w.c.execute(insert(db.ripple_part).values(team_id=w.team.id, id=record.new_id(), ripple_id=ripple_id, grp="must",
                                                          why="told", place=0, after="[]", note="", ended="", **values))
                carried[p.item_id, p.only_for] = True
    found = work_out(w.c, w.team.id, changed, card_id if kind == "replaced" else None)
    nothing = not carried and not any(x.group == "must" or x.group == "check" and x.why != "unknown" for x in found.plan.items.values())
    w.event("ripple_opened", viewer.actor, card_id=card_id)
    _one_note(w, ripple_id)
    for p in _parts(w.c, ripple_id):
        _note(w, row, p, "stop")
    if nothing:  # decided from shared cards alone, or a plan that waits for no visible reason would give a private one away
        _store_plan(w, row, found, set())
        _add_private(w, row, found, changed)
        _close(w, row)
        _advance(w, _rows(w.c, r.id == ripple_id)[0])


def _add_private(w, row, found: Found, changed: list[str]) -> None:
    team_parts = {p.item_id for p in _parts(w.c, row.id) if p.only_for is None and p.place}
    for person in _with_private(w.c, w.team.id):
        own = work_out(w.c, w.team.id, changed, _new(row), person)
        for x in _extra(found, own, person):
            if x.id not in team_parts:
                _part(w, row, own, x, person, x.place or len(own.plan.order) + 1)
    _one_note(w, row.id)


def _one_note(w, ripple_id: str) -> None:
    """A private part ends when the team's own plan has the same item, so its AI hears of it once. Only its owner sees that it ended."""
    q, parts = db.ripple_part.c, _parts(w.c, ripple_id)
    open_ = {p.item_id for p in parts if p.only_for is None and (p.place or p.note)}
    w.c.execute(update(db.ripple_part).where(q.id.in_([p.id for p in parts if p.only_for and p.item_id in open_])).values(ended="gone"))


def went(w, card_id: str) -> None:
    """A card was dropped or deleted. Whoever waited for it can go on."""
    q, r = db.ripple_part.c, db.ripple.c
    w.follow += w.c.scalars(select(r.id).join(db.ripple_part, q.ripple_id == r.id).where(
        q.item_id == card_id, r.team_id == w.team.id, r.state.in_(("running", "back", "done")), r.paused_at.is_(None)).distinct()).all()


def _with_private(c: Connection, team_id: str) -> list[str]:
    k, p = db.card.c, db.person.c
    return list(c.scalars(select(k.owner_id).join(db.person, p.id == k.owner_id)
                          .where(k.team_id == team_id, k.shared_at.is_(None), k.status.in_(record.LIVE), p.left_at.is_(None)).distinct()))


def _close(w, row) -> None:
    w.c.execute(update(db.ripple).where(db.ripple.c.id == row.id).values(state="done", done_at=w.now))
    w.event("ripple_done", SERVER, card_id=row.card_id)


def _newest(w, card_id: str):
    r = db.ripple.c
    return w.c.execute(select(db.ripple).where(r.team_id == w.team.id, r.card_id == card_id, r.kind == "replaced", r.state != "taken")
                       .order_by(r.opened_at.desc()).limit(1)).first()


def paused(w, viewer: Viewer, card_id: str) -> None:
    """Someone objected. Everyone who was told hears that the change is on hold."""
    row = _newest(w, card_id)
    if row and row.paused_at is None and row.state != "back":
        w.c.execute(update(db.ripple).where(db.ripple.c.id == row.id).values(paused_at=w.now))
        w.event("ripple_paused", viewer.actor, card_id=card_id)
        for p in _parts(w.c, row.id):
            if p.note and not p.ended:
                _note(w, row, p, "stop")


def resumed(w, viewer: Viewer, card_id: str) -> None:
    """The objection lost. The change goes on where it stopped."""
    row = _newest(w, card_id)
    if row and row.paused_at is not None:
        w.c.execute(update(db.ripple).where(db.ripple.c.id == row.id).values(paused_at=None))
        w.event("ripple_resumed", viewer.actor, card_id=card_id)
        for p in _parts(w.c, row.id):
            if p.note and p.confirmed_at:
                _note(w, row, p, "kept")
        _advance(w, _rows(w.c, db.ripple.c.id == row.id)[0])


def turned_back(w, viewer: Viewer, card_id: str) -> bool:
    """The objection won. The earlier decisions are in force again, and whoever was told gets a correction."""
    l, k, r = db.link.c, db.card.c, db.ripple.c
    old = w.c.execute(select(db.card).where(k.id.in_(select(l.to_card).where(l.from_id == card_id, l.kind == "replaces")),
                                            k.status == "replaced")).all()
    others = set(w.c.scalars(select(l.to_card).join(db.card, k.id == l.from_id).where(
        l.to_card.in_([x.id for x in old]), l.kind == "replaces", l.from_id != card_id, k.in_force.is_(True)))) if old else set()
    joined, said = Joined(w.c, w.team.id), record.clash.answers(w.c, w.team.id)
    force = w.c.execute(select(k.id, k.subject_key, k.shared_at).where(k.team_id == w.team.id, k.in_force.is_(True), k.type == "decision",
                                                                       k.id != card_id)).all()
    # A newer decision on the same subject stays. Two opposite ones must never be in force.
    old = [x for x in old if x.id not in others and not any(
        f.subject_key in joined.group(None, x.subject_key) and not record._both_hold(said, x, f) for f in force)]
    if not old:
        return False
    for x in old:
        w.card(x.id, status="agreed", in_force=True)
        w.event("card_restored", viewer.actor, card_id=x.id, other_id=card_id)
    for x in old:  # a card that came while it was replaced may disagree with it
        record._announce_clashes(w, viewer, w.c.execute(select(db.card).where(k.id == x.id)).one())
    for before in _rows(w.c, r.team_id == w.team.id, r.card_id.in_([x.id for x in old]), r.state == "taken", r.told_at.is_(None), r.kind == "replaced"):
        # Nobody was told of that change, because this one took over from it. It counts again, so its plan opens again.
        w.c.execute(update(db.ripple).where(r.id == before.id).values(state="planned", done_at=None, opened_at=w.now))
        w.c.execute(update(db.ripple_part).where(db.ripple_part.c.ripple_id == before.id).values(
            note="", note_at=None, told_at=None, seen_at=None, confirmed_at=None, place=0, ended=""))
        w.event("ripple_opened", viewer.actor, card_id=before.card_id)
    row = _newest(w, card_id)
    if row is None:  # it changed before Atoll had ripples
        w.c.execute(insert(db.ripple).values(team_id=w.team.id, id=record.new_id(), card_id=card_id, kind="replaced",
                                             person_id=viewer.person_id, state="planned", opened_at=w.now))
        row = _newest(w, card_id)
    w.c.execute(update(db.ripple).where(r.id == row.id).values(state="back", paused_at=None, done_at=None, told_at=w.now))
    w.event("ripple_turned_back", viewer.actor, card_id=card_id)
    parts = _parts(w.c, row.id)
    for p in parts:
        q = db.ripple_part.c
        if p.told_at and p.ended != "gone":
            w.c.execute(update(db.ripple_part).where(q.id == p.id).values(confirmed_at=None, ended=""))
            _note(w, row, p, "back")
        else:
            w.c.execute(update(db.ripple_part).where(q.id == p.id).values(place=0, ended="" if p.ended != "gone" else "gone"))
    # Work that began on the new choice since then was never a part of this. It must hear of it, too.
    have = {(p.item_id, p.only_for) for p in parts if p.told_at}
    found = work_out(w.c, w.team.id, [card_id], None)
    fresh = [(x, None) for x in found.plan.items.values()]
    for person in _with_private(w.c, w.team.id):
        own = work_out(w.c, w.team.id, [card_id], None, person)
        fresh += [(x, person) for x in _extra(found, own, person)]
        found.rows.update(own.rows)
    for x, only_for in fresh:
        if x.group == "must" and not {(x.id, None), (x.id, only_for)} & have and not any(x.id == o.id for o in old):
            _note(w, row, _part(w, row, found, x, only_for, x.place), "back")
            have.add((x.id, only_for))
    _one_note(w, row.id)
    _advance(w, _rows(w.c, r.id == row.id)[0])
    return True


# Telling

def _part(w, row, found: Found, x: planner.Placed, only_for: str | None, place: int, group: str | None = None, after=None):
    """Adds one part of the plan, or brings it up to date."""
    q = db.ripple_part.c
    agent_id, person_id = _who(found, x.id)
    values = {"grp": group or x.group, "why": x.why, "via": x.via if x.via != "X" else None, "place": place,
              "after": json.dumps(list(x.after if after is None else after)), "circle": x.circle}
    same = w.c.scalar(select(q.id).where(q.ripple_id == row.id, q.item_id == x.id, q.only_for.is_(None) if only_for is None else q.only_for == only_for))
    if same:
        w.c.execute(update(db.ripple_part).where(q.id == same).values(**values))
    else:
        same = record.new_id()
        w.c.execute(insert(db.ripple_part).values(
            team_id=w.team.id, id=same, ripple_id=row.id, item_kind="work" if hasattr(found.rows[x.id], "text") else "card", item_id=x.id,
            agent_id=agent_id, person_id=person_id, only_for=only_for, note="", ended="", **values))
    return w.c.execute(select(db.ripple_part).where(q.id == same)).one()


def _store_plan(w, row, found: Found, include: set[str]) -> None:
    """Keeps the plan that the person saw. Place 0 means that nobody is told about it."""
    last, have, new = len(found.plan.order), {p.item_id for p in _parts(w.c, row.id) if p.only_for is None}, []
    for x in found.plan.items.values():
        if x.group == "must":
            _part(w, row, found, x, None, x.place)
        elif x.group == "check" and x.id in include:
            last += 1
            via = [x.via] if x.via in found.plan.order else []
            _part(w, row, found, x, None, last, "must", via)
        elif x.group == "check" and x.id in have:
            _part(w, row, found, x, None, 0)
        elif x.group == "check":
            agent_id, person_id = _who(found, x.id)
            new.append({"team_id": w.team.id, "id": record.new_id(), "ripple_id": row.id, "agent_id": agent_id, "person_id": person_id,
                        "item_kind": "work" if hasattr(found.rows[x.id], "text") else "card", "item_id": x.id, "only_for": None, "grp": x.group,
                        "why": x.why, "via": x.via if x.via != "X" else None, "place": 0, "after": json.dumps(list(x.after)), "circle": x.circle,
                        "note": "", "ended": ""})
    if new:  # hundreds of them in a large team
        w.c.execute(insert(db.ripple_part), new)
    untouched = sum(x.group == "none" for x in found.plan.items.values())
    w.c.execute(update(db.ripple).where(db.ripple.c.id == row.id).values(untouched=untouched))


def may_run(c: Connection, viewer: Viewer, row) -> bool:
    """The person who changed it, the decision's owner, or the team owner."""
    owner = c.scalar(select(db.card.c.owner_id).where(db.card.c.id == row.card_id))
    return viewer.agent_id is None and (viewer.person_id in (row.person_id, owner) or access.owns_team(c, viewer))


def _need(c: Connection, viewer: Viewer, ripple_id: str):
    r = db.ripple.c
    row = access._first(c, select(db.ripple).where(r.id == ripple_id, r.team_id == viewer.team_id), ripple_id)
    if row is None:
        raise access.missing()
    return row


def tell(store, viewer: Viewer, ripple_id: str, seen: str, include: list[str], key: str) -> None:
    """A person approved the plan that they saw. From here on AIs are told."""
    assert viewer.agent_id is None, "only a person can approve a plan"
    with record.change(store, viewer.team_id, viewer) as w:
        row = _need(w.c, viewer, ripple_id)
        if record._repeated(w, viewer.person_id, key, f"tell {ripple_id}", (seen, sorted(include))):
            return
        if not may_run(w.c, viewer, row):
            raise Refused(403, "not_yours", "Only the person who changed the decision, its owner or the team owner can tell the AIs.")
        if row.state != "planned":
            raise Refused(409, "closed", "The AIs were told already." if row.state != "taken" else "A newer change took over from this one.")
        if row.paused_at:
            raise Refused(409, "paused", "Someone objected to this decision. Settle that first.")
        changed = _changed(w.c, row)
        found = work_out(w.c, w.team.id, changed, _new(row))
        if _fingerprint(found) != seen:
            raise Refused(409, "changed", "The plan changed after you opened it. Here is how it stands now. Read it, then decide again.")
        if set(include) - {i for i, x in found.plan.items.items() if x.group == "check"}:
            raise Refused(409, "changed", "One of the items you added is not in this plan.")
        record._remember(w, viewer.person_id, key, f"tell {ripple_id}", ripple_id, (seen, sorted(include)))
        _store_plan(w, row, found, set(include))
        _add_private(w, row, found, changed)
        for p in _parts(w.c, row.id):  # it heard of the earlier change, and nothing links it to this one
            if p.note and not p.place:
                last = max([q.place for q in _parts(w.c, row.id) if q.only_for == p.only_for], default=0) + 1
                w.c.execute(update(db.ripple_part).where(db.ripple_part.c.id == p.id).values(place=last))
        w.c.execute(update(db.ripple).where(db.ripple.c.id == row.id).values(state="running", told_at=w.now))
        w.event("ripple_told", viewer.actor, card_id=row.card_id)
        w.follow.append(row.id)


def _new(row) -> str | None:
    return row.card_id if row.kind == "replaced" else None


def _note(w, row, p, note: str) -> None:
    """One note about one part. The same note is never sent twice."""
    q = db.ripple_part.c
    now = w.c.execute(select(db.ripple_part).where(q.id == p.id)).one()
    if now.note == note:
        return
    w.c.execute(update(db.ripple_part).where(q.id == p.id).values(note=note, note_at=w.now, seen_at=None, told_at=now.told_at or w.now))
    _event(w, row, p, "change_told", SERVER, note)


def _event(w, row, p, kind: str, actor, detail: str | None = None) -> None:
    w.event(kind, actor, p.only_for, **{f"{p.item_kind}_id": p.item_id}, other_id=row.card_id, agent_id=p.agent_id,
            person_id=p.person_id, detail=detail)


def _settled(p) -> bool:
    return bool(p.confirmed_at or p.ended)


def _advance(w, row) -> None:
    """Tells everyone whose turn it is. Safe to run again at any time: nobody is told the same thing twice."""
    if row.paused_at or row.state not in ("running", "back", "done"):
        return
    q, k = db.ripple_part.c, db.card.c
    parts = [p for p in _parts(w.c, row.id) if p.place or p.note]
    ids = [p.item_id for p in parts if p.item_kind == "card" and not _settled(p)]
    live = set(w.c.scalars(select(k.id).where(k.id.in_(ids), k.status.in_(record.LIVE))))
    for p in parts:
        if p.item_kind == "card" and not _settled(p) and p.item_id not in live:
            w.c.execute(update(db.ripple_part).where(q.id == p.id).values(ended="gone"))
            _event(w, row, p, "change_ended", SERVER, "gone")
    parts = [p for p in _parts(w.c, row.id) if p.place or p.note]
    if row.state != "back":
        for p in parts:
            # A team part may never wait for a private one, because waiting would show that it exists.
            waits = {x.item_id for x in parts if not _settled(x) and (x.only_for is None or x.only_for == p.only_for)}
            if not _settled(p):
                _note(w, row, p, "hold" if waits & set(json.loads(p.after)) else "go")
    if row.state != "done" and all(_settled(p) for p in parts if p.only_for is None):
        _close(w, row)


def step(store, ripple_id: str) -> str:
    """One step of the flow. Returns the state the ripple is in now."""
    r = db.ripple.c
    with db.reading(store.engine) as c:
        row = c.execute(select(db.ripple).where(r.id == ripple_id)).first()
    if row is None:
        return "gone"
    with record.change(store, row.team_id) as w:
        _advance(w, _rows(w.c, r.id == ripple_id)[0])
        return w.c.scalar(select(r.state).where(r.id == ripple_id))


# Answers

def _mine(c: Connection, viewer: Viewer, part_id: str):
    """A part and its ripple, as far as this viewer may see it."""
    q = db.ripple_part.c
    p = access._first(c, select(db.ripple_part).where(q.id == part_id, q.team_id == viewer.team_id,
                                                      or_(q.only_for.is_(None), q.only_for == viewer.person_id)), part_id)
    if p is None:
        raise access.missing()
    return p, _need(c, viewer, p.ripple_id)


def _keeper(c: Connection, p) -> tuple[str | None, str]:
    """Who answers for a part now: its AI, or else its person, or else the team owner."""
    a, q = db.agent.c, db.person.c
    left = c.scalar(select(q.left_at).where(q.id == p.person_id))
    agent = p.agent_id and not left and c.scalar(select(a.id).where(a.id == p.agent_id, a.stopped_at.is_(None)))
    owner = c.scalar(select(db.team.c.owner_id).where(db.team.c.id == p.team_id)) if left and not p.only_for else p.person_id
    return agent or None, owner


def _keepers(c: Connection, team_id: str):
    """The same answer as _keeper, for many parts of one team, with three questions in all. Only inside one reading."""
    a, q = db.agent.c, db.person.c
    left = set(c.scalars(select(q.id).where(q.team_id == team_id, q.left_at.is_not(None))))
    works = set(c.scalars(select(a.id).where(a.team_id == team_id, a.stopped_at.is_(None))))
    owner = c.scalar(select(db.team.c.owner_id).where(db.team.c.id == team_id))

    def keeper(p) -> tuple[str | None, str]:
        gone = p.person_id in left
        return p.agent_id if p.agent_id in works and not gone else None, owner if gone and not p.only_for else p.person_id
    return keeper


def confirm(store, viewer: Viewer, part_id: str, result: str = "changed") -> dict:
    """An AI, or the person who looks after a part without one, says that it caught up."""
    with record.change(store, viewer.team_id, viewer) as w:
        p, row = _mine(w.c, viewer, part_id)
        agent, person = _keeper(w.c, p)
        if viewer.agent_id and viewer.agent_id != agent or not viewer.agent_id and (agent or viewer.person_id != person):
            raise Refused(403, "not_yours", "This part belongs to someone else. Only they can confirm it.")
        if row.state == "taken":
            raise Refused(409, "taken", "That decision changed again. Call get_brief, or reload the page, for the newest note.")
        if p.ended or not p.note:
            raise Refused(409, "closed", "There is nothing to confirm here now.")
        if p.note == "stop":
            raise Refused(409, "paused", "This change is on hold. Do not act on it, and do not confirm it. You will hear when it goes on.")
        if not p.confirmed_at:
            if p.note == "hold":
                raise Refused(409, "wait", "Something before this must be fixed first. Wait until you are told to go.")
            q = db.ripple_part.c
            w.c.execute(update(db.ripple_part).where(q.id == p.id).values(confirmed_at=w.now, seen_at=p.seen_at or w.now))
            for card_id in _rely_on(w.c, row):
                _now_relies(w, p, card_id, viewer.actor)
            _event(w, row, p, "change_confirmed", viewer.actor, result)
            w.follow.append(row.id)
        return {"change": p.id, "confirmed": True}


def _rely_on(c: Connection, row) -> list[str]:
    """What caught-up work relies on now. After a dropped decision there is nothing to rely on."""
    l, k = db.link.c, db.card.c
    if row.state == "back" or c.scalar(select(k.status).where(k.id == row.card_id)) == "dropped":
        return list(c.scalars(select(k.id).join(db.link, l.to_card == k.id).where(l.from_id == row.card_id, l.kind == "replaces", k.in_force.is_(True))))
    return [row.card_id] if row.kind == "replaced" else []


def _now_relies(w, p, card_id: str, actor: tuple[str, str]) -> None:
    l = db.link.c
    if p.item_id == card_id:
        return
    if p.only_for and (p.item_kind == "work" or w.c.scalar(select(db.card.c.shared_at).where(db.card.c.id == p.item_id))):
        return  # everyone would see this link, and it comes from a private card. The way through that card stays
    there = w.c.execute(select(l.id, l.confirmed).where(l.from_id == p.item_id, l.to_card == card_id, l.kind == "relies_on")).first()
    if there and there.confirmed:
        return
    if there:
        w.c.execute(update(db.link).where(l.id == there.id).values(confirmed=True))
    else:
        record._link(w, p.item_kind, p.item_id, card_id, "relies_on")
    w.event("link_added", actor, p.only_for, **{f"{p.item_kind}_id": p.item_id, "other_id": card_id})


def go_on_without(store, viewer: Viewer, part_id: str) -> None:
    """A person stops waiting for a part that nobody confirms. It stays visible as not confirmed."""
    assert viewer.agent_id is None, "only a person can go on without a part"
    with record.change(store, viewer.team_id, viewer) as w:
        p, row = _mine(w.c, viewer, part_id)
        if not may_run(w.c, viewer, row) and viewer.person_id != _keeper(w.c, p)[1]:
            raise Refused(403, "not_yours", "Only the person who changed the decision, its owner, the team owner or the person "
                                            "this part belongs to can do that.")
        if _settled(p):
            return
        if row.state not in ("running", "back", "done") or not p.note:
            raise Refused(409, "closed", "The AIs were not told yet.")
        w.c.execute(update(db.ripple_part).where(db.ripple_part.c.id == p.id).values(ended="skipped"))
        _event(w, row, p, "change_ended", viewer.actor, "skipped")
        w.follow.append(row.id)


# What each AI and person is told

SAY = {"go": "Bring this work in line with the change now. Then call confirm_change with this ID.",
       "hold": "Wait before you change this. Something it relies on must be fixed first. You will be told to go.",
       "stop": "This change is on hold, because someone objected or it changed again. Stop acting on it, and wait for the next note.",
       "back": "Correction: the change was turned down and the earlier decision is in force again. Undo what you changed for it. "
               "Then call confirm_change with this ID.",
       "kept": "The objection was settled and the change stands. You confirmed it already, so there is nothing to do."}


def _notes(c: Connection, viewer: Viewer) -> list:
    """The parts this AI or person must still hear about, with their ripples."""
    q, r = db.ripple_part.c, db.ripple.c
    rows = c.execute(select(db.ripple_part).join(db.ripple, r.id == q.ripple_id).where(
        q.team_id == viewer.team_id, q.note != "", q.ended == "", r.state != "taken",
        q.agent_id == viewer.agent_id if viewer.agent_id else or_(q.person_id == viewer.person_id, access.owns_team(c, viewer)),
        or_(q.only_for.is_(None), q.only_for == viewer.person_id), or_(q.confirmed_at.is_(None), q.seen_at.is_(None))
    ).order_by(q.note_at)).all()
    want = (viewer.agent_id, viewer.person_id) if viewer.agent_id else (None, viewer.person_id)
    return [p for p in rows if _keeper(c, p) == want or viewer.agent_id and _keeper(c, p)[0] == viewer.agent_id]


def unseen(store, agent) -> bool:
    """For the hook: is there a note this AI has not fetched?"""
    q, r = db.ripple_part.c, db.ripple.c
    with db.reading(store.engine) as c:
        return bool(c.scalar(select(q.id).join(db.ripple, r.id == q.ripple_id).where(
            q.team_id == agent.team_id, q.agent_id == agent.id, q.note != "", q.ended == "", q.seen_at.is_(None), r.state != "taken").limit(1)))


def notes_for(store, viewer: Viewer) -> list[dict]:
    """An AI's own parts, and nothing about anyone else's. Fetching them is what "seen" means."""
    with db.reading(store.engine) as c:
        waiting = _notes(c, viewer)
        out = [_told(c, viewer, p) for p in waiting]
    fresh = {p.id: p.note for p in waiting if p.seen_at is None}
    if fresh:
        with record.change(store, viewer.team_id, viewer) as w:
            q = db.ripple_part.c
            for p in w.c.execute(select(db.ripple_part).where(q.id.in_(fresh))).all():
                if p.seen_at is None and p.note == fresh[p.id]:
                    w.c.execute(update(db.ripple_part).where(q.id == p.id).values(seen_at=w.now))
                    _event(w, _rows(w.c, db.ripple.c.id == p.ripple_id)[0], p, "change_seen", viewer.actor, p.note)
    return out


def _told(c: Connection, viewer: Viewer, p) -> dict:
    from .views import clash_view
    row = _rows(c, db.ripple.c.id == p.ripple_id)[0]
    ids = [row.card_id, *_changed(c, row)]
    cards = {x["id"]: x for x in record.show(c, viewer, c.execute(access.cards(viewer, db.card.c.id.in_([*ids, p.item_id]))).all())}
    new, old = cards.get(row.card_id), [clash_view(cards[i]) for i in ids if i in cards and i != row.card_id]
    item = c.execute(select(db.work.c.text).where(db.work.c.id == p.item_id)).scalar() if p.item_kind == "work" else \
        f"{cards[p.item_id]['subject']}: {cards[p.item_id]['value'] or cards[p.item_id]['text']}" if p.item_id in cards else ""
    if row.state == "back":
        now = [x for x in old if x["in_force"]]
    else:
        now = [clash_view(new) | {"text": new["text"], "reason": new["reason"]}] if new and row.kind == "replaced" else []
    out = {"change": p.id, "what_to_do": SAY[p.note], "your_part": item, "decision_now": now or "The old decision was dropped. No new one is in force.",
           "decision_before": [clash_view(new)] if row.state == "back" and new else old or ([clash_view(new)] if new else [])}
    if p.only_for:
        out["private"] = "This reached you through a private card of your person. Do not repeat it to others."
    return out


def outdated(c: Connection, viewer: Viewer, card_ids) -> list[str]:
    """A plain warning for each card that is no longer in force."""
    l, k, out = db.link.c, db.card.c, []
    if not card_ids:
        return out
    for x in c.execute(access.cards(viewer, k.id.in_(list(card_ids)[:50]), k.status.in_(("replaced", "dropped", "deleted")))).all():
        newer = c.execute(access.cards(viewer, k.id.in_(select(l.from_id).where(l.to_card == x.id, l.kind == "replaces")), k.in_force.is_(True))).first()
        out.append(f"“{x.subject}: {x.value}” was replaced by “{newer.subject}: {newer.value}” ({newer.id}). Rely on that one." if newer
                   else f"“{x.subject or 'A card you named'}” is no longer in force. Check with your person." )
    return out


# The page

def _reason(x_why: str, via: str | None) -> str:
    return {"direct": "It relies on the decision that changed.",
            "through": f"It relies on “{via}”, which must change too." if via else "It relies on something that must change too.",
            "suggested": "It may rely on this decision. Nobody confirmed the link.",
            "subject": "It is about the same subject.", "unknown": "Nobody recorded what it relies on.",
            "finished": "It is finished, but it was built on the old decision.",
            "told": "It was told about the earlier change."}.get(x_why, "")


def _status(p, row) -> str:
    if p.ended:
        return p.ended
    if p.note == "stop" or row.paused_at and p.note:
        return "on_hold"
    if p.confirmed_at:
        return "confirmed"
    if not p.note:
        return "not_told"
    return "seen" if p.seen_at else "told"


def _steps(items: list[dict], waits: dict[str, list[str]]) -> None:
    """Things in the same step can happen at the same time. A step waits only for what this person can see here."""
    steps = {}
    for x in sorted(items, key=lambda x: x["place"]):
        if x["group"] == "must":
            steps[x["id"]] = 1 + max((steps.get(i, 0) for i in waits.get(x["id"], ())), default=0)
        x["step"] = steps.get(x["id"], 0)


def _describe(c: Connection, viewer: Viewer, ids) -> dict:
    k, w = db.card.c, db.work.c
    ids = list(ids)
    names = {}
    for x in record._in_chunks(c, lambda some: access.cards(viewer, k.id.in_(some)), ids):
        names[x.id] = {"name": x.subject + (f": {x.value}" if x.value else "") if x.status != "deleted" else "A deleted card", "type": x.type}
    for x in record._in_chunks(c, lambda some: select(db.work).where(w.team_id == viewer.team_id, w.id.in_(some)), ids):
        names[x.id] = {"name": x.text, "type": "work"}
    return names


def _people(c: Connection, team_id: str) -> tuple[dict, dict]:
    a, p = db.agent.c, db.person.c
    return (dict(c.execute(select(a.id, a.name).where(a.team_id == team_id)).all()),
            dict(c.execute(select(p.id, p.name).where(p.team_id == team_id)).all()))


def _live(c: Connection, viewer: Viewer, changed: list[str], new: str | None) -> tuple[list[dict], int, str]:
    """A plan that was not approved yet, worked out now."""
    team = work_out(c, viewer.team_id, changed, new)
    own = work_out(c, viewer.team_id, changed, new, viewer.person_id)
    extra = _extra(team, own, viewer.person_id)
    team.rows.update(own.rows)
    closer = {x.id for x in extra}  # what this person knows of these is more exact
    all_ = [(x, False) for x in team.plan.items.values() if x.group != "none" and x.id not in closer] + [(x, True) for x in extra]
    names = _describe(c, viewer, {i for x, _ in all_ for i in (x.id, x.via, *x.after) if i})
    ais, people = _people(c, viewer.team_id)
    items = []
    for x, only_you in all_:
        agent, person = _who(team, x.id)
        items.append(names[x.id] | {
            "id": x.id, "part": None, "group": x.group, "why": _reason(x.why, names.get(x.via, {}).get("name")), "because": x.why,
            "place": x.place, "after": [names[i]["name"] for i in x.after if i in names], "circle": x.circle, "agent": ais.get(agent),
            "agent_id": agent, "person": people[person], "status": "planned", "only_you": only_you, "mine": person == viewer.person_id,
            "note": "", "can_confirm": False})
    _steps(items, {x.id: x.after for x, _ in all_})
    items.sort(key=lambda x: (x["group"] != "must", x["because"] == "unknown", x["place"], x["name"]))
    return items, sum(x.group == "none" for x in team.plan.items.values()), _fingerprint(team)


def preview(c: Connection, viewer: Viewer, card_id: str) -> dict:
    """What agreeing this proposal, or dropping this decision, would touch. Nothing is kept."""
    card = record.show_one(c, viewer, card_id)
    replacing = [x["id"] for x in card["would_replace"]]
    if card["in_force"]:
        changed, new = _before(c, viewer.team_id, [card_id]), None
    elif replacing:
        changed, new = _before(c, viewer.team_id, replacing), card_id
    else:
        return {"items": [], "untouched": 0, "changes": False}
    items, untouched, _ = _live(c, viewer, changed, new)
    return {"items": items, "untouched": untouched, "changes": True}


def listed(c: Connection, viewer: Viewer, most: int = 12, taken: bool = False) -> list[dict]:
    r, k = db.ripple.c, db.card.c
    rows = c.execute(select(db.ripple).where(r.team_id == viewer.team_id, r.state.in_((*OPEN, "done", "taken")) if taken else r.state != "taken")
                     .order_by(r.state.in_(OPEN).desc(), r.opened_at.desc()).limit(most)).all()
    ais, people = _people(c, viewer.team_id)
    keeper, out = _keepers(c, viewer.team_id), []
    for row in rows:
        changed, seen = _changed(c, row), ""
        cards = {x.id: x for x in c.execute(access.cards(viewer, k.id.in_([row.card_id, *changed])))}
        parts = [p for p in _parts(c, row.id) if p.only_for in (None, viewer.person_id)]
        parts = [p for p in parts if not (p.only_for and p.ended == "gone")]
        own = {p.item_id for p in parts if p.only_for}
        parts = [p for p in parts if p.only_for or p.item_id not in own]
        if row.state == "planned":
            items, untouched, seen = _live(c, viewer, changed, _new(row))
            told = {p.item_id: p for p in parts}
            for x in items:
                if p := told.pop(x["id"], None):
                    x["status"], x["note"], x["part"] = _status(p, row), p.note, p.id
            parts = list(told.values())
        else:
            items, untouched = [], row.untouched or 0
        names = _describe(c, viewer, {i for p in parts for i in (p.item_id, p.via, *json.loads(p.after)) if i})
        for p in parts:
            agent, person = (p.agent_id, p.person_id) if taken else keeper(p)  # the past keeps who was told then
            items.append(names.get(p.item_id, {"name": "A deleted card", "type": "card"}) | {
                "id": p.item_id, "part": p.id, "group": "must" if p.place or p.note else p.grp, "why": _reason(p.why, names.get(p.via, {}).get("name")),
                "because": p.why, "place": p.place, "after": [names[i]["name"] for i in json.loads(p.after) if i in names], "circle": bool(p.circle),
                "agent": ais.get(agent), "agent_id": agent, "person": people[person], "status": _status(p, row), "only_you": p.only_for is not None,
                "mine": person == viewer.person_id, "note": p.note, "told_at": p.told_at,
                "can_confirm": agent is None and person == viewer.person_id and p.note in ("go", "back") and not _settled(p) and not row.paused_at})
        if row.state != "planned":
            _steps(items, {p.item_id: json.loads(p.after) for p in parts})
        for x in items:
            x.setdefault("step", 1 if x["group"] == "must" else 0)
            x.setdefault("told_at", None)
        items.sort(key=lambda x: (x["group"] != "must", x["because"] == "unknown", x["place"], x["name"]))
        short = {i: {"id": i, "subject": x.subject, "value": x.value, "text": x.text, "in_force": x.in_force} for i, x in cards.items()}
        direct = set(c.scalars(select(db.link.c.to_card).where(db.link.c.from_id == row.card_id, db.link.c.kind == "replaces")))
        out.append({"id": row.id, "kind": row.kind, "state": row.state, "paused": row.paused_at is not None, "by": people[row.person_id],
                    "opened_at": row.opened_at, "done_at": row.done_at, "card": short.get(row.card_id),
                    "before": [short[i] for i in changed if i in short and i in direct], "items": items, "untouched": untouched,
                    "seen": seen, "may_run": may_run(c, viewer, row)})
    return out


# The flow. LangGraph remembers where each ripple is, so that a restart continues it. It keeps only the ripple's ID

_one = threading.Lock()


def _graph(store, saver):
    from typing import TypedDict

    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    class State(TypedDict):
        ripple: str
        state: str

    def approve(state: State) -> dict:
        interrupt("a person approves the plan")
        return {"state": _state(store, state["ripple"])}

    def tell_next(state: State) -> dict:
        return {"state": step(store, state["ripple"])}

    def confirmations(_state_: State) -> dict:
        interrupt("AIs confirm, for days if needed")
        return {}

    graph = StateGraph(State)
    graph.add_node("approve", approve)
    graph.add_node("tell_next", tell_next)
    graph.add_node("confirmations", confirmations)
    graph.add_edge(START, "approve")
    graph.add_conditional_edges("approve", lambda s: "approve" if s["state"] == "planned" else "tell_next", ["approve", "tell_next"])
    graph.add_conditional_edges("tell_next", lambda s: "confirmations" if s["state"] in ("running", "back") else END, ["confirmations", END])
    graph.add_edge("confirmations", "tell_next")
    return graph.compile(checkpointer=saver)


def _saver(store):
    from . import imports  # loaded late: imports.py needs record.py, which needs this file
    return imports._saver(store)


def _state(store, ripple_id: str) -> str:
    with db.reading(store.engine) as c:
        return c.scalar(select(db.ripple.c.state).where(db.ripple.c.id == ripple_id)) or "gone"


def warm() -> None:
    import langgraph.checkpoint.postgres
    import langgraph.checkpoint.sqlite
    import langgraph.graph  # noqa: F401


def follow(store, ripple_id: str) -> None:
    """Moves one ripple on. If the flow itself breaks, the step is still taken: the record never waits for it."""
    if getattr(store, "direct", False):  # only while demo_story.py writes its past, in a database without a file
        step(store, ripple_id)
        return
    try:
        from langgraph.types import Command
        with _one, _saver(store) as saver:
            with store.engine.connect() as c:
                if c.scalar(select(db.ripple.c.id).where(db.ripple.c.id == ripple_id)) is None:
                    return  # its team was deleted. removed() waits for this lock, so nothing is left behind
            graph = _graph(store, saver)
            settings = {"configurable": {"thread_id": "ripple-" + ripple_id}, "recursion_limit": 20}
            if graph.get_state(settings).created_at is None:
                graph.invoke({"ripple": ripple_id, "state": "planned"}, settings)
            if graph.get_state(settings).next:
                graph.invoke(Command(resume=True), settings)
            if not graph.get_state(settings).next:
                saver.delete_thread("ripple-" + ripple_id)
                step(store, ripple_id)  # a private part may still wait after the team is done
    except Exception as error:
        log.warning("The flow of a ripple stopped, so its step was taken directly: %s", type(error).__name__)
        step(store, ripple_id)


def resume(store) -> None:
    """After a restart: whatever was approved but not told is told now."""
    with db.reading(store.engine) as c:
        waiting = list(c.scalars(select(db.ripple.c.id).where(db.ripple.c.state.in_(("running", "back")))))
    for ripple_id in waiting:
        follow(store, ripple_id)


def removed(store, threads: list[str]) -> None:
    """The team is gone, so its checkpoints go, too."""
    if threads:
        with _one, _saver(store) as saver:
            for thread_id in threads:
                saver.delete_thread(thread_id)
