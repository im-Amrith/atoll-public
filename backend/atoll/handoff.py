"""Moving a chat to a new one: the starter pack, the quiz and its rounds.

It belongs to one person and their own AIs. Answers are marked and thrown away: only right or wrong is kept. The goal and
the next step are the only words saved here, and they go when it ends or after 7 days. Nothing here agrees a decision.
"""

import json

from sqlalchemy import delete, func, insert, or_, select, update

from . import access, db, helper, hosted, pack
from .access import Refused, Viewer, digest
from .joins import Joined
from .record import Store, change, new_id, once, show, tidy
from .redact import redact

DAY = 86_400_000
ROUNDS = 3


def make(store: Store, viewer: Viewer, goal: str, next_step: str, card_ids: list[str], key: str, open_: list[tuple[str, str]] = (), summary: str = "",
         merged: bool = False, chats: list[str] = ()) -> dict:
    """The code is shown once. Only its hash is saved. chats: kept imports in which the new AI may look something up."""
    from .keys import _new
    goal, next_step, code = tidy("goal", goal, 300), tidy("next step", next_step, 300), _new("m")
    summary = tidy("summary", summary, 2000)
    if not goal or not next_step:
        raise Refused(422, "empty", "Write the goal and the next step first.")
    ids = list(dict.fromkeys(card_ids))
    if not ids and not open_:
        raise Refused(422, "empty", "Choose at least one card.")
    with change(store, viewer.team_id, viewer) as w:
        for card_id in dict.fromkeys([*ids, *(i for pair in open_ for i in pair)]):
            access.find_card(w.c, viewer, card_id)
        chats = list(dict.fromkeys(chats))
        if len(_kept_chats(w.c, viewer, chats)) != len(chats):
            raise access.missing()
        made = new_id()
        once(w, viewer.person_id, key, "handoff", made)
        w.c.execute(insert(db.handoff).values(team_id=viewer.team_id, id=made, owner_id=viewer.person_id, code_hash=digest(code), goal=goal,
                                              next_step=next_step, cards=json.dumps({"cards": ids, "open": [list(x) for x in open_], "merged": merged, "chats": chats}), state="open", round=1, questions=0, created_at=w.now, summary=summary))
        w.event("handoff_made", viewer.actor, only_for=viewer.person_id, other_id=made)
    return {"id": made, "code": code}


def _mine(c, viewer: Viewer, handoff_id: str):
    h = db.handoff.c
    row = None if "\0" in handoff_id else c.execute(select(db.handoff).where(
        h.id == handoff_id, h.team_id == viewer.team_id, h.owner_id == viewer.person_id,
        h.agent_id == viewer.agent_id if viewer.agent_id else h.id == handoff_id)).first()
    if row is None:
        raise access.missing()
    return row


def _pack(c, viewer: Viewer, row) -> pack.Pack:
    """From the cards as they are now, so that a change in the middle is not missed."""
    k, kept = db.card.c, json.loads(row.cards)
    ids, pairs = list(kept.get("cards", [])), kept.get("open", [])
    rows = {r.id: r for r in c.execute(access.cards(viewer, k.id.in_({*ids, *(i for x in pairs for i in x)}), k.status != "deleted"))}
    still_open = []
    for a, b in pairs:
        force = [i for i in (a, b) if i in rows and rows[i].in_force]
        if a in rows and b in rows and not force:
            still_open.append((rows[a], rows[b]))
        else:  # the team decided it meanwhile, or one of the two is gone
            ids += force or [i for i in (a, b) if i in rows]
    ids = list(dict.fromkeys(ids))
    instead = {}
    for card in show(c, viewer, [rows[i] for i in ids if i in rows]):
        force = next((x["other"]["id"] for x in card["clashes"] if x["other"]["in_force"]), None)
        if force and not card["in_force"]:
            instead[card["id"]] = force
    gone = {i for i in ids if i in rows and rows[i].status in ("dropped", "replaced")}
    instead |= _after(c, viewer, gone)
    force = {r.id: r for r in c.execute(access.cards(viewer, k.id.in_(instead.values())))} if instead else {}
    instead = {a: b for a, b in instead.items() if b in force}
    made = pack.build(row.goal, row.next_step, [rows[i] for i in ids if i in rows and (i not in gone or i in instead)], {a: force[b] for a, b in instead.items()}, still_open)
    made.ended = [rows[i] for i in ids if i in gone and i not in instead]
    chats = _kept_chats(c, viewer, kept.get("chats", []))
    made.lookup = bool(chats)
    if chats:  # decisions that came from the same chat, were not chosen for the pack, and changed since
        rest = {r.id: r for r in c.execute(access.cards(viewer, k.owner_id == viewer.person_id, k.id.not_in(ids), k.status.in_(("dropped", "replaced")))
                                           .order_by(k.changed_at.desc()).limit(200)) if len(r.proof) >= 12}
        text = _old_chat(c, viewer, row) if rest else ""
        rest = {i: r for i, r in rest.items() if r.proof in text}
        now = _after(c, viewer, set(rest))
        there = {r.id: r for r in c.execute(access.cards(viewer, k.id.in_(now.values())))} if now else {}
        made.old += [(rest[a], there[b]) for a, b in now.items() if b in there]
        made.ended += [r for i, r in rest.items() if i not in now]
    made.summary = row.summary
    return made


def _after(c, viewer: Viewer, gone: set[str]) -> dict[str, str]:
    """For each card that was replaced: the decision that holds in its place now, however often it was replaced."""
    l, k, out, at = db.link.c, db.card.c, {}, {i: i for i in gone}
    for _ in range(50):  # far more replacements than any team makes, and never an endless circle
        if not at:
            break
        new = {}
        for x in c.execute(select(l.to_card, k.id, k.in_force, k.status).join(db.card, k.id == l.from_id).where(
                access.visible_cards(viewer), l.kind == "replaces", l.to_card.in_(set(at.values())), k.agreed_at.is_not(None))):
            for start in [a for a, b in at.items() if b == x.to_card]:
                if x.in_force:
                    out[start] = x.id
                elif x.status == "replaced":
                    new[start] = x.id
        at = {a: b for a, b in new.items() if a not in out}
    return out


def _right(c, handoff_id: str) -> dict[str, int]:
    """Which questions were answered, and in which round."""
    a = db.handoff_answer.c
    return dict(c.execute(select(a.item, a.round).where(a.handoff_id == handoff_id)).all())


def _status(c, viewer: Viewer, row, wrong: tuple = ()) -> dict:
    made = _pack(c, viewer, row)
    asked, right = pack.questions(made), _right(c, row.id)
    score, done = sum(q.card_id in right for q in asked), row.state in ("done", "ended")
    left = [q for q in asked if q.card_id not in right]
    return {"handoff": row.id, "round": row.round, "score": f"{score} of {len(asked)}", "done": done, "passed": score >= pack.PASS * len(asked),
            "note": pack.NOTE, "read_again": [f"{q.words} {q.answer}" for q in left if q.card_id in wrong],
            "questions": [] if done else [{"id": q.card_id, "question": q.words} for q in left]}


def _tell(store: Store, viewer: Viewer) -> None:
    """A round adds no event to the log, so the open page has to be told here."""
    store.live.tell(viewer.team_id, [viewer.person_id])


def take(store: Store, viewer: Viewer, code: str, known: str | None = None) -> dict:
    """An AI of the same person starts in the new chat. The first AI that comes keeps it.
    known: its ID instead of a code, for the made-up AIs of the demo."""
    h = db.handoff.c
    free = or_(h.agent_id.is_(None), h.agent_id == viewer.agent_id)
    if known:  # a chat whose AI was disconnected goes to the next one
        free = or_(free, h.agent_id.in_(select(db.agent.c.id).where(db.agent.c.team_id == viewer.team_id, db.agent.c.stopped_at.is_not(None))))
    with change(store, viewer.team_id, viewer) as w:
        c = w.c
        row = c.execute(select(db.handoff).where(h.id == known if known else h.code_hash == digest(code.strip()), h.team_id == viewer.team_id, h.owner_id == viewer.person_id,
                                                 h.created_at > store.clock() - DAY, free,
                                                 h.state.in_(("open", "running")))).first()
        if row is None or not c.execute(update(db.handoff).where(h.id == row.id, free)
                                        .values(agent_id=viewer.agent_id, state="running")).rowcount:
            raise Refused(404, "bad_code", "This code does not work. It may be used, older than a day, or from somebody else. "
                                           "Your person can make a new starter pack in Atoll.")
        if row.agent_id is None:  # for the replay: from here on this AI is on the boat
            w.event("handoff_started", viewer.actor, only_for=viewer.person_id, other_id=row.id)
        out = {"pack": pack.words(_pack(c, viewer, row)), **_status(c, viewer, row),
               "next": "Read the pack. Then call answer_quiz with this handoff, this round and your answers by question ID, from what you now know."}
    _tell(store, viewer)
    return out


def _kept_chats(c, viewer: Viewer, job_ids: list[str]) -> list[str]:
    """Those of this person's own imports whose text they still keep."""
    j = db.import_job.c
    return list(c.scalars(select(j.id).where(j.id.in_(job_ids), j.team_id == viewer.team_id, j.owner_id == viewer.person_id,
                                             j.keep.is_(True), j.state == "done").order_by(j.created_at, j.id))) if job_ids else []


def _old_chat(c, viewer: Viewer, row) -> str:
    """The text of the old chat, if its owner let this move look in it, and only while they keep it."""
    p = db.import_part.c
    return "\n".join(x for job in _kept_chats(c, viewer, json.loads(row.cards).get("chats", []))
                     for x in c.scalars(select(p.text).where(p.job_id == job, p.team_id == viewer.team_id).order_by(p.number)))


def look_up(store: Store, viewer: Viewer, handoff_id: str, question: str) -> dict:
    """The new AI asks for something that is not in its pack. It gets the old chat's own words, or hears that it is not there."""
    question = tidy("question", question, 600)
    if not question:
        raise Refused(422, "empty", "Ask a question first.")
    with db.reading(store.engine) as c:
        row = _mine(c, viewer, handoff_id)
        if row.state not in ("running", "done") or row.created_at < store.clock() - 7 * DAY:
            raise Refused(409, "over", "This move has ended. Its chat can no longer be looked up.")
        text, changed = redact(_old_chat(c, viewer, row)), pack.changes(_pack(c, viewer, row))
    if not text:
        raise Refused(404, "no_text", "The old chat's text is not kept in Atoll, so it cannot be looked up. Ask your person.")
    quotes, how = None, "words"
    if helper.own_text(store, viewer):
        try:
            quotes, how = hosted.look(helper.of(store).asker(viewer), text, question), hosted.COMPANY
        except hosted.Failed:
            pass
    if quotes is None:
        quotes = pack.search(text, question)
    with db.reading(store.engine) as c:  # the owner may have deleted the text or ended the move while the model was reading
        row = _mine(c, viewer, handoff_id)
        if row.state not in ("running", "done") or redact(_old_chat(c, viewer, row)) != text:
            raise Refused(404, "no_text", "The old chat's text was deleted or changed a moment ago. Ask your person.")
    return {"found": bool(quotes), "quotes": [redact(x) for x in quotes], "changed_since": changed, "note": pack.NOTE,
            "message": ("These are the old chat's own words. " + ("They only share words with your question, so check that they answer it. " if how == "words" else "")
                        if quotes else "Not found in the old chat. Do not guess. Ask your person. ")
            + ("The team changed some things since then: see changed_since. It comes before the old words." if changed else "")}


def answer(store: Store, viewer: Viewer, handoff_id: str, number: int, answers: dict[str, str]) -> dict:
    with db.reading(store.engine) as c:
        row = _mine(c, viewer, handoff_id)
        if number < row.round:  # the same answers again
            return _status(c, viewer, row, tuple(q.card_id for q in pack.questions(_pack(c, viewer, row))))
        if number > row.round or row.state in ("done", "ended"):
            raise Refused(409, "over", "This round is not open. Nothing was changed.")
        have = _right(c, row.id)
        asked = [q for q in pack.questions(_pack(c, viewer, row)) if q.card_id not in have]
    said = {q.card_id: answers.get(q.card_id, "")[:1000] for q in asked}
    marks = {q.card_id: pack.mark(q.answer, said[q.card_id]) for q in asked}
    unclear = [q for q in asked if marks[q.card_id] == "unclear"]
    if unclear and helper.own_text(store, viewer):
        try:
            for i in hosted.same_answers(helper.of(store).asker(viewer), [(q.words, q.answer, said[q.card_id]) for q in unclear]):
                marks[unclear[i].card_id] = "right"
        except hosted.Failed:
            pass  # unclear counts as wrong
    h = db.handoff.c
    with change(store, viewer.team_id, viewer) as w:
        row = _mine(w.c, viewer, handoff_id)
        if row.round == number and row.state in ("open", "running"):
            right = [i for i, x in marks.items() if x == "right"]
            if right:
                w.c.execute(insert(db.handoff_answer), [dict(team_id=viewer.team_id, id=new_id(), handoff_id=row.id, item=i, round=number) for i in right])
            total = len(asked) + len(have)
            over = len(right) == len(asked) or number == ROUNDS
            w.c.execute(update(db.handoff).where(h.id == row.id).values(round=number + 1, questions=total, state="done" if over else "running"))
            if over:
                w.event("handoff_done", viewer.actor, only_for=viewer.person_id, other_id=row.id, detail=f"{len(have) + len(right)} of {total}")
            row = _mine(w.c, viewer, handoff_id)
        out = _status(w.c, viewer, row, tuple(i for i, x in marks.items() if x != "right"))
    _tell(store, viewer)
    return out


def listed(store: Store, viewer: Viewer) -> list[dict]:
    sweep(store)
    h, out = db.handoff.c, []
    with db.reading(store.engine) as c:
        names = dict(c.execute(select(db.agent.c.id, db.agent.c.name).where(db.agent.c.team_id == viewer.team_id)).all())
        for row in c.execute(select(db.handoff).where(h.team_id == viewer.team_id, h.owner_id == viewer.person_id, h.state != "ended")
                             .order_by(h.created_at.desc()).limit(10)).all():
            made, right = _pack(c, viewer, row), _right(c, row.id)
            asked = pack.questions(made)
            out.append({"id": row.id, "goal": row.goal, "state": row.state, "round": row.round, "agent": names.get(row.agent_id), "agent_id": row.agent_id,
                        "merge": bool(json.loads(row.cards).get("merged")), "score": sum(q.card_id in right for q in asked),
                        "passed": row.state == "done" and sum(q.card_id in right for q in asked) >= pack.PASS * len(asked), "made_at": row.created_at,
                        "pack": pack.words(made), "private": any(x.shared_at is None for x in made.cards), "questions": len(asked),
                        "scores": [sum(n <= r for n in right.values()) for r in range(1, row.round)],
                        "missing": [{"id": q.card_id, "question": q.words} for q in asked if q.card_id not in right]})
    return out


def side_by_side(store: Store, viewer: Viewer, first: list[str], second: list[str]) -> list[dict]:
    """Two sets of cards that this person can see. It only shows. Nothing is saved, and no card changes."""
    with db.reading(store.engine) as c:
        joined, rows = Joined(c, viewer.team_id), {}
        for card_id in dict.fromkeys([*first, *second]):
            rows[card_id] = access.find_card(c, viewer, card_id)
        same = lambda a, b: bool(a.subject_key) and b.subject_key in joined.group(viewer.person_id, a.subject_key)
        short = lambda r: r and {"id": r.id, "subject": r.subject, "value": r.value, "text": r.text, "in_force": r.in_force}
        return [{"kind": kind, "first": short(a), "second": short(b)} for kind, a, b in
                pack.merge([rows[i] for i in dict.fromkeys(first)], [rows[i] for i in dict.fromkeys(second)], same)]


def end(store: Store, viewer: Viewer, handoff_id: str) -> None:
    """Its words go now."""
    with change(store, viewer.team_id, viewer) as w:
        row = _mine(w.c, viewer, handoff_id)
        if row.state != "ended":
            w.c.execute(update(db.handoff).where(db.handoff.c.id == row.id).values(state="ended", goal="", next_step="", summary="", cards="{}"))
            w.event("handoff_ended", viewer.actor, only_for=viewer.person_id, other_id=row.id)


def sweep(store: Store) -> None:
    h, a, old = db.handoff.c, db.handoff_answer.c, store.clock() - 7 * DAY
    with store.engine.connect() as c:
        if not c.scalar(select(func.count()).select_from(db.handoff).where(h.created_at < old)):
            return
    with db.writing(store.engine) as c:
        c.execute(delete(db.handoff_answer).where(a.handoff_id.in_(select(h.id).where(h.created_at < old))))
        c.execute(delete(db.handoff).where(h.created_at < old))
