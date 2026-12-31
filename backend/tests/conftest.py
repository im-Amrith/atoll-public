import contextlib
import itertools
import os
import secrets
import socket
import threading
import time
import uuid
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine, make_url, text
from sqlalchemy.exc import OperationalError

from atoll import db
from atoll.api import create_app

NAME = "ATOLL_TEST_DATABASE_URL"
ENV = Path(__file__).resolve().parents[2] / ".env"


def _find_url() -> URL | None:
    value = os.environ.get(NAME, "")
    if not value and ENV.is_file():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith(NAME + "="):
                value = line.split("=", 1)[1].strip()
    # A URL object hides its password when pytest prints it. A plain string would not.
    return make_url(value).set(drivername="postgresql+psycopg") if value else None


@pytest.fixture(scope="session")
def postgres():
    """An engine for the project's own Postgres test server."""
    url = _find_url()
    if url is None:
        pytest.skip(f"Postgres not tested: {NAME} is not set. Run scripts/testdb.py setup")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        engine.connect().close()
    except OperationalError:
        pytest.fail("The Postgres test server is not answering. Run: "
                    r".venv\Scripts\python scripts\testdb.py start", pytrace=False)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch):
    """A test that forgets its pretend model must never reach the real one."""
    monkeypatch.setattr("atoll.hosted.URL", "http://127.0.0.1:9/nowhere")


@pytest.fixture(autouse=True)
def quick_pins(request, monkeypatch):
    """The PIN hash is slow on purpose. Files that are not about PINs use a quick one. The rest use the real one."""
    if request.module.__name__ in ("test_cards", "test_privacy", "test_agents", "test_log", "test_attack", "test_joins", "test_ask", "test_imports", "test_models", "test_attack_2", "test_ripple", "test_clash", "test_attack_3", "test_handoff", "test_talk", "test_guard", "test_critic", "test_limits", "test_attack_5", "test_attack_4", "test_replay", "test_demo", "test_attack_7", "test_attack_7b", "test_crew", "test_demo_own", "test_attack_8"):
        monkeypatch.setattr("atoll.keys.PIN_COST", 2)


SITE = "http://127.0.0.1:8000"
PIN = "493817"


@pytest.fixture(scope="session")
def postgres_schema(postgres):
    """This run's own schema, so several test runs can use the server at once."""
    name = f"run_{uuid.uuid4().hex[:12]}"
    with postgres.begin() as c:
        c.execute(text(f"create schema {name}"))
    yield postgres.url.update_query_dict({"options": f"-csearch_path={name}"})
    with postgres.begin() as c:
        c.execute(text(f"drop schema {name} cascade"))


@pytest.fixture(params=["sqlite", "postgres"])
def engine(request, tmp_path):
    """The same test on both databases. Each test starts with empty tables."""
    if request.param == "sqlite":
        engine = db.connect(f"sqlite:///{(tmp_path / 'atoll.db').as_posix()}")
        yield engine
        engine.dispose()
        return
    engine = db.connect(request.getfixturevalue("postgres_schema"))
    with engine.begin() as c:
        names = ", ".join(f'"{t.name}"' for t in db.metadata.sorted_tables)
        c.execute(text(f"truncate {names}"))
    yield engine
    engine.dispose()


class Clock:
    """Time that a test can move. Milliseconds."""

    def __init__(self):
        self.now = 1_798_600_000_000

    def __call__(self) -> int:
        self.now += 1
        return self.now

    def forward(self, **parts):
        units = {"days": 86_400_000, "hours": 3_600_000, "minutes": 60_000, "seconds": 1000}
        self.now += int(sum(units[k] * v for k, v in parts.items()))


class Person:
    """One person in their own browser."""

    def __init__(self, world, name):
        self.world, self.name = world, name
        self.http = world.client(headers={"Origin": SITE}, client=("127.0.0.1", 50000))
        self.key = self.id = None

    def get(self, path):
        return self.http.get(path)

    def post(self, path, body=None, key=None, method="POST"):
        return self.http.request(method, path, json=body or {},
                                 headers={"Idempotency-Key": key or secrets.token_hex(8)})

    def ok(self, path, body=None, **more):
        response = self.post(path, body, **more)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response.json()

    def state(self):
        response = self.get("/api/state")
        assert response.status_code == 200, response.text
        return response.json()

    def enter(self, reply):
        self.key = reply["key"]
        self.ok("/api/pin", {"pin": PIN})
        self.id = self.state()["me"]["id"]
        return self

    def card(self, subject="Database", value="Postgres", shared=True, **more):
        body = {"type": "decision", "subject": subject, "value": value,
                "text": f"We use {value} for {subject}", "shared": shared, **more}
        return self.ok("/api/cards", body)["card"]

    def see(self, card_id):
        return self.get(f"/api/cards/{card_id}")

    def act(self, action, card, body=None, **more):
        """Act on the card exactly as this person last saw it."""
        return self.post(f"/api/cards/{card['id']}/{action}",
                         {"version": card["version"], **(body or {})}, **more)

    def agree(self, card, **more):
        replacing = [{"id": c["id"], "version": c["version"]} for c in card["would_replace"]]
        return self.act("agree", card, {"replacing": replacing}, **more)

    def agent(self, name="Claude", tool="claude-code", may_share=False):
        reply = self.ok("/api/agents", {"name": name, "tool": tool})
        if may_share:
            self.ok(f"/api/agents/{reply['agent']['id']}/sharing", {"allowed": True})
        return Agent(self.world, reply["key"], reply["agent"]["id"])


class Agent:
    """A scripted MCP client: plain JSON-RPC over HTTP, with one AI's key."""

    ids = itertools.count(1)

    def __init__(self, world, key, agent_id):
        self.key, self.id = key, agent_id
        self.http = world.client()
        self.headers = {"Authorization": f"Bearer {key}",
                        "Accept": "application/json, text/event-stream"}

    def rpc(self, method, params=None, path="/mcp"):
        return self.http.post(path, headers=self.headers, json={
            "jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params or {}})

    def call(self, tool, **arguments):
        """Returns (worked, text)."""
        response = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert response.status_code == 200, (response.status_code, response.text)
        body = response.json()
        assert "result" in body, body
        result = body["result"]
        return not result.get("isError", False), "".join(c["text"] for c in result["content"])

    def ok(self, tool, **arguments):
        worked, said = self.call(tool, **arguments)
        assert worked, said
        return said

    def share(self, subject="Database", value="Postgres", **more):
        import json
        return json.loads(self.ok("share_card", **{
            "type": "decision", "subject": subject, "value": value,
            "text": f"We use {value} for {subject}", **more}))

    def hook(self, event, **more):
        return self.http.post("/hook", headers=self.headers, json={"hook_event_name": event, **more})


class World:
    def __init__(self, engine):
        self.engine, self.clock = engine, Clock()
        self.app = create_app(engine=engine, secret="test-only-server-secret", clock=self.clock)
        self.store = self.app.state.store

    def client(self, **more) -> TestClient:
        """Shares one event loop for the whole test. A new one for each request uses up the local ports of Windows."""
        client = TestClient(self.app, base_url=SITE, **more)
        client.portal = getattr(self, "portal", None)
        return client

    def owner(self, name="Asha", team="Coconut"):
        person = Person(self, name)
        return person.enter(person.ok("/api/teams", {"team": team, "name": name}))

    def join(self, owner, name):
        person = Person(self, name)
        invite = owner.ok("/api/invites", {"name": name})["invite"]
        return person.enter(person.ok("/api/join", {"invite": invite}))

    def everything(self) -> str:
        """Every value in every table, as one string."""
        with self.engine.connect() as c:
            return "\n".join(repr(tuple(row)) for t in db.metadata.sorted_tables
                             for row in c.execute(t.select()))


@pytest.fixture
def world(engine):
    world = World(engine)
    with TestClient(world.app) as main:  # runs the app's start and stop code once
        world.portal = main.portal
        yield world


@pytest.fixture
def team(world):
    """Asha owns the team. Ravi and Meera joined."""
    world.asha = world.owner("Asha")
    world.ravi = world.join(world.asha, "Ravi")
    world.meera = world.join(world.asha, "Meera")
    return world


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def serving(app):
    """The app in a real uvicorn, where all requests share one set of threads. Its start code already ran."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off",
                                           timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started and thread.is_alive():
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(30)
