"""What the ships on the island stand for: one person's own imports, and chats they move to a new AI.

Only their owner gets this list. Everybody else gets the same empty harbour as when there is nothing.
"""

from sqlalchemy import and_, func, or_, select

from . import access, db, handoff, imports
from .access import Viewer
from .record import Store

DAY = 86_400_000
SAILS = 60_000  # a ship that left is still listed for this long, so that the page can show it leaving


def listed(store: Store, viewer: Viewer) -> dict:
    now, j, f, e = store.clock(), db.import_job.c, db.import_find.c, db.event.c
    imports.sweep(store)
    moves = handoff.listed(store, viewer)
    with db.reading(store.engine) as c:
        jobs = c.execute(select(db.import_job).where(
            j.team_id == viewer.team_id, j.owner_id == viewer.person_id,
            or_(j.state.in_(("cleaning", "reading", "review")), j.finished_at > now - SAILS,
                and_(j.state == "failed", j.finished_at.is_(None), j.created_at > now - DAY)))
            .order_by(j.created_at).limit(20)).all()
        views, groups = imports._views(c, jobs), {}
        # the same three groups as on the review page
        for job_id, maybe, type_, n in c.execute(select(f.job_id, f.maybe, f.type, func.count()).where(
                f.job_id.in_([x.id for x in jobs]), f.state == "waiting").group_by(f.job_id, f.maybe, f.type)):
            name = "maybe" if maybe else "likely" if type_ == "decision" else "open"
            groups.setdefault(job_id, dict.fromkeys(("likely", "open", "maybe"), 0))[name] += n
        # when a move was over, from the log that only its owner may read
        when = {}
        for r in c.execute(select(e.other_id, e.kind, e.at).where(access.visible_events(viewer), e.only_for == viewer.person_id,
                                                                  e.kind.in_(("handoff_done", "handoff_ended")), e.at > now - 8 * DAY)):
            when.setdefault(r.other_id, {})[r.kind] = r.at
        h = db.handoff.c
        gone = [r for r in c.execute(select(h.id, h.agent_id, h.created_at).where(h.team_id == viewer.team_id, h.owner_id == viewer.person_id, h.state == "ended"))
                if when.get(r.id, {}).get("handoff_ended", 0) > now - SAILS]
    keep = ("id", "goal", "state", "round", "agent", "agent_id", "made_at", "questions", "score", "passed", "merge")
    return {"imports": [{"id": x["id"], "kind": x["kind"], "name": x["name"], "state": x["state"], "parts": x["parts"], "read": x["read"],
                         "waiting": x["waiting"], "kept": x["kept"], "started_at": x["created_at"], "left_at": x["finished_at"],
                         "groups": groups.get(x["id"], {})} for x in views],
            "moves": [{k: m[k] for k in keep} | {"done_at": when.get(m["id"], {}).get("handoff_done"), "left_at": None} for m in reversed(moves)]
            + [{"id": r.id, "goal": "", "state": "ended", "round": 0, "agent": None, "agent_id": r.agent_id, "made_at": r.created_at, "questions": 0, "score": 0,
                "passed": False, "merge": False, "done_at": when[r.id].get("handoff_done"), "left_at": when[r.id]["handoff_ended"]} for r in gone]}
