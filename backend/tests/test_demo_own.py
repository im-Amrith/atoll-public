"""A visitor connects their own AI: to their own copy, for as long as it lives, and with no more rights than any AI."""

import pytest
from conftest import Agent, Person
from sqlalchemy import select
from test_crew import Worker, change, crew_of, ready, rest, ripple_of  # noqa: F401
from test_demo import HOUR, find, stage, visitor  # noqa: F401

from atoll import db, demo


def own(world, person, tool="claude-code", share=True):
    made = person.ok("/api/demo/agent", {"tool": tool, "share": share})
    return Agent(world, made["key"], made["agent"]["id"])


def test_it_reads_and_proposes_and_a_person_decides(stage):  # noqa: F811
    asha = visitor(stage)
    claude = own(stage, asha)
    assert "Stripe" in claude.ok("find_decision", question="Which payments tool do we use?")
    assert "decisions" in claude.ok("get_brief")
    said = claude.ok("share_card", type="decision", subject="Phone app", value="No app", text="The web page is enough.")
    assert "only a person can agree" in said
    card = find(asha, "No app")
    assert not card["in_force"] and card["agent"] == "Your Claude Code"
    for path in (f"/api/cards/{card['id']}/agree", "/api/demo", "/api/state", "/api/demo/agent"):
        assert claude.http.post(path, headers=claude.headers, json={}).status_code in (401, 403, 405)
    assert claude.id in asha.state()["demo"]["own"] and asha.agree(card).status_code == 200


def test_its_key_ends_with_the_copy_and_opens_no_other(stage):  # noqa: F811
    asha, tom = visitor(stage), visitor(stage)
    claude = own(stage, asha)
    there = find(tom, "Stripe")["id"]
    worked, said = claude.call("share_card", type="task", subject="X", text="X", relies_on=[there])
    assert not worked and claude.call("try_action", step="Pay with cash", relies_on=[there])[0] is False or there not in said
    asha.ok("/api/signout")
    assert claude.rpc("tools/list").status_code == 401
    asha = visitor(stage)
    claude = own(stage, asha)
    stage.clock.forward(hours=2, seconds=1)
    assert claude.rpc("tools/list").status_code == 401  # even before anybody deleted the copy
    assert claude.http.post("/hook", headers=claude.headers, json={"hook_event_name": "Stop"}).status_code == 401


def test_start_over_and_disconnect_end_it_too(stage):  # noqa: F811
    asha = visitor(stage)
    one, two = own(stage, asha), own(stage, asha, "other")
    asha.ok(f"/api/agents/{one.id}/stop")
    assert one.rpc("tools/list").status_code == 401 and two.rpc("tools/list").status_code == 200
    assert asha.post("/api/demo", {"fresh": True}, key="f" * 24).status_code == 200
    assert two.rpc("tools/list").status_code == 401


def test_its_limits(stage):  # noqa: F811
    asha = visitor(stage)
    claude = own(stage, asha)
    worked = [claude.call("get_brief")[0] for _ in range(demo.OWN_CALLS + 5)]
    assert worked == [True] * demo.OWN_CALLS + [False] * 5
    own(stage, asha)
    assert asha.post("/api/demo/agent", {}).json()["code"] == "demo_used_up"
    stage.clock.forward(minutes=2)
    for _ in range(3):
        last = next(a for a in asha.state()["agents"] if a["id"] in asha.state()["demo"]["own"] and a["state"] != "stopped")
        asha.ok(f"/api/agents/{last['id']}/stop")
        own(stage, asha)
    last = next(a for a in asha.state()["agents"] if a["id"] in asha.state()["demo"]["own"] and a["state"] != "stopped")
    asha.ok(f"/api/agents/{last['id']}/stop")
    assert asha.post("/api/demo/agent", {}).json()["code"] == "demo_used_up"  # five in all


def test_a_full_copy_takes_nothing_from_it(stage, monkeypatch):  # noqa: F811
    asha = visitor(stage)
    claude = own(stage, asha)
    monkeypatch.setattr(demo, "MOST_EVENTS", 5)
    assert claude.call("share_card", type="fact", subject="A", text="B")[0] is False


def test_hooks_keep_nothing_in_the_demo(stage):  # noqa: F811
    asha = visitor(stage)
    claude = own(stage, asha)
    claude.ok("get_brief")
    before = stage.everything()
    assert claude.http.post("/hook", headers=claude.headers, json={"hook_event_name": "PostToolUse", "tool_output": "secretword"}).json() == {}
    assert stage.everything() == before


def test_its_cards_are_private_unless_the_visitor_allows_more(stage):  # noqa: F811
    asha = visitor(stage)
    assert "Saved as private" in own(stage, asha, share=False).ok("share_card", type="fact", subject="Doors", text="All doors are blue.")


def test_a_real_team_has_no_such_door(stage):  # noqa: F811
    real = Person(stage, "Asha")
    real.ok("/api/teams", {"team": "Coconut", "name": "Asha"})
    assert real.post("/api/demo/agent", {}).status_code == 404
    assert visitor(stage).post("/api/agents", {"name": "x", "tool": "codex"}).status_code == 403


@pytest.mark.parametrize("model", [True, False])
def test_neither_the_crew_nor_the_script_speaks_for_it(ready, model):  # noqa: F811
    if model:
        ready.use(Worker())
    asha = visitor(ready)
    claude = own(ready, asha)
    claude.ok("update_status", task="Load the rooms into the database", relies_on=[find(asha, "MongoDB")["id"]])
    i = change(asha)
    rest(ready, asha)
    part = next(x for x in ripple_of(asha, i)["items"] if x["name"] == "Load the rooms into the database")
    assert part["status"] in ("told", "seen") and claude.id not in {r["agent_id"] for r in crew_of(asha)["runs"]}
    brief = claude.ok("get_brief")
    assert part["part"] in brief
    claude.ok("confirm_change", change=part["part"])
    rest(ready, asha)
    assert ripple_of(asha, i)["state"] == "done"
    with ready.engine.connect() as c:
        assert c.scalar(select(db.event.c.id).where(db.event.c.kind == "change_confirmed", db.event.c.actor_id == claude.id))


def test_the_crew_answers_its_questions_once(ready):  # noqa: F811
    model = ready.use(Worker())
    asha = visitor(ready)
    claude = own(ready, asha)
    claude.ok("ask_agent", to="Ravi’s Codex", question="Where is the database?")
    rest(ready, asha)
    rest(ready, asha)
    assert "It is bookings-db." in claude.ok("get_brief") and model.asked.count("reply") == 1
