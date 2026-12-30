"""The past days, for the slider on the island. Built from the events that this viewer may read, and from nothing else.

Every item has steps: [time, what changed]. The page takes the last step at the slider's time. An item without a step
at that time was not there, or this viewer was not allowed to see it yet, and nothing says which of the two.
"""

import json
from types import SimpleNamespace

from sqlalchemy import func, or_, select

from . import access, db, handoff, pack, record, ripple, views
from .access import Viewer
from .record import Store

HOUR = 3_600_000
MOST = 20_000  # events that are read. With more, the replay starts later
SHOWN = 1500  # events in the lists
CHANGES = 100
GONE = {"gone": True}


class Steps:
    """What is known about each item, and when."""

    def __init__(self):
        self.of: dict[str, list] = {}

    def add(self, key: str, at: int, **what) -> None:
        self.of.setdefault(key, []).append([at, what])

    def since(self, start: int) -> dict[str, list]:
        """Everything before the start becomes one step."""
        out = {}
        for key, steps in self.of.items():
            steps.sort(key=lambda s: s[0])
            first, rest = {}, [s for s in steps if s[0] > start]
            for at, what in steps:
                if at <= start:
                    first |= what
            if first and not first.get("gone"):
                rest.insert(0, [start, first])
            if rest:
                out[key] = rest
        return out


def past(store: Store, viewer: Viewer, hours: int) -> dict:
    now, e = store.clock(), db.event.c
    with db.reading(store.engine) as c:
        rows = c.execute(select(db.event).where(access.visible_events(viewer), e.kind != "activity").order_by(e.seq.desc()).limit(MOST)).all()[::-1]
        # nobody sees what happened before they came, or while they were away
        came, away = rows[0].at if rows else now, False
        for r in rows:
            if r.person_id == viewer.person_id:
                away = away or r.kind == "person_left"
                if r.kind in ("team_created", "person_joined") or r.kind == "person_returned" and away:  # a new key alone is no absence
                    came, away = r.at, False
        start = max(now - hours * HOUR, came, rows[0].at if len(rows) == MOST else 0)
        shown = [r for r in rows if r.at >= start][-SHOWN:]
        if len(shown) == SHOWN:
            start = max(start, shown[0].at)  # nothing is left out in silence. With so many events it begins later
        newest = select(func.max(e.seq)).where(access.visible_events(viewer), e.kind == "activity", e.at <= start).group_by(e.actor_id)
        doing = c.execute(select(db.event).where(access.visible_events(viewer), e.kind == "activity", or_(e.at > start, e.seq.in_(newest)))
                          .order_by(e.seq.desc()).limit(MOST)).all()
        every = sorted([*rows, *doing], key=lambda r: r.seq)
        cards, seen_from = _cards(c, viewer, rows)
        team = c.execute(select(db.team).where(db.team.c.id == viewer.team_id)).one()
        links = _links(c, viewer, rows, seen_from)
        changes, parts = _changes(c, viewer, rows)
        out = {"cards": cards, "agents": _agents(c, viewer, every, now), "people": _people(c, viewer, rows, team.owner_id), "links": links,
               "clashes": _clashes(c, viewer, rows), "ripples": changes, "parts": parts, "imports": _imports(c, viewer, rows), "moves": _moves(c, viewer, rows)}
        return {"from": start, "to": now, "events": views._told(c, viewer, shown[::-1])} | {k: x.since(start) for k, x in out.items()}


def _cards(c, viewer: Viewer, rows) -> tuple[Steps, dict[str, int]]:
    k, out = db.card.c, Steps()
    # Deleted cards have no words left, so they are not in the past either.
    found = {r.id: r for r in c.execute(access.cards(viewer, k.status != "deleted").order_by(k.changed_at.desc()).limit(views.PAGE_CARDS * 3))}
    people = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all())
    about, o = {}, db.objection.c
    for r in rows:
        if r.card_id in found:
            about.setdefault(r.card_id, []).append(r)
    said = {}
    for x in c.execute(select(db.objection).where(o.team_id == viewer.team_id).order_by(o.created_at)):
        said.setdefault(x.card_id, []).append(x)
    seen_from = {}
    for card in record.show(c, viewer, list(found.values())):
        i, row = card["id"], found[card["id"]]
        mine, events = row.owner_id == viewer.person_id, about.get(row.id, [])
        seen_from[i] = begin = row.created_at if mine else row.shared_at
        first = {f: card[f] for f in ("id", "type", "subject", "value", "text", "proof", "owner", "subject_key", "reason", "source", "mine", "agent", "created_at", "settler", "agent_id")}
        turns = [r for r in events if r.kind in ("card_agreed", "card_replaced", "card_objected", "card_kept", "card_dropped", "card_restored")]
        status, force = ("proposed", False) if turns else (row.status, row.in_force)
        edits, reasons = [r.at for r in events if r.kind == "card_edited" and r.detail is None], [r.at for r in events if r.kind == "card_edited"]
        # the words of before are not kept anywhere, and the later ones were not true then
        then = first | ({"value": "", "text": "(its words were changed later)"} if edits else {}) | ({"reason": "", "proof": "", "source": ""} if reasons else {})
        out.add(i, begin, **then, version="", status=status, in_force=force, shared=False, shared_at=None, agreed_by=None, agreed_at=None, can_settle=False,
                objections=[], clashes=[], would_replace=[], may_rely_on=[], reworded=bool(edits))
        if row.shared_at:
            out.add(i, row.shared_at, shared=True, shared_at=row.shared_at)
        if edits:
            out.add(i, max(edits), reworded=False, value=first["value"], text=first["text"])
        if reasons:
            out.add(i, max(reasons), reason=first["reason"], proof=first["proof"], source=first["source"])
        for r in turns:
            if r.kind == "card_agreed":
                status, force = "agreed", True
                out.add(i, r.at, agreed_by=people.get(r.actor_id), agreed_at=r.at)
            elif r.kind == "card_restored":
                status, force = "agreed", True
            elif r.kind == "card_objected":
                status = "disputed"
            elif r.kind == "card_kept":
                status = "agreed" if force else "proposed"
            else:
                status, force = r.kind.removeprefix("card_"), False
            out.add(i, r.at, status=status, in_force=force)
        for at in sorted({t for x in said.get(i, ()) for t in (x.created_at, x.settled_at) if t}):
            out.add(i, at, objections=[{"by": people[x.person_id], "reason": x.reason, "at": x.created_at} for x in said[i]
                                       if x.created_at <= at and not (x.settled_at and x.settled_at <= at)])
    return out, seen_from


def _links(c, viewer: Viewer, rows, seen_from: dict[str, int]) -> Steps:
    """What relies on what, from the moment at which this viewer could see both ends."""
    l, w, out, told = db.link.c, db.work.c, Steps(), {}
    for r in rows:
        if r.kind == "link_added":
            told.setdefault((r.card_id or r.work_id, r.other_id), r.at)
    works = dict(c.execute(select(w.id, w.created_at).where(w.team_id == viewer.team_id)).all())
    for x in c.execute(select(db.link).where(l.team_id == viewer.team_id, l.kind == "relies_on", l.confirmed.is_(True))):
        ends = (seen_from if x.from_kind == "card" else works).get(x.from_id), seen_from.get(x.to_card)
        if None not in ends:
            out.add(x.id, max(*ends, told.get((x.from_id, x.to_card), 0)), **{"from": x.from_id, "to": x.to_card})
    return out


def _agents(c, viewer: Viewer, rows, now: int) -> Steps:
    out, w = Steps(), db.work.c
    base = {a["id"]: a for a in views.agents(c, viewer, now)}
    words = dict(c.execute(select(w.id, w.text).where(w.team_id == viewer.team_id)).all())
    for i, made in c.execute(select(db.agent.c.id, db.agent.c.created_at).where(db.agent.c.team_id == viewer.team_id)).all():
        if a := base.get(i):
            out.add(i, made, **{k: a[k] for k in ("id", "name", "tool", "owner", "mine")}, state="never", stopped=False, activity=None, activity_at=None,
                    last_at=None, connected_at=None, task=None, task_state=None, task_at=None, work=None, look=None, may_share=None, reconnect=False, paused=False)
    for r in rows:
        if r.actor_kind == "agent" and r.actor_id in out.of:
            what = {"last_at": r.at}
            if r.kind == "activity":
                what |= {"activity": r.detail, "activity_at": r.at}
            elif r.kind == "agent_connected":
                what["connected_at"] = r.at
            elif r.kind == "task_changed":
                what |= {"task": words.get(r.work_id), "task_state": r.detail, "task_at": r.at, "work": r.work_id}
            out.add(r.actor_id, r.at, **what)
        if r.agent_id in out.of and r.kind == "agent_stopped":
            out.add(r.agent_id, r.at, stopped=True)
        if r.agent_id in out.of and r.kind in ("agent_paused", "agent_goes_on"):
            out.add(r.agent_id, r.at, paused=r.kind == "agent_paused", paused_at=r.at)
        if r.agent_id in out.of and r.kind == "look_changed":
            out.add(r.agent_id, r.at, look=r.detail)
    return out


def _people(c, viewer: Viewer, rows, owner: str) -> Steps:
    out, p = Steps(), db.person.c
    for x in c.execute(select(db.person).where(p.team_id == viewer.team_id)):
        out.add(x.id, x.joined_at, id=x.id, name=x.name, owner=x.id == owner, left=False, look=None)
    for r in rows:
        if r.kind in ("person_left", "person_returned") and r.person_id in out.of:
            out.add(r.person_id, r.at, left=r.kind == "person_left")
        if r.kind == "look_changed" and not r.agent_id and r.actor_id in out.of:
            out.add(r.actor_id, r.at, look=r.detail)
    return out


def _clashes(c, viewer: Viewer, rows) -> Steps:
    k, out, on = db.card.c, Steps(), {}
    kinds = ("clash", "clash_confirmed", "clash_denied", "subjects_kept_apart", "join_undone", "clash_over")
    about = [r for r in rows if r.card_id and r.kind in kinds]
    keys = set(c.scalars(select(k.id).where(access.visible_cards(viewer), k.id.in_({i for r in about for i in (r.card_id, r.other_id)}))))

    def turn(pair, at: int, yes: bool) -> None:
        if len(pair) == 2 and pair <= keys and on.get(pair, False) != yes:
            on[pair] = yes
            a, b = sorted(pair)
            out.add(a + b, at, card_id=a, other_id=b, gone=not yes)

    for r in about:
        turn(frozenset((r.card_id, r.other_id)), r.at, r.kind in ("clash", "clash_confirmed"))
    return out


def _changes(c, viewer: Viewer, rows) -> tuple[Steps, Steps]:
    """Changed decisions and everybody who had to hear of them. Each part keeps its own steps."""
    changes, parts, r_ = Steps(), Steps(), db.ripple.c
    whole = ripple.listed(c, viewer, CHANGES, taken=True)
    own = {x.id: x for x in c.execute(select(db.ripple).where(r_.team_id == viewer.team_id, r_.id.in_([x["id"] for x in whole])))}
    by_card, items, state = {}, {}, {}
    for x in sorted(whole, key=lambda x: x["opened_at"]):
        i, row = x["id"], own[x["id"]]
        by_card.setdefault(row.card_id, []).append(x)
        changes.add(i, x["opened_at"], id=i, kind=x["kind"], state="planned", paused=False, by=x["by"], opened_at=x["opened_at"], done_at=None, card=x["card"], before=x["before"],
                    untouched=0, seen="", may_run=False, gone=False)
        # another change took over from it, and later its plan opened again. The row knows only the newest opening
        times = {y.opened_at for y in own.values() if y.card_id == row.card_id}
        for r in rows:
            if r.kind == "ripple_opened" and r.card_id == row.card_id and r.at not in times and r.at < x["opened_at"]:
                changes.add(i, r.at, id=i, kind=x["kind"], state="planned", paused=False, by=x["by"], opened_at=r.at, done_at=None, card=x["card"], before=x["before"], untouched=0, seen="",
                            may_run=False, gone=False)
                over = next((y.at for y in rows if y.kind in ("card_replaced", "card_dropped") and y.card_id == row.card_id and y.at > r.at), None)
                if over and over < x["opened_at"]:
                    changes.add(i, over, **GONE)
        if row.state == "taken" and row.done_at:
            changes.add(i, row.done_at, **GONE)
        items[i] = {(p["id"], p["only_you"]): p for p in x["items"] if p.get("part") and p["group"] == "must"}
        state[i] = SimpleNamespace(paused_at=None)

    def step(at: int, i: str, key, **what) -> None:
        p = items[i].get(key)
        if p is None:
            return
        if "now" not in p:
            p["now"] = SimpleNamespace(note="", seen_at=None, confirmed_at=None, ended="", told_at=None)
            parts.add(p["part"], at, **{k: v for k, v in p.items() if k != "now"} | {"ripple": i, "can_confirm": False, "note": ""})
        for name, value in what.items():
            setattr(p["now"], name, value)
        parts.add(p["part"], at, status=ripple._status(p["now"], state[i]), told_at=p["now"].told_at)

    for r in rows:
        change = r.other_id if r.kind.startswith("change_") else r.card_id if r.kind.startswith("ripple_") else None
        if change not in by_card:
            continue
        i = ([x for x in by_card[change] if x["opened_at"] <= r.at] or by_card[change][:1])[-1]["id"]
        key = (r.card_id or r.work_id, r.only_for is not None)
        if r.kind == "change_told":
            p = items[i].get(key)
            step(r.at, i, key, note=r.detail, seen_at=None, told_at=p and "now" in p and p["now"].told_at or r.at)
        elif r.kind == "change_seen":
            step(r.at, i, key, seen_at=r.at)
        elif r.kind == "change_confirmed":
            step(r.at, i, key, confirmed_at=r.at)
        elif r.kind == "change_ended":
            step(r.at, i, key, ended=r.detail)
        elif r.kind in ("ripple_paused", "ripple_resumed"):
            state[i].paused_at = r.at if r.kind == "ripple_paused" else None
            changes.add(i, r.at, paused=r.kind == "ripple_paused")
            for key, p in items[i].items():
                if "now" in p:
                    step(r.at, i, key)
        elif r.kind == "ripple_told":
            changes.add(i, r.at, state="running")
            for key in items[i]:
                step(r.at, i, key)
        elif r.kind == "ripple_turned_back":
            state[i].paused_at = None
            changes.add(i, r.at, state="back", paused=False, done_at=None)
            for key, p in items[i].items():
                if "now" in p and p["now"].told_at and p["now"].ended != "gone":
                    step(r.at, i, key, confirmed_at=None, ended="")
        elif r.kind == "ripple_done":
            changes.add(i, r.at, state="done", done_at=r.at)
    return changes, parts


def _mine(viewer: Viewer, rows, kinds: dict[str, str]) -> dict[str, dict]:
    """The times of one's own imports or moves. These events have one reader, their owner."""
    out = {}
    for r in rows:
        if r.kind in kinds and r.other_id and r.only_for == viewer.person_id:
            out.setdefault(r.other_id, {})[kinds[r.kind]] = r
    return {i: x for i, x in out.items() if "began" in x}


def _imports(c, viewer: Viewer, rows) -> Steps:
    out, times = Steps(), _mine(viewer, rows, {"import_started": "began", "import_read": "read", "import_failed": "failed", "import_finished": "left"})
    j = db.import_job.c
    jobs = {x.id: x for x in c.execute(select(db.import_job).where(j.team_id == viewer.team_id, j.owner_id == viewer.person_id, j.id.in_(times)))}
    for i, t in times.items():
        job, began = jobs.get(i), t["began"].at
        out.add(i, began, id=i, kind=job.kind if job else "", name=job.name if job else "An import", state="reading", parts=job.parts if job else 1, read=0, waiting=0, kept=0,
                started_at=began, left_at=None, groups={}, past=True)
        if "read" in t:
            groups = dict(zip(("likely", "open", "maybe"), (int(n) for n in (t["read"].detail or "").split())))
            out.add(i, t["read"].at, state="review", waiting=sum(groups.values()), groups=groups)
        if "failed" in t:
            out.add(i, t["failed"].at, state="failed")
        left = t["left"].at if "left" in t else t["failed"].at + handoff.DAY if "failed" in t else job.finished_at if job else began + handoff.DAY
        if left:
            out.add(i, left, state="stopped" if job and job.state == "stopped" else "done", left_at=left, waiting=0, groups={}, kept=job.kept if job else 0)
    return out


def _moves(c, viewer: Viewer, rows) -> Steps:
    out, h = Steps(), db.handoff.c
    times = _mine(viewer, rows, {"handoff_made": "began", "handoff_started": "taken", "handoff_done": "done", "handoff_ended": "left"})
    kept = {x.id: x for x in c.execute(select(db.handoff).where(h.team_id == viewer.team_id, h.owner_id == viewer.person_id, h.id.in_(times)))}
    names = dict(c.execute(select(db.agent.c.id, db.agent.c.name).where(db.agent.c.team_id == viewer.team_id)).all())
    for i, t in times.items():
        row, began = kept.get(i), t["began"].at
        out.add(i, began, id=i, goal=row.goal if row else "", state="open", round=1, agent=None, agent_id=None, made_at=began, questions=0, score=0, passed=False,
                merge=bool(row and json.loads(row.cards).get("merged")), done_at=None, left_at=None, past=True)
        if "taken" in t:
            who = t["taken"].actor_id
            out.add(i, t["taken"].at, state="running", agent=names.get(who), agent_id=who)
        if "done" in t:
            score, asked = (int(n) for n in (t["done"].detail or "0 of 0").split(" of "))
            out.add(i, t["done"].at, state="done", score=score, questions=asked, passed=score >= pack.PASS * asked, done_at=t["done"].at)
        left = t["left"].at if "left" in t else began + 7 * handoff.DAY  # its words go after 7 days
        out.add(i, left, state="ended", left_at=left)
    return out
