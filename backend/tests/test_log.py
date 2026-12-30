"""The hash-chained event log and the live updates."""

import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn
from sqlalchemy import func, select

from atoll import db, record
from conftest import SITE


def intact(person):
    return person.get("/api/log/check").json()["intact"]


def test_30_writers_at_once_keep_one_unbroken_chain(team):
    agents = [team.asha.agent(f"AI {i}", may_share=True) for i in range(3)]
    count = lambda: team.engine.connect().scalar(select(func.count()).select_from(db.event))
    before = count()

    def write(i):
        return agents[i % 3].share(f"Subject number {i}", f"Value {i}")["card"]["id"]

    with ThreadPoolExecutor(30) as pool:
        ids = list(pool.map(write, range(60)))
    assert len(set(ids)) == 60
    with team.engine.connect() as c:
        numbers = c.scalars(select(db.event.c.seq).order_by(db.event.c.seq)).all()
    assert numbers == list(range(1, len(numbers) + 1))
    assert len(numbers) >= before + 60
    assert intact(team.asha)


CHANGES = {"kind": "card_dropped", "at": 5, "actor_id": "f" * 16, "card_id": None, "only_for": "f" * 16,
           "item_hash": "0" * 64, "prev_hash": "0" * 64, "hash": "0" * 64, "detail": "ended"}


@pytest.mark.parametrize("field", CHANGES)
def test_a_changed_event_is_noticed(team, field):
    team.asha.agree(team.asha.card())
    assert intact(team.asha)
    with team.engine.begin() as c:
        middle = c.scalar(select(func.max(db.event.c.seq))) - 1
        c.execute(db.event.update().where(db.event.c.seq == middle).values({field: CHANGES[field]}))
    assert not intact(team.asha)


@pytest.mark.parametrize("which", ["first", "middle", "last"])
def test_a_removed_event_is_noticed(team, which):
    team.asha.card()
    with team.engine.begin() as c:
        top = c.scalar(select(func.max(db.event.c.seq)))
        c.execute(db.event.delete().where(db.event.c.seq == {"first": 1, "middle": 2, "last": top}[which]))
    assert not intact(team.asha)


def test_text_changed_behind_atolls_back_is_noticed(team):
    card = team.asha.agree(team.asha.card()).json()["card"]
    with team.engine.begin() as c:
        c.execute(db.card.update().where(db.card.c.id == card["id"]).values(value="MongoDB"))
    assert not intact(team.asha)


def test_events_never_hold_card_text(team):
    agent = team.asha.agent(may_share=True)
    made = agent.share("Zanzibar", "Kumquat", text="Marmalade", reason="Rambutan", proof="Persimmon")
    card = team.ravi.see(made["card"]["id"]).json()["card"]
    team.ravi.act("object", card, {"reason": "Tamarind"})
    agent.ok("update_status", task="Tangerine")
    with team.engine.connect() as c:
        log = "\n".join(repr(tuple(r)) for r in c.execute(db.event.select()))
    for word in ("Zanzibar", "Kumquat", "Marmalade", "Rambutan", "Persimmon", "Tamarind", "Tangerine"):
        assert word.lower() not in log.lower()


def test_no_code_path_changes_or_deletes_an_event(team):
    from pathlib import Path
    source = "".join(p.read_text(encoding="utf-8") for p in Path(record.__file__).parent.glob("*.py"))
    assert "event.update" not in source and "update(event" not in source
    # The one exception: deleting a whole team goes through a loop over every table.
    assert "event.delete" not in source and "delete(event" not in source


# Rule B: live updates

@pytest.fixture
def listening(team):
    """What each person is told, straight from the place that sends it."""
    got = {}
    for person in (team.asha, team.ravi, team.meera):
        got[person.name] = []
        team.store.live.listen(team.asha.state()["team"]["id"], person.id, got[person.name].append)
    return got


def test_private_activity_tells_nobody_else(team, listening):
    agent = team.asha.agent()
    agent.ok("get_brief")  # it is already connected and active before we listen
    def told():
        counts = {name: len(items) for name, items in listening.items()}
        for items in listening.values():
            items.clear()
        return counts
    told()
    card = team.asha.card(shared=False)
    assert told() == {"Asha": 1, "Ravi": 0, "Meera": 0}
    card = team.asha.act("edit", card, {"text": "Other"}).json()["card"]
    assert told() == {"Asha": 1, "Ravi": 0, "Meera": 0}
    agent.share("Payroll", "Zoho")
    assert told() == {"Asha": 1, "Ravi": 0, "Meera": 0}
    team.asha.ok(f"/api/agents/{agent.id}/sharing", {"allowed": True})
    assert told() == {"Asha": 1, "Ravi": 0, "Meera": 0}
    team.asha.act("delete", card)
    assert told() == {"Asha": 1, "Ravi": 0, "Meera": 0}


def test_refused_actions_tell_nobody(team, listening):
    card = team.asha.card(shared=False)
    for items in listening.values():
        items.clear()
    team.ravi.act("object", card, {"reason": "x"})
    team.asha.post("/api/pin/check", {"pin": "999111"})
    assert listening == {"Asha": [], "Ravi": [], "Meera": []}


def test_a_hidden_clash_tells_only_the_private_owner_more_than_the_share_itself(team, listening):
    team.asha.card(value="Postgres", shared=False)
    for items in listening.values():
        items.clear()
    team.ravi.card(value="MongoDB")
    # Everyone hears once about the shared card. Nobody can count an extra message.
    assert {name: len(items) for name, items in listening.items()} == {"Asha": 1, "Ravi": 1, "Meera": 1}


def test_a_private_card_by_an_ai_does_not_change_what_others_see_of_it(team):
    agent = team.asha.agent()
    agent.ok("get_brief")
    team.clock.forward(minutes=10)
    before = team.ravi.state()
    agent.share("Payroll", "Zoho")
    assert team.ravi.state()["agents"] == before["agents"]
    assert team.ravi.state()["events"] == before["events"]


def test_the_message_says_only_that_something_changed(team, listening):
    team.asha.card()
    assert set(listening["Ravi"]) == {"changed"}


def test_the_real_stream_over_the_network(team):
    """A real server, because the test client cannot read an endless stream."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    # The app's start code already ran in the fixture, so it is off here.
    server = uvicorn.Server(uvicorn.Config(team.app, port=port, log_level="error", lifespan="off",
                                           timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    lines = {"Ravi": [], "Meera": []}
    try:
        def listen(person):
            cookie = {"atoll_session": person.http.cookies["atoll_session"]}
            with httpx.stream("GET", f"http://127.0.0.1:{port}/api/live", cookies=cookie, timeout=10) as r:
                assert r.headers["content-type"].startswith("text/event-stream")
                try:
                    for line in r.iter_lines():
                        if line:
                            lines[person.name].append((time.monotonic(), line))
                except httpx.HTTPError:
                    pass
        for person in (team.ravi, team.meera):
            threading.Thread(target=listen, args=(person,), daemon=True).start()

        def wait(there, seconds=20):  # a busy computer can be slow. What must not arrive still gets a fixed time below
            until = time.monotonic() + seconds
            while not there() and time.monotonic() < until:
                time.sleep(0.02)
        wait(lambda: all(lines.values()))
        start = {k: len(v) for k, v in lines.items()}
        team.ravi.card(shared=False)
        wait(lambda: len(lines["Ravi"]) > start["Ravi"])
        time.sleep(0.5)
        assert len(lines["Ravi"]) > start["Ravi"]
        assert len(lines["Meera"]) == start["Meera"]
        team.ravi.card("Hosting", "Render")
        wait(lambda: len(lines["Meera"]) > start["Meera"])
        assert lines["Meera"][-1][1] == "data: changed"
        team.asha.ok(f"/api/people/{team.meera.id}/remove")
        time.sleep(0.5)
        count = len(lines["Meera"])
        team.ravi.card("Logo", "Blue")
        time.sleep(0.5)
        assert len(lines["Meera"]) == count  # removed people hear nothing more
    finally:
        server.should_exit = True
        thread.join(5)
