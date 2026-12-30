"""Attacks on what was added after step 1. Each test asserts the right behaviour, so a failing test shows a bug."""

import contextlib
import http.client
import json
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError

from atoll import api, db, keys, record, settings, upgrades
from atoll.access import Refused, Viewer
from atoll.api import create_app
from atoll.redact import hide, redact
from conftest import PIN, SITE, Person, free_port, serving

BACKEND = Path(__file__).resolve().parents[1]
NEW = {"team": "Coconut", "name": "Asha"}
ADDRESS = "db.secret-host.example"


def quiet(person):
    """The same browser. A crash is a 500, as in real life."""
    client = TestClient(person.world.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False,
                        client=("127.0.0.1", 50000))
    client.cookies.update(person.http.cookies)
    return client


def intact(person):
    return person.get("/api/log/check").json()["intact"]


# 1. Upgrades

@pytest.fixture(params=["sqlite", "postgres"])
def blank(request, tmp_path):
    """The address of a database without any tables."""
    if request.param == "sqlite":
        yield f"sqlite:///{(tmp_path / 'blank.db').as_posix()}"
        return
    url = request.getfixturevalue("postgres_schema")

    def clear():
        raw = create_engine(url)
        with raw.begin() as c:
            for name in inspect(c).get_table_names():
                c.execute(text(f'drop table "{name}" cascade'))
        raw.dispose()
    clear()
    yield url
    clear()


def test_eight_servers_open_one_empty_database_at_once(blank):
    with ThreadPoolExecutor(8) as pool:
        engines = list(pool.map(lambda _: db.connect(blank), range(8)))
    with engines[0].connect() as c:
        assert [r[0] for r in c.execute(text("select number from atoll_upgrade order by number"))] == [u[0] for u in upgrades.UPGRADES]
    for engine in engines:
        engine.dispose()


def test_another_apps_team_table_is_left_alone(blank):
    raw = create_engine(blank)
    with raw.begin() as c:
        c.execute(text("create table team (id integer primary key, city text)"))
        c.execute(text("insert into team values (1, 'Kochi')"))
    with pytest.raises(Exception):
        db.connect(blank)
    with raw.connect() as c:
        assert c.execute(text("select id, city from team")).all() == [(1, "Kochi")]
        assert inspect(c).get_table_names() == ["team"]
    raw.dispose()


def test_bug_a_database_with_another_apps_card_table_is_not_accepted(blank):
    """There is no "team" table, so it counts as empty. create_all then skips the "card" table that is there."""
    raw = create_engine(blank)
    with raw.begin() as c:
        c.execute(text("create table card (id integer primary key, holder text)"))
    try:
        engine = db.connect(blank)
    except Exception:
        return  # refusing is right
    finally:
        raw.dispose()
    names = {col["name"] for col in inspect(engine).get_columns("card")}
    engine.dispose()
    assert "team_id" in names, "Atoll started and reports itself healthy, but no card can ever be saved"


def test_the_version_before_can_still_add_an_ai(team):
    """During a deployment the old server does not know the new column."""
    team_id = team.asha.state()["team"]["id"]
    with team.engine.begin() as c:
        c.execute(text("insert into agent (team_id, id, owner_id, name, tool, key_hash, may_share, created_at) "
                       "values (:t, 'old1', :o, 'Old', 'codex', 'h', false, 1)"), {"t": team_id, "o": team.asha.id})
    assert [a["reconnect"] for a in team.asha.state()["agents"]] == [False]


def test_an_upgrade_cut_short_by_a_lost_connection_changes_nothing(blank):
    engine = db.connect(blank)
    new = upgrades.UPGRADES[-1][0] + 1
    more = [*upgrades.UPGRADES, (new, "Half", ["ALTER TABLE card ADD COLUMN extra TEXT"])]
    with pytest.raises(RuntimeError):
        with db.writing(engine) as c:
            upgrades.run(c, db.metadata, more)
            raise RuntimeError("the server is killed before the commit")
    assert "extra" not in {col["name"] for col in inspect(engine).get_columns("card")}
    with db.writing(engine) as c:
        assert upgrades.run(c, db.metadata, more) == [new]
    engine.dispose()


# 2. The setup code

TRICKS = [
    [("Host", "127.0.0.1")], [("Host", "localhost")], [("Host", "[::1]")], [("Host", "127.0.0.1:80")],
    [("X-Forwarded-For", "127.0.0.1")], [("X-Forwarded-For", "127.0.0.1"), ("X-Forwarded-For", "::1")],
    [("Forwarded", "for=127.0.0.1;host=127.0.0.1")], [("X-Forwarded-Host", "127.0.0.1")],
    [("Host", "127.0.0.1"), ("X-Forwarded-For", ""), ("X-Real-IP", "127.0.0.1")],
    [("Host", "127.0.0.1"), ("X-Forwarded-Proto", "https")]]


def raw_post(port, path, body, headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    data = json.dumps(body).encode()
    c.putrequest("POST", path, skip_host=True)
    host = next((v for k, v in headers if k == "Host"), "atoll-test.example")
    for name, value in [*headers, *([] if any(k == "Host" for k, _ in headers) else [("Host", host)]),
                        ("Origin", f"http://{host}"), ("Content-Type", "application/json"),
                        ("Content-Length", str(len(data))), ("Idempotency-Key", os.urandom(6).hex())]:
        c.putheader(name, value)
    c.endheaders(data)
    reply = c.getresponse()
    out = reply.status, reply.read().decode()
    c.close()
    return out


def test_the_dockerfiles_command_keeps_the_code_and_does_not_log_it(postgres_schema, tmp_path):
    """Runs the server as the Dockerfile does, and tries every header as a neighbour on the host's network could."""
    port, code = free_port(), "setup-code-7731"
    env = {**os.environ, "ATOLL_HOSTED": "1", "ATOLL_SECRET": "s", "ATOLL_SETUP_CODE": code, "PYTHONUNBUFFERED": "1",
           "DATABASE_URL": postgres_schema.set(drivername="postgresql").render_as_string(hide_password=False)}
    log = tmp_path / "server.log"
    with log.open("wb") as out:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "atoll.api:app", "--app-dir", "backend", "--host",
                                   "127.0.0.1", "--port", str(port), "--timeout-graceful-shutdown", "3",
                                   "--no-access-log"], cwd=BACKEND.parent, env=env, stdout=out, stderr=out)
        try:
            for _ in range(300):
                with contextlib.suppress(httpx.HTTPError):
                    if httpx.get(f"http://127.0.0.1:{port}/api/health").status_code == 200:
                        break
                time.sleep(0.1)
            replies = [raw_post(port, "/api/teams", NEW, trick) for trick in TRICKS]  # 10 is the most in a minute
            assert [r[0] for r in replies] == [403] * len(TRICKS)
            status, said = raw_post(port, "/api/teams", {**NEW, "code": code}, [])
            assert status == 429 and code not in said
            assert raw_post(port, "/api/teams", {"code": code}, [])[0] == 422
        finally:
            server.terminate()
            server.wait(20)
    written = log.read_text(errors="replace")
    assert code not in written and "Traceback" not in written


@pytest.mark.parametrize("header", ["X-Forwarded-Host", "X-Forwarded-Proto", "Via", "CF-Connecting-IP",
                                    "X-Client-IP", "X-Original-Forwarded-For"])
def test_bug_other_signs_of_a_proxy_also_mean_not_this_computer(engine, header):
    """web.py says "no proxy or tunnel passed the request on", but knows only three headers."""
    app = create_app(engine=engine, secret="s", setup_code="right")
    client = TestClient(app, base_url=SITE, headers={"Origin": SITE, "Idempotency-Key": "k", header: "203.0.113.9"},
                        client=("127.0.0.1", 5))
    assert client.post("/api/teams", json=NEW).status_code == 403


@pytest.mark.parametrize("code", ["é" * 40, "\u0000", "🔑", "a" * 5000, " "])
def test_strange_codes_are_only_refused(engine, code):
    client = TestClient(create_app(engine=engine, secret="s", hosted=True, setup_code="right"), base_url=SITE,
                        headers={"Origin": SITE, "Idempotency-Key": "k"}, raise_server_exceptions=False)
    assert client.post("/api/teams", json={**NEW, "code": code}).status_code == 403


@pytest.mark.parametrize("path,body", [("/api/teams", '{"team":"a","name":"b","code":"\\ud800"}'),
                                       ("/api/signin", '{"key":"\\ud800"}'), ("/api/join", '{"invite":"\\ud800"}')])
def test_half_a_character_is_not_a_crash(engine, path, body):
    client = TestClient(create_app(engine=engine, secret="s", hosted=True, setup_code="right"), base_url=SITE,
                        headers={"Origin": SITE, "Idempotency-Key": "k", "Content-Type": "application/json"},
                        raise_server_exceptions=False)
    assert client.post(path, content=body).status_code < 500


@pytest.mark.alone
def test_many_guesses_at_the_same_moment_are_still_limited(engine):
    app = create_app(engine=engine, secret="s", hosted=True, setup_code="right")

    def guess(i):
        return TestClient(app, base_url=SITE, headers={"Origin": SITE, "Idempotency-Key": str(i)}).post(
            "/api/teams", json={**NEW, "code": str(i)}).status_code
    with ThreadPoolExecutor(12) as pool:
        assert list(pool.map(guess, range(40))).count(403) == 10


# 3. A lost key

def test_bug_a_pin_on_its_way_does_not_survive_a_lost_key(team, monkeypatch):
    """A thief with Ravi's old sign-in sends a new PIN. While it is hashed, the owner cuts Ravi off."""
    real, invites = keys._pin_hash, []

    def slow(store, pin, salt):
        hashed = real(store, pin, salt)
        if not invites:
            invites.append("")
            invites[0] = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
        return hashed
    monkeypatch.setattr(keys, "_pin_hash", slow)
    with team.engine.begin() as c:  # Ravi has joined, but has not chosen a PIN yet
        c.execute(db.person.update().where(db.person.c.id == team.ravi.id).values(pin_hash=None))
    thief = team.ravi.post("/api/pin", {"pin": "860421"})
    monkeypatch.setattr(keys, "_pin_hash", real)
    again = Person(team, "Ravi")
    again.ok("/api/join", {"invite": invites[0]})
    assert thief.status_code != 200, "the thief's PIN was saved after the cut-off"
    assert again.post("/api/pin", {"pin": PIN}).status_code == 200, "Ravi cannot choose a PIN: the thief's PIN is set"


def test_bug_a_thiefs_open_invite_ends_with_the_owners_old_key(team):
    """A thief with the owner's key needs no PIN to make an invite. The new key must close that door too."""
    invite = team.asha.ok("/api/invites", {"name": "Stranger"})["invite"]
    keys.new_owner_key(team.store, team.asha.state()["team"]["id"])
    reply = Person(team, "Stranger").post("/api/join", {"invite": invite})
    assert reply.status_code == 404, "an invite made with the stolen key still lets a stranger in"


def test_an_ai_cut_off_in_the_middle_of_a_change_saves_nothing(team, monkeypatch):
    agent, real = team.ravi.agent(may_share=True), record.connected
    agent.ok("get_brief")

    def cut(store, who):
        real(store, who)
        monkeypatch.setattr(record, "connected", real)
        team.asha.ok(f"/api/people/{team.ravi.id}/invite")
    monkeypatch.setattr(record, "connected", cut)
    worked, said = agent.call("share_card", type="fact", subject="Late", text="Too late")
    assert not worked and "Late" not in json.dumps(team.asha.state()["cards"])
    monkeypatch.setattr(record, "connected", cut)
    assert agent.hook("Stop").status_code == 401
    assert intact(team.asha)


def test_busy_ais_during_a_cut_off_leave_a_whole_log(team):
    ais = [team.ravi.agent(f"AI {i}", may_share=True) for i in range(3)]
    other = team.meera.agent("Meera's", may_share=True)
    go = threading.Event()

    def work(ai):
        go.wait()
        for i in range(8):
            ai.rpc("tools/call", {"name": "share_card", "arguments": {
                "type": "fact", "subject": f"{ai.id} {i}", "text": "x"}})
    with ThreadPoolExecutor(5) as pool:
        jobs = [pool.submit(work, ai) for ai in [*ais, other]]
        go.set()
        time.sleep(0.05)
        team.asha.ok(f"/api/people/{team.ravi.id}/invite")
        for job in jobs:
            job.result()
    assert intact(team.asha)
    with team.engine.connect() as c:
        rows = c.execute(db.event.select().order_by(db.event.c.seq)).all()
    for ai in ais:
        ended = next(r.seq for r in rows if r.kind == "agent_stopped" and r.agent_id == ai.id)
        assert all(r.seq < ended for r in rows if r.actor_id == ai.id)
    assert other.rpc("tools/list").status_code == 200


def test_who_can_see_and_settle_a_disconnected_ai(team):
    ai = team.ravi.agent("Claude")
    team.asha.ok(f"/api/people/{team.ravi.id}/invite")
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]  # twice, by mistake
    again = Person(team, "Ravi")
    again.enter(again.ok("/api/join", {"invite": invite}))
    assert [a["reconnect"] for a in again.state()["agents"]] == [True]
    stranger = team.owner("Zoya", "Other")
    for person in (team.asha, team.meera, stranger):
        assert person.post(f"/api/agents/{ai.id}/leave").status_code == 404
        assert person.post("/api/agents", {"name": "x", "tool": "codex", "again": ai.id}).status_code == 404
        assert not any(a["reconnect"] for a in person.state()["agents"])
    for odd in ("\0", "nothing", ""):
        assert quiet(again).post("/api/agents", json={"name": "x", "tool": "codex", "again": odd or "0"},
                                 headers={"Idempotency-Key": "k" + str(len(odd))}).status_code == 404
    again.ok(f"/api/agents/{ai.id}/leave")
    again.ok(f"/api/agents/{ai.id}/leave")
    assert [e["kind"] for e in again.state()["events"]].count("agent_left_off") == 1
    for person in (team.asha, team.meera):
        assert "agent_left_off" not in json.dumps(person.state()["events"])
    assert intact(team.asha)


def test_a_failed_reconnect_keeps_the_reminder(team):
    ai = team.ravi.agent("Claude")
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    again = Person(team, "Ravi")
    again.enter(again.ok("/api/join", {"invite": invite}))
    again.ok("/api/agents", {"name": "A", "tool": "codex"}, key="same")
    assert again.post("/api/agents", {"name": "B", "tool": "codex", "again": ai.id}, key="same").status_code == 409
    assert [a["name"] for a in again.state()["agents"] if a["reconnect"]] == ["Claude"]


def test_removing_and_deleting_after_a_lost_key(team):
    ai = team.ravi.agent("Claude")
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    assert Person(team, "Ravi").post("/api/join", {"invite": invite}).status_code == 404
    assert ai.rpc("tools/list").status_code == 401 and intact(team.asha)
    team.asha.ok("/api/team/delete", {"name": "Coconut"})
    assert ai.id not in team.everything()


# 4. Waking and resting

def failing_connect(engine, monkeypatch, fail_on):
    """The database goes away for the calls whose number is in fail_on. Returns the way to bring it back."""
    kind, real, calls = type(engine), type(engine).connect, []

    def connect(self, *args, **more):
        calls.append(1)
        if fail_on(len(calls)):
            raise OperationalError(f"connect to {ADDRESS}", {}, Exception(ADDRESS))
        return real(self, *args, **more)
    monkeypatch.setattr(kind, "connect", connect)
    return lambda: monkeypatch.setattr(kind, "connect", real)


def test_bug_a_team_started_while_the_database_blinks_is_not_lost(engine, monkeypatch):
    """The page sends the same request again after "waking up". The person must end with a key that works."""
    client = TestClient(create_app(engine=engine, secret="s"), base_url=SITE, client=("127.0.0.1", 5),
                        headers={"Origin": SITE, "Idempotency-Key": "one click"})
    back = failing_connect(engine, monkeypatch, lambda n: n == 1)  # it is one transaction now
    first = client.post("/api/teams", json=NEW)
    back()
    assert first.status_code == 503 and ADDRESS not in first.text
    second = client.post("/api/teams", json=NEW)
    assert second.status_code == 200, second.text


def test_bug_a_right_pin_does_not_lock_while_the_database_blinks(team, monkeypatch):
    """The page repeats a request every 3 seconds after a 503. The right PIN must not use up the tries."""
    browser, headers = quiet(team.asha), {"Idempotency-Key": "k"}
    for _ in range(5):
        # 1: who is signed in. 2: count the try. 3: save that the PIN was right.
        back = failing_connect(team.engine, monkeypatch, lambda n: n == 3)
        assert browser.post("/api/pin/check", json={"pin": PIN}, headers=headers).status_code == 503
        back()
    reply = browser.post("/api/pin/check", json={"pin": PIN}, headers=headers)
    assert reply.status_code == 200, reply.text


def test_postgres_connections_that_are_cut_come_back(team):
    if team.engine.dialect.name != "postgresql":
        pytest.skip("Only for Postgres")
    agent = team.asha.agent()
    for _ in range(3):
        held = [team.engine.connect() for _ in range(4)]
        pids = [c.scalar(text("select pg_backend_pid()")) for c in held]
        for c in held:
            c.close()
        other = create_engine(team.engine.url)
        with other.connect() as c:  # only this test's own connections
            for pid in pids:
                c.execute(text("select pg_terminate_backend(:p)"), {"p": pid})
        other.dispose()
        assert quiet(team.asha).get("/api/state").status_code == 200
        assert agent.rpc("tools/list").status_code == 200
    assert intact(team.asha)


def test_a_connection_cut_in_the_middle_of_a_change_says_waking_and_saves_nothing(team, monkeypatch):
    if team.engine.dialect.name != "postgresql":
        pytest.skip("Only for Postgres")
    real = record.Change.event

    def cut(self, *args, **more):
        real(self, *args, **more)
        pid = self.c.scalar(text("select pg_backend_pid()"))
        other = create_engine(team.engine.url)
        with other.connect() as c:
            c.execute(text("select pg_terminate_backend(:p)"), {"p": pid})
        other.dispose()
    monkeypatch.setattr(record.Change, "event", cut)
    body = {"type": "fact", "subject": "Blink", "text": "Blink"}
    reply = quiet(team.asha).post("/api/cards", json=body, headers={"Idempotency-Key": "b"})
    monkeypatch.setattr(record.Change, "event", real)
    assert reply.status_code == 503 and str(team.engine.url.host) not in reply.text
    assert quiet(team.asha).post("/api/cards", json=body, headers={"Idempotency-Key": "b"}).status_code == 200
    assert intact(team.asha) and len(team.asha.state()["cards"]) == 1


def test_mcp_tools_hide_the_address_when_the_database_goes_away_inside_a_call(team, monkeypatch):
    agent = team.asha.agent(may_share=True)
    agent.ok("get_brief")
    for number in range(1, 6):
        back = failing_connect(team.engine, monkeypatch, lambda n: n == number)
        reply = agent.rpc("tools/call", {"name": "share_card", "arguments": {
            "type": "fact", "subject": f"S{number}", "text": "x"}})
        back()
        assert ADDRESS not in reply.text and reply.status_code in (200, 503)
    assert intact(team.asha)


def start_with(url, extra, seconds=12, until=None):
    """What a server prints when it starts with this address. until: stop 5 seconds after it printed this word."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ATOLL_") and k != "DATABASE_URL"}
    code = ("from atoll import settings; settings.load_env = lambda: None\n"
            "import uvicorn; uvicorn.run('atoll.api:app', host='127.0.0.1', port=%d)" % free_port())
    p = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND, env={**clean, "DATABASE_URL": url, **extra},
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if until:
        lines, seen = [], threading.Event()

        def read():
            for line in p.stdout:
                lines.append(line)
                if until in line.lower():
                    seen.set()
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        end = time.monotonic() + seconds
        while p.poll() is None and not seen.is_set() and time.monotonic() < end:
            time.sleep(0.05)
        try:
            p.wait(5)  # it may try again and print more
        except subprocess.TimeoutExpired:
            p.kill()
        reader.join(10)
        return "".join(lines), p.poll()
    try:
        return p.communicate(timeout=seconds)[0], p.returncode
    except subprocess.TimeoutExpired:
        p.kill()
        return p.communicate()[0], None


HOSTED = {"ATOLL_HOSTED": "1", "ATOLL_SECRET": "s", "ATOLL_SETUP_CODE": "c"}


@pytest.mark.parametrize("url", ["postgresql://atoll:Sup3rSecretPw", "postgresql://atoll:Sup3rSecretPw/atoll",
                                 "postgresql://atoll:Sup3rSecretPw@127.0.0.1:1/atoll?bogus=1",
                                 "postgresql://atoll:Sup3rSecretPw@127.0.0.1:1/atoll"])
def test_bug_a_mistyped_address_does_not_put_the_password_in_the_log(url):
    said, _ = start_with(url, HOSTED, 60, until="database")
    assert "database" in said.lower()
    assert "Sup3rSecretPw" not in said


def test_a_missing_secret_stops_the_server_and_says_why():
    said, code = start_with("postgresql://a:b@127.0.0.1:1/x", {}, seconds=60)
    assert "Set ATOLL_SECRET" in said and code not in (0, None), (code, said[-600:])


def test_open_pages_leave_no_listener_behind(team):
    with serving(team.app) as site:
        cookies = dict(team.asha.http.cookies)
        for _ in range(3):
            with httpx.stream("GET", site + "/api/live", cookies=cookies, timeout=10) as reply:
                lines = reply.iter_text()  # keep it: a reader that is thrown away hangs up
                assert next(lines).startswith(": open")
                assert len(team.store.live._listeners) == 1
            for _ in range(100):
                if not team.store.live._listeners:
                    break
                time.sleep(0.05)
            assert not team.store.live._listeners


# 5. PIN checks in their own thread

def test_a_pin_check_that_crashes_does_not_block_the_next(team, monkeypatch):
    browser, real = quiet(team.asha), keys.hashlib.scrypt

    def broken(*_args, **_more):
        raise MemoryError
    monkeypatch.setattr(keys.hashlib, "scrypt", broken)
    assert browser.post("/api/pin/check", json={"pin": PIN}).status_code == 500
    monkeypatch.setattr(keys.hashlib, "scrypt", real)
    assert browser.post("/api/pin/check", json={"pin": PIN}).status_code == 200


def test_bug_a_host_that_forbids_lower_priority_does_not_break_every_pin(monkeypatch):
    """If the first line of the PIN thread fails, Python marks the whole pool as broken for good."""
    def forbidden(*_args):
        raise PermissionError
    monkeypatch.setattr(keys.sys, "platform", "linux")
    monkeypatch.setattr(keys.os, "PRIO_PROCESS", 0, raising=False)
    monkeypatch.setattr(keys.os, "setpriority", forbidden, raising=False)
    with ThreadPoolExecutor(1, initializer=keys._step_aside) as pool:
        assert pool.submit(lambda: 1).result() == 1


def test_wrong_pins_at_the_same_moment_get_five_tries(team):
    def guess(i):
        return quiet(team.asha).post("/api/pin/check", json={"pin": f"7{i:05}"}).json()["code"]
    with ThreadPoolExecutor(10) as pool:
        said = list(pool.map(guess, range(20)))
    assert said.count("pin_wrong") == 5 and said.count("pin_locked") == 15
    assert quiet(team.asha).post("/api/pin/check", json={"pin": PIN}).status_code == 429


def test_bug_one_person_cannot_freeze_everyone_with_new_pins(team):
    """Choosing a PIN has no limit and is hashed even when a PIN exists. Each waiting request holds one of the
    server's 40 threads, so nobody else is served until they are all hashed."""
    free, started = threading.Event(), threading.Event()
    with serving(team.app) as site:
        ravi, asha = dict(team.ravi.http.cookies), dict(team.asha.http.cookies)
        assert httpx.get(site + "/api/state", cookies=asha, timeout=10).status_code == 200
        keys._pins.submit(lambda: (started.set(), free.wait(40)))  # a slow server, busy with one hash
        started.wait(5)

        def send(_):
            with contextlib.suppress(httpx.HTTPError):
                httpx.post(site + "/api/pin", json={"pin": "860421"}, cookies=ravi, headers={"Origin": site}, timeout=60)
        with ThreadPoolExecutor(45) as pool:
            jobs = [pool.submit(send, i) for i in range(45)]
            time.sleep(4)
            try:
                try:
                    status = httpx.get(site + "/api/state", cookies=asha, timeout=6).status_code
                except httpx.TimeoutException:
                    status = "no answer in 6 s"
            finally:
                free.set()
            for job in jobs:
                job.result()
    assert status == 200


# 6. Removing secrets

@pytest.mark.parametrize("text_", ["password = required", "password: blank", "the secret: undefined"])
def test_bug_a_words_first_letter_is_not_taken_for_a_python_prefix(text_):
    """[bru]? in ASSIGNED eats the first letter of any value, so "required" is looked up as "equired"."""
    assert redact(text_) == text_


@pytest.mark.parametrize("secret", ["butterfly", "rubyslippers", "bananas4sale"])
def test_bug_a_secret_does_not_keep_its_first_letter(secret):
    assert redact(f"password: {secret}") == "password: [secret removed]"


@pytest.mark.parametrize("text_,secret", [
    ("password=vaultKeeper99", "vaultKeeper99"), ("api_key=your9f3kd02kfl39dk2l", "your9f3kd02kfl39dk2l"),
    ("password=my-dog-Rex99", "my-dog-Rex99"), ("DB_PASSWORD=$ummer2024x", "$ummer2024x")])
def test_bug_a_secret_that_starts_like_a_placeholder_is_still_a_secret(text_, secret):
    """PLACEHOLDER looks only at the first letters. Even an import does not offer these for review."""
    assert secret not in hide(text_)[0]


@pytest.mark.parametrize("text_", ["pin abcd1234 abcd1234", "hunter2 A1B2-C3D4-E5F6", "the pin is abcd1234 then abcd1234"])
def test_bug_removing_twice_changes_nothing_more(text_):
    once = redact(text_)
    assert redact(once) == once


def test_bug_a_code_is_not_cut_out_of_the_middle_of_a_word():
    """CODE_AFTER has no word edge before its digits: half of a password stays."""
    assert "abcd" not in redact("pin abcd1234") or redact("pin abcd1234") == "pin abcd1234"


def test_bug_a_secret_that_touches_a_removed_one_is_removed_too():
    """_replace drops a place that overlaps an old mark, with everything else in that place."""
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    assert "Tiger@881x" not in redact(f"the password is {key}/Tiger@881x")
    assert "Tiger@881x" not in redact(f"{key}:Tiger@881x <- login and password")


def bring_back(cleaned, behind):
    for mark, value in behind.items():
        cleaned = cleaned.replace(mark, value)
    return cleaned


def test_bug_text_that_already_has_a_hidden_mark_is_not_mixed_up():
    """Someone pastes an earlier import. Its "[hidden 1]" must not turn into this import's secret."""
    text_ = "Old note: [hidden 1]. If it fails, try Mango_Kulfi77."
    cleaned, behind = hide(text_)
    assert behind == {"[hidden 2]": "Mango_Kulfi77"}  # number 1 was taken
    assert bring_back(cleaned, behind) == text_


@pytest.mark.parametrize("text_", [
    "The password is temporary, so reset it.", "The password is hardcoded.", "The password is simple.",
    "the password was leaked, so rotate it", "The password is random on every deploy."])
def test_bug_what_a_password_is_like_is_not_the_password(text_):
    """SAID takes any plain word after "password is" that is not on a list of ordinary words."""
    assert redact(text_) == text_


@pytest.mark.parametrize("text_", [
    "The safe limit is 4000 requests.", "Keep a safe distance of 1500 metres.", "We lock 5000 seats for the finale.",
    "The alarm fires after 5000 errors.", "OTP costs 2000 rupees a month.", "OTP traffic was 45000 last month.",
    "OTP provider changed in 2025.", "Our office pin code is 695001.", "ലോക്ക് ചെയ്ത സീറ്റുകൾ 2500 ആണ്"])
def test_bug_an_ordinary_number_near_safe_lock_or_otp_stays(text_):
    """CODE_AFTER ignores the year, unit and pin code rules that spoken.py has. "safe" and "lock" count as a code."""
    assert redact(text_) == text_


@pytest.mark.parametrize("text_", [
    "Credentials are kept in Kubernetes.", "The credentials are in Doppler and Cloudflare.",
    "Password owner: Priyadarshini", "Send the password to Lakshmikanth.", "पासवर्ड Kubernetes में रखा है"])
def test_bug_a_long_name_near_password_stays(text_):
    """_odd: any word of 9 letters or more that is not on the list. Product and Indian names are lost for good."""
    assert redact(text_) == text_


@pytest.mark.parametrize("text_", [
    "Basic understanding of React is needed", "Basic authentication is used for staging",
    "Bearer authentication is used", "We picked session_store=postgres_backed_sessions"])
def test_bug_basic_and_bearer_before_an_ordinary_word(text_):
    assert redact(text_) == text_


def quickest(work, *args):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        work(*args)
        times.append(time.perf_counter() - start)
    return min(times)


@pytest.mark.alone
@pytest.mark.parametrize("text_", [
    ("Foo@1 " * 420)[:2500] + ("pw," * 840)[:2500], ("Foo@1 pass(" * 500)[:5000], ("key-" * 1250),
    ("a1-key-mangotreehouse " * 300)[:5000], ('passphrase is “' * 400)[:5000], ("പാസ്‌വേഡ് Foo@1 " * 400)[:5000]])
def test_slow_texts_stay_under_half_a_second(text_):
    assert quickest(hide, text_) < 0.5
