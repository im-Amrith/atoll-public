"""What only matters on a hosted server: the setup code, waking up, resting, and keeping nothing in files."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from atoll import api, db, settings
from atoll.api import create_app
from conftest import Person

HOST = "https://atoll-test.example"
NEW = {"team": "Coconut", "name": "Asha"}


def client(engine, site=HOST, ip="203.0.113.9", hosted=True, code="right-code", **headers):
    app = create_app(engine=engine, secret="s", hosted=hosted, setup_code=code)
    return TestClient(app, base_url=site, headers={"Origin": site, "Idempotency-Key": "k", **headers}, client=(ip, 5))


def test_a_hosted_site_needs_the_setup_code_to_start_a_team(engine):
    http = client(engine)
    for sent in ({}, {"code": ""}, {"code": "wrong"}, {"code": "right-cod"}):
        reply = http.post("/api/teams", json={**NEW, **sent})
        assert (reply.status_code, reply.json()["code"]) == (403, "code_needed")
    with engine.connect() as c:
        assert c.execute(db.team.select()).all() == []
    assert http.post("/api/teams", json={**NEW, "code": " right-code "}).status_code == 200


def test_this_computer_needs_no_setup_code(engine):
    assert client(engine, "http://127.0.0.1:8000", "127.0.0.1", hosted=False, code="").post(
        "/api/teams", json=NEW).status_code == 200


@pytest.mark.parametrize("site,ip,hosted,headers", [
    ("http://127.0.0.1:8000", "203.0.113.9", False, {}),  # a made-up host name from outside
    ("http://192.168.1.5:8000", "192.168.1.7", False, {}),  # another computer in the house
    ("http://127.0.0.1:8000", "127.0.0.1", False, {"X-Forwarded-For": "203.0.113.9"}),  # through a tunnel
    ("https://some.tunnel.example", "127.0.0.1", False, {}),
    ("http://127.0.0.1:8000", "127.0.0.1", True, {})])
def test_nothing_else_counts_as_this_computer(engine, site, ip, hosted, headers):
    for code in ("", "right-code"):
        reply = client(engine, site, ip, hosted, code, **headers).post("/api/teams", json=NEW)
        assert (reply.status_code, reply.json()["code"]) == (403, "code_needed")


def test_guessing_the_setup_code_is_slowed_down(engine):
    http = client(engine)
    codes = [http.post("/api/teams", json={**NEW, "code": str(i)}).status_code for i in range(12)]
    assert codes == [403] * 10 + [429] * 2


def test_an_invite_needs_no_setup_code(engine):
    http = client(engine)
    http.post("/api/teams", json={**NEW, "code": "right-code"})
    invite = http.post("/api/invites", json={"name": "Ravi"}, headers={"Idempotency-Key": "2"}).json()["invite"]
    http.cookies.clear()
    assert http.post("/api/join", json={"invite": invite}).status_code == 200


def test_the_cookie_needs_https_behind_the_hosts_proxy(engine):
    http = client(engine, **{"X-Forwarded-Proto": "https"})
    assert "secure" in http.post("/api/teams", json={**NEW, "code": "right-code"}).headers["set-cookie"].lower()


def test_the_health_check_never_touches_the_database(engine):
    seen = []
    event.listen(engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    http = client(engine)
    assert http.get("/api/health").json() == {"status": "ok"}
    assert http.head("/api/health").status_code == 200
    assert seen == []


def test_an_idle_page_never_touches_the_database(team, monkeypatch):
    """Runs the live stream itself, with a very short heartbeat."""
    import asyncio
    from types import SimpleNamespace
    from atoll import web
    monkeypatch.setattr(web, "HEARTBEAT", 0.01)
    asha = web.Person(SimpleNamespace(cookies=dict(team.asha.http.cookies)), team.store)
    seen = []
    event.listen(team.engine, "before_cursor_execute", lambda *a: seen.append(a[2]))

    async def look():
        stream = (await web.live(asha, team.store)).body_iterator
        idle = [await anext(stream) for _ in range(5)]
        queries = len(seen)
        await asyncio.to_thread(team.ravi.card)
        while "changed" not in (said := await anext(stream)):
            pass
        team.clock.forward(days=8)
        rest = [x async for x in stream]
        return idle, queries, said, rest

    idle, queries, said, rest = asyncio.run(look())
    assert queries == 0 and all(x.startswith(":") for x in idle)
    assert said == "data: changed\n\n"
    assert all(x.startswith(":") for x in rest)  # and it closed, because the sign-in ended


def test_pages_hear_that_atoll_is_waking_while_the_database_sleeps(monkeypatch, tmp_path):
    awake, real = [], settings.open_store
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    monkeypatch.setenv("ATOLL_SECRET", "s")
    monkeypatch.setenv("ATOLL_HOSTED", "0")

    def open_store():
        if not awake:
            raise OperationalError("connect to db.secret-host.example", {}, Exception("asleep"))
        return real()

    async def quick(_seconds, sleep=api.asyncio.sleep):
        await sleep(0.01)

    monkeypatch.setattr(settings, "open_store", open_store)
    monkeypatch.setattr(api, "asyncio", type("A", (), {**vars(api.asyncio), "sleep": staticmethod(quick)}))
    (tmp_path / "index.html").write_text("<h1>Atoll</h1>", encoding="utf-8")
    with TestClient(create_app(tmp_path)) as http:
        assert http.get("/").status_code == 200  # the page itself is there at once
        assert http.get("/api/health").status_code == 503
        for path in ("/api/state", "/mcp", "/hook"):
            reply = http.request("GET" if path.startswith("/api") else "POST", path)
            assert (reply.status_code, reply.json()["code"]) == (503, "waking"), path
        awake.append(True)
        for _ in range(500):
            if http.get("/api/health").status_code == 200:
                break
            time.sleep(0.01)
        assert http.get("/api/state").status_code == 401


def test_a_database_that_stops_answering_is_not_a_crash(team, monkeypatch):
    agent = team.asha.agent()

    def asleep(*_args, **_more):
        raise OperationalError("select * from db.secret-host.example", {}, Exception("asleep"))

    monkeypatch.setattr(type(team.engine), "connect", asleep)
    replies = [team.asha.get("/api/state"), team.asha.post("/api/cards", {"type": "fact", "subject": "a", "text": "b"}),
               agent.rpc("tools/list"), agent.hook("Stop")]
    for reply in replies:
        assert (reply.status_code, reply.json()["code"]) == (503, "waking")
        assert "secret-host" not in reply.text


@pytest.mark.parametrize("given,missing", [
    ({}, "DATABASE_URL, ATOLL_SECRET, ATOLL_SETUP_CODE"),
    ({"DATABASE_URL": "postgresql://x/y", "ATOLL_SECRET": "s"}, "ATOLL_SETUP_CODE"),
    ({"DATABASE_URL": "sqlite:///data/x.db", "ATOLL_SECRET": "s", "ATOLL_SETUP_CODE": "c"}, "Postgres address")])
def test_a_hosted_server_refuses_to_start_when_data_could_be_lost(given, missing, tmp_path):
    clean = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "ATOLL_SECRET", "ATOLL_SETUP_CODE")}
    done = subprocess.run([sys.executable, "-c", "from atoll import settings; settings.load_env = lambda: None; settings.open_store()"],
                          cwd=Path(api.__file__).parents[1], env={**clean, "ATOLL_HOSTED": "1", **given},
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and missing in done.stderr


def test_checking_a_pin_does_not_hold_up_other_people(team):
    """Five slow PIN checks wait in their own line. Another person's request does not wait behind them."""
    import threading
    from atoll import keys
    free, started = threading.Event(), threading.Event()
    keys._pins.submit(lambda: (started.set(), free.wait(20)))
    started.wait(5)
    checks = [threading.Thread(target=team.asha.post, args=("/api/pin/check", {"pin": "493817"})) for _ in range(5)]
    for check in checks:
        check.start()
    try:
        assert team.ravi.get("/api/state").status_code == 200
        assert team.ravi.post("/api/cards", {"type": "fact", "subject": "a", "text": "b"}).status_code == 200
        assert any(check.is_alive() for check in checks)
    finally:
        free.set()
        for check in checks:
            check.join()


def test_a_lost_answer_is_given_again_to_the_same_request_only(team):
    """A key is shown once. If that one answer is lost on its way, sending the same request again must bring it back."""
    click, body = "a" * 24, {"team": "Palm", "name": "Zoya"}
    zoya = Person(team, "Zoya")
    first = zoya.ok("/api/teams", body, key=click)
    assert Person(team, "Zoya").ok("/api/teams", body, key=click) == first
    assert Person(team, "Eve").post("/api/teams", {**body, "name": "Eve"}, key=click).status_code == 409
    zoya.enter(first)  # a PIN is set now, so the answer arrived
    assert Person(team, "Zoya").post("/api/teams", body, key=click).status_code == 409

    invite = team.asha.ok("/api/invites", {"name": "Dev"})["invite"]
    joined = Person(team, "Dev").ok("/api/join", {"invite": invite}, key="b" * 24)
    assert Person(team, "Dev").ok("/api/join", {"invite": invite}, key="b" * 24) == joined
    assert Person(team, "Eve").post("/api/join", {"invite": invite}, key="c" * 24).status_code == 404
    team.clock.forward(minutes=11)
    assert Person(team, "Dev").post("/api/join", {"invite": invite}, key="b" * 24).status_code == 404
    assert [p["name"] for p in team.asha.state()["people"]].count("Dev") == 1


def test_a_short_request_key_never_shows_a_key_again(team):
    """Someone could guess a short one, such as "1"."""
    body = {"team": "Palm", "name": "Zoya"}
    Person(team, "Zoya").ok("/api/teams", body, key="1")
    assert Person(team, "Eve").post("/api/teams", body, key="1").status_code == 409


def test_the_health_check_says_which_version_runs_only_on_render(engine, monkeypatch):
    from fastapi.testclient import TestClient

    from atoll.api import create_app
    http = TestClient(create_app(engine=engine, secret="test"))
    assert http.get("/api/health").json() == {"status": "ok"}
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abcdef1234567890")
    assert http.get("/api/health").json() | {"started": "", "peak_memory_mb": ""} == {"status": "ok", "version": "abcdef1", "started": "", "peak_memory_mb": ""}
