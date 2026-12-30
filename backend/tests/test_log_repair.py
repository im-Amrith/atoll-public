"""Logs that an older version wrote about a deleted card are read correctly, and nothing else gets through."""

from sqlalchemy import select, update

from atoll import db, record


def test_a_log_from_before_the_fix_is_whole_and_a_changed_one_is_not(team, monkeypatch):
    asha = team.asha
    old = asha.card("Night shift", "Two people")
    asha.agree(old)
    asha.card("Desk plan", "Two desks", relies_on=[old["id"]])
    asha.act("drop", next(c for c in asha.state()["cards"] if c["id"] == old["id"]))
    asha.act("delete", next(c for c in asha.state()["cards"] if c["id"] == old["id"]))
    with team.engine.connect() as c:
        row = c.execute(select(db.card).where(db.card.c.id == old["id"])).one()
        blank = record._card_hash(row, *(x.get(row.id, []) for x in record._attached(c, item=row.id)))
    real = record.Change.event

    def before(w, kind, actor, only_for=None, **about):  # what the old version did
        real(w, kind, actor, only_for, **about)
        if kind == "ripple_told":
            e = db.event.c
            made = dict(w.c.execute(select(db.event).where(e.team_id == w.team.id, e.seq == w.count)).mappings().one()) | {"item_hash": blank}
            made["hash"] = w.last_hash = record._event_hash(made)
            w.c.execute(update(db.event).where(e.team_id == w.team.id, e.seq == w.count).values(item_hash=blank, hash=made["hash"]))
    monkeypatch.setattr(record.Change, "event", before)
    plan = next(r for r in asha.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    monkeypatch.undo()
    assert asha.get("/api/log/check").json() == {"intact": True}
    with team.engine.begin() as c:
        c.execute(update(db.card).where(db.card.c.id == old["id"]).values(text="put back from outside"))
    assert asha.get("/api/log/check").json() == {"intact": False}
