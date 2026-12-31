"""The crew of the demo, with a pretend model. Its rules: nothing is confirmed that the Critic did not pass, and nothing is shown that did not happen."""

import json
import re
import threading
import time

import httpx
import pytest
from conftest import Person
from sqlalchemy import inspect, select, text, update
from test_demo import find, stage, visitor  # noqa: F401
from test_helper import KEY

from atoll import access, crew, db, demo, helper, record
from atoll.crew import FILES

OK = {"verdict": "pass", "problems": []}


class Worker:
    """A model that does its work well, unless a test says otherwise for one kind of question."""

    def __init__(self, **other):
        self.other, self.asked, self.lock = other, [], threading.Lock()

    def __call__(self, request):
        body = json.loads(request.content)
        shape, words, rules = body["response_format"]["json_schema"]["schema"]["properties"], body["messages"][1]["content"], body["messages"][0]["content"]
        kind = "work" if "new_file" in shape else "holds" if "holds" in shape else "critic" if "verdict" in shape else "reply" if set(shape) == {"answer"} and "enum" not in shape["answer"] else "else"
        with self.lock:
            self.asked.append(kind)
            n = self.asked.count(kind)
        said = self.other.get(kind, getattr(self, kind))
        said = said(words + rules, n) if callable(said) else said
        if isinstance(said, Exception):
            raise said
        if isinstance(said, httpx.Response):
            return said
        return httpx.Response(200, json={"choices": [{"message": {"content": said if isinstance(said, str) else json.dumps(said)}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 300}})

    @staticmethod
    def file(words):
        return re.search(r"You keep one file: (\w+\.\w+)", words)[1]

    def work(self, words, n):
        new = (FILES / "after" / self.file(words)).read_text(encoding="utf-8").split("\n")
        return {"out_of_date": [{"line": 4, "why": "It names the old database."}], "plan": ["Use Postgres"], "new_file": new,
                "calls": [{"tool": "edit_file", "why": "The file named the old choice", "to": "", "text": ""}, {"tool": "confirm_change", "why": "Done", "to": "", "text": ""}]}

    holds = {"holds": "yes", "why": "One record works in Postgres too."}
    critic = OK
    reply = {"answer": "It is bookings-db."}
    other_ = {}

    def __getattr__(self, name):
        if name == "else":
            return {}
        raise AttributeError(name)


@pytest.fixture
def ready(stage, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ATOLL_HOSTED_MODELS", "adaption")
    monkeypatch.setenv("ADAPTION_API_KEY", KEY)
    monkeypatch.setattr(helper, "A_MINUTE", 1000)

    def use(model):
        stage.store.helper = helper.Helper(stage.store, httpx.Client(transport=httpx.MockTransport(model)))
        return model
    stage.use = use
    return stage


def rest(world, person, most=60):
    """Until neither the script nor an agent has anything to do."""
    team = person.state()["team"]["id"]
    for _ in range(most):
        more = demo.tick(world.store, team)
        end = time.monotonic() + 40
        while world.store.crew.busy:
            assert time.monotonic() < end, "an agent never comes to rest"
            time.sleep(.01)
        world.clock.forward(seconds=1)
        if not more and not demo.tick(world.store, team) and not world.store.crew.busy:
            return
    raise AssertionError("the team never comes to rest")


def change(person):
    person.ok_agree = person.agree(find(person, "Postgres"))
    assert person.ok_agree.status_code == 200
    plan = next(r for r in person.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    person.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    return plan["id"]


def object_to(person, why):
    card = find(person, "Postgres")
    person.ok(f"/api/cards/{card['id']}/object", {"version": card["version"], "reason": why})


def crew_of(person):
    return person.get("/api/crew").json()


def ripple_of(person, i):
    return next(r for r in person.get("/api/ripples").json()["ripples"] if r["id"] == i)


def run_of(person, file):
    return next(r for r in crew_of(person)["runs"] if r["file"] == file)


def flows(world):
    with world.engine.connect() as c:
        return c.scalar(text("SELECT count(*) FROM checkpoints WHERE thread_id LIKE 'crew-%'")) if inspect(c).has_table("checkpoints") else 0


def test_real_agents_do_the_work_and_only_then_confirm(ready):
    ready.use(Worker())
    asha = visitor(ready)
    before = {f["name"]: f["text"] for f in crew_of(asha)["files"]}
    assert len(before) == 3 and all("ongo" in x for x in before.values())
    i = change(asha)
    rest(ready, asha)
    now, it = crew_of(asha), ripple_of(asha, i)
    assert it["state"] == "done" and all(x["status"] == "confirmed" for x in it["items"] if x["group"] == "must")
    assert all("ongo" not in f["text"] for f in now["files"])
    assert len(now["runs"]) == 3 and {(r["state"], r["by"]) for r in now["runs"]} == {("done", "agents")}
    api = run_of(asha, "booking_api.py")
    assert [s["kind"] for s in api["steps"]] == ["get_brief", "found", "plan", "edit_file", "critic_code", "critic_model", "confirm_change"]
    assert api["before"] == before["booking_api.py"] and "psycopg" in api["after"] and api["calls"] == 2
    assert "try_action" in [s["kind"] for s in run_of(asha, "backup_guide.md")["steps"]]  # a rule asks for it: the guide empties a database
    assert asha.get("/api/log/check").json() == {"intact": True}
    assert asha.state()["demo"]["left"] == 20  # the visitor's own calls are not touched
    assert flows(ready) == 0
    with ready.engine.connect() as c:
        order = [(e.kind, e.detail) for e in c.execute(select(db.event).where(db.event.c.team_id == asha.state()["team"]["id"]).order_by(db.event.c.seq))]
        assert "psycopg" not in str(order)
        for r in now["runs"]:
            said = c.execute(select(db.event).where(db.event.c.other_id == r["id"]).order_by(db.event.c.seq)).all()
            passed = next(e.seq for e in said if e.detail == "critic_model")
            word = c.scalar(select(db.event.c.seq).where(db.event.c.kind == "change_confirmed", db.event.c.seq > passed, db.event.c.agent_id == r["agent_id"]).order_by(db.event.c.seq))
            assert word


def test_agents_that_do_not_wait_for_each_other_work_at_the_same_time(ready):
    door, came = threading.Barrier(2, timeout=20), set()

    def work(words, n):
        file = Worker.file(words)
        if file != "booking_api.py" and file not in came:  # that one waits for a decision that Ravi looks after
            came.add(file)
            door.wait()  # two agents are here at once, or this breaks
        return Worker().work(words, n)
    ready.use(Worker(work=work))
    asha = visitor(ready)
    i = change(asha)
    rest(ready, asha)
    assert not door.broken and ripple_of(asha, i)["state"] == "done"


@pytest.mark.parametrize("critic", ["code", "model"])
def test_refused_work_is_never_confirmed(ready, critic):
    def bad(words, n):
        said = Worker().work(words, n)
        return said | {"new_file": [*said["new_file"], "MongoDB"]} if critic == "code" else said
    no = lambda words, n: {"verdict": "fail", "problems": [{"quote": "x", "why": "It cannot work."}]} if "<new_file>" in words else OK
    ready.use(Worker(work=bad) if critic == "code" else Worker(critic=no))
    asha = visitor(ready)
    before = {f["name"]: f["text"] for f in crew_of(asha)["files"]}
    i = change(asha)
    rest(ready, asha)
    now = crew_of(asha)
    files = [r for r in now["runs"] if r["file"]]
    assert files and all(r["state"] == "person" and r["waits"] and r["tries"] == 3 for r in files)
    assert all("three times" in r["reason"] for r in files)
    assert {f["name"]: f["text"] for f in now["files"]} == before
    done = {x["part"] for x in ripple_of(asha, i)["items"] if x["status"] == "confirmed"}
    assert not done & {r["part"] for r in files} and ripple_of(asha, i)["state"] == "running"
    # a person lets one try again, and now it works
    ready.use(Worker())
    one = files[0]
    asha.ok(f"/api/crew/{one['id']}/again")
    rest(ready, asha)
    assert next(r for r in crew_of(asha)["runs"] if r["id"] == one["id"])["state"] == "done"
    assert asha.get("/api/log/check").json() == {"intact": True}


def test_the_agent_gets_the_reason_and_corrects_itself(ready):
    seen = []

    def work(words, n):
        said = Worker().work(words, n)
        if Worker.file(words) == "desk_help.md":
            seen.append("still there" in words)
            if len(seen) == 1:
                return said | {"new_file": [*said["new_file"], "Ask the MongoDB people."]}
        return said
    ready.use(Worker(work=work))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    run = run_of(asha, "desk_help.md")
    assert seen == [False, True] and run["state"] == "done" and run["tries"] == 1
    assert [s["ok"] for s in run["steps"] if s["kind"].startswith("critic")] == [False, True, True]


@pytest.mark.parametrize("fault", ["timeout", "broken", "server error", "wrong shape"])
def test_without_a_working_model_the_script_finishes_and_says_so(ready, fault):
    what = {"timeout": httpx.ReadTimeout("slow"), "broken": '{"plan": ["', "server error": httpx.Response(500), "wrong shape": {"calls": []}}[fault]
    ready.use(Worker(work=what, holds=what))
    asha = visitor(ready)
    i = change(asha)
    rest(ready, asha)
    runs = crew_of(asha)["runs"]
    assert ripple_of(asha, i)["state"] == "done" and {r["by"] for r in runs} == {"script"}
    assert all("No AI did this work" in next(s for s in r["steps"] if s["kind"] == "script")["said"] for r in runs)
    assert all(sum(s["kind"] == "model_failed" for s in r["steps"]) == 3 for r in runs)
    assert all("ongo" not in f["text"] for f in crew_of(asha)["files"])


def test_too_many_calls_is_waited_for(ready, monkeypatch):
    monkeypatch.setattr(crew.Crew, "think", crew.Crew.think)
    ready.use(Worker(critic=lambda words, n: httpx.Response(429, headers={"retry-after": "1"}) if n == 1 else OK))
    asha = visitor(ready)
    i = change(asha)
    rest(ready, asha)
    assert ripple_of(asha, i)["state"] == "done" and {r["by"] for r in crew_of(asha)["runs"]} == {"agents"}


def test_no_model_at_all_is_the_script_and_a_change_it_does_not_know_goes_to_a_person(stage):  # noqa: F811
    asha = visitor(stage)
    i = change(asha)
    rest(stage, asha)
    assert ripple_of(asha, i)["state"] == "done" and {r["by"] for r in crew_of(asha)["runs"]} == {"script"}
    new = asha.card("Refund time", "30 days", replaces=find(asha, "14 days")["id"])
    assert asha.agree(new).status_code == 200
    plan = next(r for r in asha.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    rest(stage, asha)
    runs = [r for r in crew_of(asha)["runs"] if r["ripple"] == plan["id"] and r["file"]]
    assert runs and {r["state"] for r in runs} == {"person"} and all("still says" in r["reason"] for r in runs)
    assert asha.post(f"/api/crew/{runs[0]['id']}/again").json()["code"] == "crew_off"


def test_the_calls_of_a_copy_and_the_day_are_limited(ready, monkeypatch):
    model = ready.use(Worker())
    ready.store.helper.crew_calls = 4
    asha = visitor(ready)
    i = change(asha)
    rest(ready, asha)
    runs = crew_of(asha)["runs"]
    assert len(model.asked) <= 4 and ripple_of(asha, i)["state"] == "done" and "script" in {r["by"] for r in runs}
    assert "used up" in crew_of(asha)["why_off"]


def test_an_agent_asks_another_one_with_the_real_tools(ready):
    def work(words, n):
        said = Worker().work(words, n)
        if Worker.file(words) == "backup_guide.md" and "It is bookings-db." not in words:
            return {"out_of_date": [], "plan": ["Ask"], "new_file": [], "calls": [{"tool": "ask_agent", "why": "I need the address", "to": "Ravi's Codex", "text": "What is the address?"}]}
        return said
    ready.use(Worker(work=work))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    run = run_of(asha, "backup_guide.md")
    steps = {s["kind"]: s for s in run["steps"]}
    assert run["state"] == "done" and steps["reply"]["agent"] == "Ravi’s Codex" and "bookings-db" in steps["reply"]["said"]
    with ready.engine.connect() as c:
        assert {"ask", "reply"} <= set(c.scalars(select(db.message.c.kind).where(db.message.c.text.in_(("What is the address?", "It is bookings-db.")))))


def test_an_agent_that_never_finishes_goes_to_a_person(ready):
    ready.use(Worker(work={"out_of_date": [], "plan": [], "new_file": [], "calls": [{"tool": "find_decision", "why": "x", "to": "", "text": "Which database?"}]}))
    ready.store.helper.crew_calls = 500
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    assert all(r["state"] == "person" and "turns" in r["reason"] for r in crew_of(asha)["runs"] if r["file"])


@pytest.mark.parametrize("holds, critic, state", [("no", OK, "person"), ("yes", {"verdict": "fail", "problems": []}, "person"), ("yes", OK, "done")])
def test_an_agents_own_fact_is_checked_and_never_changed(ready, holds, critic, state):
    ready.use(Worker(holds={"holds": holds, "why": "Because."}, critic=lambda words, n: critic if "<card>" in words else OK))
    asha = visitor(ready)
    s = asha.state()
    who = next(a for a in s["agents"] if a["name"] == "Asha’s Claude")
    fact, _ = record.add_card(ready.store, access.Viewer(s["team"]["id"], asha.id, who["id"]), {
        "type": "fact", "subject": "Reading speed", "value": "2 ms", "text": "One booking is read in 2 ms.", "reason": "", "proof": "", "relies_on": [find(asha, "MongoDB")["id"]], "replaces": None}, True, "k" * 20)
    i = change(asha)
    rest(ready, asha)
    part = next(x for x in ripple_of(asha, i)["items"] if x["id"] == fact["id"])
    run = next(r for r in crew_of(asha)["runs"] if r["part"] == part["part"])
    assert run["state"] == state and run["file"] is None and (part["status"] == "confirmed") == (state == "done")
    assert find(asha, "2 ms")["text"] == "One booking is read in 2 ms."


def test_an_objection_in_the_middle_stops_the_agents(ready):
    asha, team = None, None
    done = threading.Event()

    def work(words, n):
        if not done.is_set():
            done.set()
            object_to(asha, "Wait")
        return Worker().work(words, n)
    ready.use(Worker(work=work))
    asha = visitor(ready)
    i = change(asha)
    rest(ready, asha)
    it = ripple_of(asha, i)
    assert it["paused"] and not [f for f in crew_of(asha)["files"] if "ongo" not in f["text"]]
    assert {r["state"] for r in crew_of(asha)["runs"] if r["file"]} <= {"stopped", "done"}


def test_a_restart_in_the_middle_goes_on_from_the_saved_step(ready):
    asha, stop = None, threading.Event()

    def critic(words, n):
        if not stop.is_set():
            stop.set()
            ready.store.crew.stopping.set()  # the server is told to stop while an answer is on its way
        return OK
    model = ready.use(Worker(critic=critic))
    asha = visitor(ready)
    i = change(asha)
    demo.tick(ready.store, asha.state()["team"]["id"])
    end = time.monotonic() + 20
    while ready.store.crew.busy and time.monotonic() < end:
        time.sleep(.01)
    assert stop.is_set() and ripple_of(asha, i)["state"] == "running" and flows(ready) > 0
    first = {r["id"]: [s["id"] for s in r["steps"]] for r in crew_of(asha)["runs"]}
    crew.begin(ready.store)
    from atoll import imports
    imports._drop_flows(ready.store, set())
    assert flows(ready) > 0  # saved flows of the crew are not swept away with old imports
    assert not demo.tick(ready.store, asha.state()["team"]["id"]) or True
    ready.clock.forward(minutes=1)  # the old server gave no sign of life since
    rest(ready, asha)
    assert ripple_of(asha, i)["state"] == "done"
    for r in crew_of(asha)["runs"]:
        assert [s["id"] for s in r["steps"]][:len(first.get(r["id"], []))] == first.get(r["id"], [])  # nothing done before was done again
        assert sum(s["kind"] == "get_brief" for s in r["steps"]) == 1
    assert flows(ready) == 0 and model


def test_another_server_that_is_still_at_it_is_left_alone(ready):
    model = ready.use(Worker())
    asha = visitor(ready)
    change(asha)
    ready.store.crew.pool.submit = lambda *a: None  # it claims the parts and then seems to work
    team = asha.state()["team"]["id"]
    demo.tick(ready.store, team)
    crew.begin(ready.store)
    demo.tick(ready.store, team)
    assert not ready.store.crew.busy and not model.asked
    ready.clock.forward(minutes=1)
    rest(ready, asha)
    assert {r["state"] for r in crew_of(asha)["runs"]} == {"done"}


def test_leaving_in_the_middle_leaves_nothing(ready):
    from test_attack_7 import left_behind
    asha, gone = None, threading.Event()

    def work(words, n):
        if not gone.is_set():
            gone.set()
            asha.ok("/api/signout")
        return Worker().work(words, n)
    ready.use(Worker(work=work))
    asha = visitor(ready)
    team = asha.state()["team"]["id"]
    change(asha)
    demo.tick(ready.store, team)
    end = time.monotonic() + 40
    while ready.store.crew.busy and time.monotonic() < end:
        time.sleep(.01)
    assert gone.is_set() and left_behind(ready, team) == {} and flows(ready) == 0
    assert "psycopg" not in ready.everything()


def test_turning_the_change_back_puts_the_files_back(ready):
    ready.use(Worker())
    asha = visitor(ready)
    before = {f["name"]: f["text"] for f in crew_of(asha)["files"]}
    change(asha)
    rest(ready, asha)
    assert any("ongo" not in f["text"] for f in crew_of(asha)["files"])
    object_to(asha, "Too early")
    assert asha.act("settle", find(asha, "Postgres"), {"keep": False}).status_code == 200
    rest(ready, asha)
    assert {f["name"]: f["text"] for f in crew_of(asha)["files"]} == before


def test_the_key_of_a_crew_agent_is_not_stored_and_a_real_team_has_no_crew(ready):
    ready.use(Worker())
    asha = visitor(ready)
    with ready.engine.connect() as c:
        ids = list(c.scalars(select(db.agent.c.id)))
    assert not any(crew.key_of(ready.store, x) in ready.everything() for x in ids)
    real = Person(ready, "Asha")
    real.ok("/api/teams", {"team": "Coconut", "name": "Asha"})
    assert crew_of(real) == {"on": False, "why_off": "", "model": "", "files": [], "runs": []}
    change(asha)
    rest(ready, asha)
    assert real.post(f"/api/crew/{crew_of(asha)['runs'][0]['id']}/again").status_code == 404
    other = visitor(ready)
    assert other.post(f"/api/crew/{crew_of(asha)['runs'][0]['id']}/again").status_code == 404 and crew_of(other)["runs"] == []


def test_a_risky_step_that_atoll_stopped_needs_a_person_in_the_file(ready, monkeypatch):
    seen = []
    monkeypatch.setattr(crew.Crew, "_try", lambda self, x, why, words: self.step(x, "try_action", why, "Ask your person first.", False) or True)

    def work(words, n):
        said = Worker().work(words, n)
        if Worker.file(words) == "backup_guide.md":
            seen.append("does not say that a person must agree" in words)
            if len(seen) < 3:
                said["new_file"] = [x.replace("A person must agree first. Then empty", "Empty") for x in said["new_file"]]
        return said
    ready.use(Worker(work=work))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    run = run_of(asha, "backup_guide.md")
    assert seen[:3] == [False, False, True] and run["state"] == "done" and "A person must agree first" in run["after"]


def test_many_calls_at_once_do_not_block_each_other(ready):
    from concurrent.futures import ThreadPoolExecutor
    ready.use(Worker())
    asha = visitor(ready)
    s = asha.state()
    who = next(a for a in s["agents"] if a["name"] == "Ravi’s Codex")
    with ready.engine.connect() as c:
        owner = c.scalar(select(db.agent.c.owner_id).where(db.agent.c.id == who["id"]))
    h, viewer = ready.store.helper, access.Viewer(s["team"]["id"], owner, who["id"])
    h.crew_calls = 1000

    def one(_):
        for _ in range(25):
            h._settle(h._reserve(viewer, 10), 5)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, range(6)))
    with ready.engine.connect() as c:
        assert {(r.calls, r.cost) for r in c.execute(select(db.helper_use))} == {(150, 750)}


def test_new_code_that_moves_money_waits_for_a_person(ready):
    def work(words, n):
        said = Worker().work(words, n)
        if Worker.file(words) == "booking_api.py":
            said["new_file"] = [x.replace("import stripe", "import paypal").replace("stripe.Refund.create(payment_intent=payment)", 'paypal.refund(payment, currency="USD")') for x in said["new_file"]]
        return said
    ready.use(Worker(work=work))
    asha = visitor(ready)
    old = next(f["text"] for f in crew_of(asha)["files"] if f["name"] == "booking_api.py")
    change(asha)
    rest(ready, asha)
    run = run_of(asha, "booking_api.py")
    assert run["state"] == "person" and "paypal" in run["reason"]
    assert next(f["text"] for f in crew_of(asha)["files"] if f["name"] == "booking_api.py") == old


def test_the_page_hears_when_an_agent_waits_for_the_model(ready, monkeypatch):
    from atoll import helper
    ready.use(Worker())
    full = [True]
    usual = helper.Helper.turn
    monkeypatch.setattr(helper.Helper, "turn", lambda self: 5.0 if full[0] else usual(self))
    asha = visitor(ready)
    change(asha)
    demo.tick(ready.store, asha.state()["team"]["id"])
    until = time.monotonic() + 15
    while not any(r["queued"] for r in crew_of(asha)["runs"]):
        assert time.monotonic() < until
        demo.tick(ready.store, asha.state()["team"]["id"])
        time.sleep(0.05)
    full[0] = False
    rest(ready, asha)
    assert all(r["state"] == "done" and not r["queued"] for r in crew_of(asha)["runs"])


@pytest.mark.parametrize("model", [False, True])
def test_a_script_confirms_nothing_that_it_was_not_written_for(ready, model):
    """In the fourth drill the file did not name the old choice, and the script said that all is well. The new decision asked for more."""
    ready.use(Worker(work="{", holds="{"))
    if not model:
        ready.store.helper.crew_calls = 0
    asha = visitor(ready)
    old = find(asha, "One record for each booking")
    assert asha.agree(asha.card(old["subject"], "One record for each booking, with the time it was made", replaces=old["id"])).status_code == 200
    plan = next(r for r in asha.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    rest(ready, asha)
    runs = crew_of(asha)["runs"]
    assert runs and not [r for r in runs if r["state"] == "done"]


@pytest.mark.parametrize("stubborn", [False, True])
def test_an_agent_that_only_describes_a_risky_step_does_not_stop_for_it(ready, stubborn):
    asked = []

    def work(words, n):
        said = Worker().work(words, n)
        if Worker.file(words) == "backup_guide.md" and (stubborn or not asked):
            asked.append(words)
            said["calls"] = [said["calls"][0], {"tool": "ask_person", "why": "x", "to": "", "text": "May I empty the database?"}]
        return said
    ready.use(Worker(work=work))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    run = run_of(asha, "backup_guide.md")
    assert run["state"] == ("person" if stubborn else "done") and len(asked) == (2 if stubborn else 1)
    assert [s["ok"] for s in run["steps"] if s["kind"] == "ask_person"] == ([False, True] if stubborn else [False])
