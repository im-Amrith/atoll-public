"""The demo: a visitor's own copy of a made-up team, without a PIN, and with no way out of it."""

import json
import re
import secrets
from datetime import UTC, datetime

import httpx
import pytest
from conftest import Person
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from atoll import db, demo, helper
from atoll.api import create_app
from test_helper import KEY, Pretend, choose

HOUR = 3_600_000


@pytest.fixture
def stage(world):
    """Nothing in the demo moves by itself, so that each test decides when."""
    world.store.demo.pace = 1e9
    return world


def visitor(world, **headers):
    person = Person(world, "Asha")
    person.http.headers.update(headers)
    assert person.post("/api/demo", {}, key=secrets.token_hex(12)).status_code == 200
    person.id = person.state()["me"]["id"]
    return person


def find(person, value, status=None):
    return next(c for c in person.state()["cards"] if c["value"] == value and status in (None, c["status"]))


def play(world, person, most=80):
    team, n = person.state()["team"]["id"], 0
    while demo.tick(world.store, team):
        n += 1
        world.clock.forward(seconds=2)
        assert n < most, "the simulated team never comes to rest"
    return n


def teams(world):
    with world.engine.connect() as c:
        return list(c.scalars(select(db.team.c.id)))


# The one exception to the PIN

def test_a_visitor_agrees_without_a_pin_and_a_real_owner_cannot(stage):
    asha = visitor(stage)
    assert asha.agree(find(asha, "Postgres")).status_code == 200
    real = Person(stage, "Asha")
    real.ok("/api/teams", {"team": "Coconut", "name": "Asha"})
    card = real.card()
    assert real.agree(card).json()["code"] == "no_pin"
    real.ok("/api/pin", {"pin": "493817"})
    stage.clock.forward(minutes=31)
    assert real.agree(card).json()["code"] == "pin_needed"


def test_nothing_a_real_team_sends_makes_it_a_demo(stage):
    real = Person(stage, "Asha")
    real.ok("/api/teams", {"team": demo_name(), "name": "Asha", "demo_until": 9_999_999_999_999, "demo": True})
    real.http.headers["Idempotency-Key"] = "x"
    assert real.post("/api/demo", {"fresh": True}, key="k" * 24).json()["code"] == "signed_in"
    assert real.post("/api/pin/check", {"pin": "1", "demo_until": 1}).status_code == 409
    assert real.state()["demo"] is None
    with stage.engine.connect() as c:
        assert list(c.scalars(select(db.team.c.demo_until))) == [None]


def demo_name():
    from atoll.demo_story import TEAM
    return TEAM


def test_the_signed_in_person_of_a_real_team_is_not_signed_out_by_the_demo(stage):
    real = stage.owner()
    assert real.post("/api/demo", {}, key="k" * 24).status_code == 409
    assert real.state()["team"]["name"] == "Coconut"


# No way out

def test_what_reaches_the_world_is_shut(stage):
    asha = visitor(stage)
    ravi = next(p for p in asha.state()["people"] if p["name"] == "Ravi")
    for path, body in (("/api/invites", {"name": "Zoe"}), (f"/api/people/{ravi['id']}/invite", {}), ("/api/agents", {"name": "X", "tool": "claude-code"}),
                       ("/api/imports/github", {"repository": "a/b"}), ("/api/reviews", {"address": "https://github.com/a/b/pull/1"}),
                       ("/api/pin", {"pin": "493817"}), ("/api/pin/check", {"pin": "493817"})):
        assert asha.post(path, body).json()["code"] == "demo", path
    with stage.engine.connect() as c:
        assert not c.execute(select(db.invite)).first()


def test_two_copies_and_a_real_team_never_see_each_other(stage):
    a, b, real = visitor(stage), visitor(stage), stage.owner()
    mine, theirs = a.state(), b.state()
    assert mine["team"]["id"] != theirs["team"]["id"]
    assert not {c["id"] for c in mine["cards"]} & {c["id"] for c in theirs["cards"]}
    assert not {e["id"] for e in mine["events"]} & {e["id"] for e in theirs["events"]}
    card, own = find(a, "Postgres"), real.card()
    for one, other in ((b, card), (real, card), (a, own)):
        assert one.see(other["id"]).status_code == 404
        assert one.act("object", other, {"reason": "no"}).status_code == 404
    a.ok("/api/agents/" + mine["agents"][0]["id"] + "/stop")
    assert b.state()["agents"][0]["state"] != "stopped"


def test_no_key_of_a_simulated_ai_exists_anywhere(stage):
    said = visitor(stage).state()
    assert not re.search(r"atl_[a-z]_", json.dumps(said) + stage.everything() + demo.TEMPLATE.read_text(encoding="utf-8"))


# A copy

def test_a_copy_is_whole_and_its_log_adds_up(stage):
    asha = visitor(stage)
    state = asha.state()
    assert asha.get("/api/log/check").json() == {"intact": True}
    assert len(state["cards"]) >= 20 and len(state["agents"]) == 5 and sum(p["left"] for p in state["people"]) == 1
    assert state["demo"]["until"] - state["now"] <= 2 * HOUR and state["me"]["owner"]
    times = [e["at"] for e in state["events"]]
    assert max(times) <= state["now"] and state["now"] - max(times) < 120_000
    assert sum(a["state"] == "active" for a in state["agents"]) >= 3
    with stage.engine.connect() as c:  # its hashes are its own
        first, second = (c.execute(select(db.event).where(db.event.c.team_id == t)).all() for t in (state["team"]["id"], visitor(stage).state()["team"]["id"]))
    assert not {e.item_hash for e in first if e.item_hash} & {e.item_hash for e in second}


def test_the_prepared_file_tells_the_story_as_it_is_now():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import make_demo

    def words(text):
        t = json.loads(text)["tables"]
        by = {c["id"]: c["subject"] + c["value"] for c in t["card"]}
        return [[(e["kind"], by.get(e["card_id"])) for e in t["event"]], [[c[k] for k in ("subject", "value", "text", "reason", "proof", "status")] for c in t["card"]],
                [w["text"] for w in t["work"]], [m["text"] for m in t["message"]], sorted(t), sorted(t["card"][0]), sorted(t["team"][0])]
    assert words(make_demo.make()) == words(demo.TEMPLATE.read_text(encoding="utf-8")), "run scripts/make_demo.py"


def test_the_same_request_and_a_second_press_give_the_same_copy(stage):
    asha = Person(stage, "Asha")
    asha.ok("/api/demo", {}, key="a" * 24)
    first = asha.state()["team"]["id"]
    lost = Person(stage, "Asha")  # the answer was lost, so this browser has no cookie
    lost.ok("/api/demo", {}, key="a" * 24)
    assert lost.state()["team"]["id"] == first
    asha.ok("/api/demo", {}, key="b" * 24)
    assert asha.state()["team"]["id"] == first and len(teams(stage)) == 1


def test_a_fresh_copy_takes_the_place_of_the_old_one(stage):
    asha = visitor(stage)
    old = asha.state()["team"]["id"]
    asha.ok("/api/demo", {"fresh": True}, key="c" * 24)
    assert teams(stage) == [asha.state()["team"]["id"]] != [old]


# It ends

def test_after_two_hours_it_is_closed_and_every_row_is_deleted(stage):
    real = stage.owner()
    asha = visitor(stage)
    team = asha.state()["team"]["id"]
    asha.ok("/api/imports/text", {"text": "Asha: we take the blue door.", "name": "x"})
    stage.clock.forward(hours=1, minutes=59)
    assert asha.get("/api/state").status_code == 200
    stage.clock.forward(minutes=2)
    assert asha.get("/api/state").json()["code"] == "signed_out"
    assert asha.agree(find_nothing()).json()["code"] == "signed_out"
    demo.sweep(stage.store)
    with stage.engine.connect() as c:
        for t in db.metadata.sorted_tables:
            column = t.c.id if t is db.team else t.c.team_id
            assert not c.execute(select(t).where(column == team)).first(), t.name
    assert real.state()["team"]["name"] == "Coconut"


def find_nothing():
    return {"id": "0" * 16, "version": "0" * 16, "would_replace": []}


def test_a_restart_keeps_a_copy_that_runs_and_deletes_one_that_ended(stage):
    old = visitor(stage)
    stage.clock.forward(hours=1)
    new = visitor(stage)
    stage.clock.forward(hours=1, minutes=1)
    with TestClient(create_app(engine=stage.engine, secret="test-only-server-secret", clock=stage.clock)):
        pass
    assert teams(stage) == [new.state()["team"]["id"]] and old.get("/api/state").status_code == 401


# Limits

def test_ten_copies_an_hour_for_one_address(stage):
    for _ in range(demo.EACH):
        visitor(stage)
    more = Person(stage, "Asha")
    refused = more.post("/api/demo", {}, key="d" * 24)
    assert refused.status_code == 429 and refused.json()["code"] == "demo_often"
    stage.clock.forward(minutes=61)
    assert more.post("/api/demo", {}, key="e" * 24).status_code == 200


def test_the_address_comes_from_the_proxy_only_on_the_hosted_site(stage):
    for n in range(demo.EACH):  # on this computer nobody can pretend to be somewhere else
        visitor(stage, **{"cf-connecting-ip": f"203.0.113.{n}", "x-forwarded-for": f"203.0.113.{n}"})
    assert Person(stage, "x").http.post("/api/demo", json={}, headers={"Idempotency-Key": "f" * 24, "cf-connecting-ip": "198.51.100.1"}).status_code == 429
    stage.app.state.hosted = True
    for n in range(demo.EACH):  # one block of the long addresses is one visitor, and a header that anybody can send changes nothing
        visitor(stage, **{"cf-connecting-ip": f"2001:db8:1:1::{n + 1}", "x-forwarded-for": f"10.1.1.{n}"})
    late = lambda ip: Person(stage, "x").http.post("/api/demo", json={}, headers={"Idempotency-Key": secrets.token_hex(12), "cf-connecting-ip": ip}).status_code
    assert late("2001:db8:1:1::ffff") == 429 and late("2001:db8:1:2::1") == 200 and late("203.0.113.9") == 200
    assert "203.0.113" not in stage.everything() and "2001:db8" not in stage.everything()


def test_thirty_copies_at_once_then_it_says_when_the_next_is_free(stage, monkeypatch):
    monkeypatch.setattr(demo, "COPIES", 2)
    visitor(stage), visitor(stage)
    third = Person(stage, "Asha")
    said = third.post("/api/demo", {}, key="g" * 24)
    assert said.status_code == 429 and said.json()["code"] == "demo_full" and "120 minutes" in said.json()["message"]
    stage.clock.forward(hours=2, minutes=1)
    assert third.post("/api/demo", {}, key="g" * 24).status_code == 200


def test_one_copy_cannot_fill_the_database(stage, monkeypatch):
    asha = visitor(stage)
    assert asha.post("/api/imports/text", {"text": "a b " * 30_000, "name": "x"}).status_code == 413
    said = [asha.post("/api/cards", {"type": "fact", "subject": f"S{n}", "text": "x"}).status_code for n in range(demo.CHANGES + 5)]
    assert 429 in said
    stage.clock.forward(minutes=2)
    monkeypatch.setattr(demo, "MOST_EVENTS", 5)
    assert asha.post("/api/cards", {"type": "fact", "subject": "S", "text": "x"}).json()["code"] == "demo_used_up"


# The simulated team

def test_the_ripple_reaches_everybody_in_order_and_only_through_real_events(stage):
    asha = visitor(stage)
    asha.ok(f"/api/cards/{find(asha, 'Postgres')['id']}/agree", {"version": find(asha, "Postgres")["version"], "replacing": [{"id": c["id"], "version": c["version"]} for c in find(asha, "Postgres")["would_replace"]]})
    assert not demo.tick(stage.store, asha.state()["team"]["id"])  # nobody moves before the visitor told them
    plan = asha.get("/api/ripples").json()["ripples"][0]
    must = [x for x in plan["items"] if x["group"] == "must"]
    assert len(must) == 5 and len({x["agent_id"] for x in must if x["agent_id"]}) == 3 and max(x["step"] for x in must) == 3
    assert not any(x["mine"] and not x["agent_id"] for x in must)  # nothing waits for the visitor
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    play(stage, asha)
    done = asha.get("/api/ripples").json()["ripples"][0]
    assert done["state"] == "done" and {x["status"] for x in done["items"] if x["group"] == "must"} == {"confirmed"}
    with stage.engine.connect() as c:
        e = db.event.c
        order = [x.card_id or x.work_id for x in c.execute(select(db.event).where(e.kind == "change_confirmed", e.other_id == plan["card"]["id"]).order_by(e.seq))]
    named = {x["name"]: x["id"] for x in must}
    assert len(order) == 5 and all(order.index(named[n]) < order.index(x["id"]) for x in must for n in x["after"])
    assert asha.get("/api/log/check").json() == {"intact": True}


def test_no_simulated_step_ever_agrees_or_confirms_for_the_visitor(stage):
    asha = visitor(stage)
    old = asha.card("Night shift", "Two people")
    asha.agree(old)
    asha.card("Desk plan", "Two desks", relies_on=[old["id"]])
    new = asha.card("Night shift", "One person", replaces=old["id"])
    asha.agree(new)
    before = {c["id"]: c["status"] for c in asha.state()["cards"]}
    plan = next(r for r in asha.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    play(stage, asha)
    after = next(r for r in asha.get("/api/ripples").json()["ripples"] if r["id"] == plan["id"])
    assert after["state"] == "running" and next(x for x in after["items"] if x["group"] == "must")["can_confirm"]
    assert {c["id"]: c["status"] for c in asha.state()["cards"]} == before


def test_an_objection_holds_the_simulated_team_and_a_correction_brings_it_back(stage):
    asha = visitor(stage)
    asha.agree(find(asha, "Postgres"))
    plan = asha.get("/api/ripples").json()["ripples"][0]
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    team = asha.state()["team"]["id"]
    for _ in range(5):
        demo.tick(stage.store, team)
    asha.act("object", find(asha, "Postgres"), {"reason": "Not before the launch"})
    play(stage, asha)
    assert {x["status"] for x in asha.get("/api/ripples").json()["ripples"][0]["items"] if x["status"] != "not_told" and x["group"] == "must"} <= {"on_hold", "confirmed"}
    asha.act("settle", find(asha, "Postgres"), {"keep": False})
    play(stage, asha)
    assert find(asha, "MongoDB")["in_force"]
    assert asha.get("/api/ripples").json()["ripples"][0]["state"] == "done"


def test_a_simulated_ai_takes_the_waiting_chat_and_passes_in_the_second_round(stage):
    asha = visitor(stage)
    move = asha.get("/api/handoffs").json()["handoffs"][0]
    assert move["state"] == "open"
    asha.ok(f"/api/demo/take/{move['id']}")
    play(stage, asha)
    move = asha.get("/api/handoffs").json()["handoffs"][0]
    assert move["state"] == "done" and move["passed"] and len(move["scores"]) == 2 and move["scores"][0] == move["scores"][1] - 2


def test_a_real_team_has_no_simulated_ai(stage):
    real = stage.owner()
    real.agent()
    card = real.card()
    made = real.ok("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [card["id"]]})
    assert real.post(f"/api/demo/take/{made['id']}").status_code == 404
    team = real.state()["team"]["id"]
    stage.store.demo.wake(team)
    assert team not in stage.store.demo.waiting and not demo.tick(stage.store, team)


def test_it_runs_by_itself(world):
    import time
    world.store.demo.pace = 0.01
    asha = visitor(world)
    asha.agree(find(asha, "Postgres"))
    plan = asha.get("/api/ripples").json()["ripples"][0]
    asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    for _ in range(200):
        if asha.get("/api/ripples").json()["ripples"][0]["state"] == "done":
            break
        time.sleep(0.1)
    assert asha.get("/api/ripples").json()["ripples"][0]["state"] == "done"


# The hosted model

@pytest.fixture
def model(stage, monkeypatch):
    monkeypatch.setenv("ATOLL_HOSTED_MODELS", "adaption")
    monkeypatch.setenv("ADAPTION_API_KEY", KEY)

    def use(pretend):
        stage.store.helper = helper.Helper(stage.store, httpx.Client(transport=httpx.MockTransport(pretend)))
        return pretend
    stage.use = use
    return stage


def test_the_model_is_on_in_a_copy_and_stops_after_twenty_calls(model):
    pretend = model.use(Pretend(choose("Payments")))
    asha = visitor(model)
    ask = lambda: asha.ok("/api/ask", {"question": "How do guests pay us?"})["helped"]
    assert asha.state()["demo"]["left"] == 20
    assert [ask() for _ in range(22)] == ["Adaption"] * 20 + [""] * 2
    assert len(pretend.sent) == 20 and asha.state()["demo"]["left"] == 0
    asha.ok("/api/demo", {"fresh": True}, key="h" * 24)
    assert ask() == "Adaption"


def test_the_demo_and_real_teams_never_use_up_each_others_money(model, monkeypatch):
    monkeypatch.setenv("ATOLL_DEMO_DAY_DOLLARS", "0")
    model.use(Pretend(choose("Payments")))
    asha, real = visitor(model), model.owner()
    real.ok("/api/helper", {"allowed": True})
    real.card("Payments", "Stripe")
    assert asha.ok("/api/ask", {"question": "How do guests pay?"})["helped"] == "" and asha.state()["demo"]["day_over"]
    assert real.ok("/api/ask", {"question": "How do guests pay?"})["helped"] == "Adaption"
    monkeypatch.setenv("ATOLL_DEMO_DAY_DOLLARS", "1")
    monkeypatch.setenv("ATOLL_HELPER_DAY_DOLLARS", "0")
    model.use(Pretend(choose("Payments")))
    assert asha.ok("/api/ask", {"question": "How do guests pay?"})["helped"] == "Adaption" and not asha.state()["demo"]["day_over"]
    assert real.ok("/api/ask", {"question": "How do guests pay?"})["helped"] == ""
    day = datetime.fromtimestamp(model.clock.now / 1000, UTC).strftime("%Y-%m-%d")
    with model.engine.connect() as c:
        assert c.scalar(select(db.helper_use.c.calls).where(db.helper_use.c.id == f"demo {day}")) == 1


def test_the_money_of_all_copies_stays_spent_when_a_copy_is_deleted(model):
    model.use(Pretend(choose("Payments"), tokens=(1_000_000, 1)))
    asha = visitor(model)
    asha.ok("/api/ask", {"question": "How do guests pay?"})
    asha.ok("/api/demo", {"fresh": True}, key="i" * 24)
    with model.engine.connect() as c:
        assert c.scalar(select(db.helper_use.c.cost).where(db.helper_use.c.team_id == "demo")) > 50_000_000


def test_the_model_compares_only_a_few_cards_by_itself(model):
    pretend = model.use(Pretend(lambda *_: {"answer": "fine"}))
    asha = visitor(model)
    asha.get("/api/doubts")
    asha.card("Payment tool", "Cash at the desk")
    model.store.helper.pool.submit(lambda: None).result()
    assert len(pretend.sent) <= 2 * demo.JUDGED


# The questions that the guide offers. They must work without the model, too

def offered():
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "questions.ts").read_text(encoding="utf-8")
    return json.loads(re.search(r"= (\[.*?\]) as const", text, re.S)[1].replace("'", '"'))


@pytest.mark.parametrize("day", range(7))
def test_every_offered_question_works_without_the_model(stage, day):
    stage.clock.forward(days=day)
    asha = visitor(stage)
    for changed in (False, True):  # the guide offers them after the visitor changed the database
        if changed:
            asha.agree(find(asha, "Postgres"))
            plan = asha.get("/api/ripples").json()["ripples"][0]
            asha.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
            play(stage, asha)
        for question, right in offered():
            said = asha.ok("/api/ask", {"question": question, "zone": "Asia/Kolkata"})
            first = [c["value"] for c in said["cards"]][:3 if "week" in question else 1]
            assert said["sure"] == "recorded" and right in first, (question, changed, said["say"])


def test_leaving_deletes_the_copy(stage):
    asha = visitor(stage)
    asha.ok("/api/signout")
    assert teams(stage) == [] and asha.get("/api/state").status_code == 401


def test_start_over_at_a_limit_keeps_the_copy(stage, monkeypatch):
    monkeypatch.setattr(demo, "EACH", 2)
    monkeypatch.setattr(demo, "COPIES", 1)
    asha = visitor(stage)
    asha.ok("/api/demo", {"fresh": True}, key="j" * 24)  # its own copy does not take a place away from it
    team = asha.state()["team"]["id"]
    assert asha.post("/api/demo", {"fresh": True}, key="k" * 24).json()["code"] == "demo_often"
    assert asha.state()["team"]["id"] == team


def test_a_copy_made_by_the_server_before_goes_on_here(stage):
    asha = visitor(stage)
    team = asha.state()["team"]["id"]
    stage.store.demo.until.clear()  # as after the host swapped servers
    stage.store.demo.waiting.clear()
    asha.state()
    assert team in stage.store.demo.until and team in stage.store.demo.waiting


def test_a_question_that_names_a_choice_is_answered_with_it_first(model):
    asha = visitor(model)
    asha.agree(find(asha, "Postgres"))
    model.use(Pretend(lambda words, shape: {"cards": [re.search(rf'"id": "(k\d+)", "subject": "Database", "choice": "{v}"', words)[1] for v in ("Postgres", "MongoDB")], "fit": "answers"}))
    said = asha.ok("/api/ask", {"question": "Why did we choose MongoDB?"})
    assert said["helped"] and said["cards"][0]["value"] == "MongoDB" and "Postgres (in force" not in said["say"]


def test_old_names_of_time_zones_are_known_on_every_system():
    from pathlib import Path
    from atoll import when
    assert "tzdata==" in [x.split("20")[0] for x in (Path(__file__).resolve().parents[1] / "requirements.txt").read_text().splitlines() if x.startswith("tzdata") and ";" not in x]
    assert str(when.zone("Asia/Calcutta")) == "Asia/Calcutta"
