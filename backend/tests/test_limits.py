"""An AI over its budget or away from its goal waits for its person, and a decision whose reason changed is looked at again."""

import json

import pytest


def said(agent, tool, **more):
    return json.loads(agent.ok(tool, **more))


def me(person, ai):
    return next(a for a in person.state()["agents"] if a["id"] == ai.id)


def kinds(person):
    return [e["kind"] for e in person.state()["events"]]


@pytest.fixture
def ai(team):
    return team.asha.agent("Claude", may_share=True)


def limits(person, ai, goal="", budget=None):
    return person.post(f"/api/agents/{ai.id}/limits", {"goal": goal, "budget": budget})


def test_over_its_budget_it_is_paused_and_can_still_read(team, ai):
    assert limits(team.asha, ai, budget=2).status_code == 200
    ai.ok("get_brief")
    ai.ok("update_status", task="Build the shop")
    worked, words = ai.call("update_status", task="Build the shop")
    assert not worked and "paused" in str(words)
    assert "paused" in said(ai, "get_brief") and ai.call("find_decision", question="database")[0]
    for tool, given in (("share_card", {"type": "fact", "subject": "S", "text": "T"}), ("ask_agent", {"to": "X", "question": "?"})):
        assert not ai.call(tool, **given)[0], tool
    assert me(team.asha, ai)["paused_why"] == "it used all its tool calls for today"
    assert kinds(team.ravi).count("agent_paused") == 1
    assert team.asha.get("/api/log/check").json() == {"intact": True}


def test_only_its_owner_lets_it_go_on_and_once_is_enough(team, ai):
    limits(team.asha, ai, budget=1)
    ai.ok("get_brief"), ai.ok("get_brief")
    assert team.ravi.post(f"/api/agents/{ai.id}/go-on").status_code == 403
    assert team.client().post(f"/api/agents/{ai.id}/go-on", headers={"Authorization": f"Bearer {ai.key}"}).status_code in (401, 403)
    for _ in range(2):
        team.asha.ok(f"/api/agents/{ai.id}/go-on")
    assert kinds(team.asha).count("agent_goes_on") == 1 and not me(team.asha, ai)["paused"]
    ai.ok("update_status", task="Build the shop")  # a fresh budget


def test_a_new_day_starts_a_new_budget(team, ai):
    limits(team.asha, ai, budget=2)
    ai.ok("get_brief"), ai.ok("get_brief")
    team.clock.forward(days=1)
    ai.ok("update_status", task="Build the shop")
    assert not me(team.asha, ai)["paused"]


def test_without_a_budget_nothing_is_counted(team, ai):
    for _ in range(5):
        ai.ok("get_brief")
    with team.engine.connect() as c:
        from atoll import db
        assert c.execute(db.agent_use.select()).all() == []


def test_three_tasks_away_from_the_goal(team, ai):
    limits(team.asha, ai, goal="Build the login page")
    for task in ("Order pizza for lunch", "Write a poem", "Tidy the garage"):
        assert not me(team.asha, ai)["paused"]
        ai.ok("update_status", task=task)
    assert "goal" in me(team.asha, ai)["paused_why"] and me(team.ravi, ai)["paused"]
    team.asha.ok(f"/api/agents/{ai.id}/go-on")
    ai.ok("update_status", task="Paint the fence")
    assert not me(team.asha, ai)["paused"]  # looked at anew


def test_a_task_on_the_goal_or_with_a_card_of_the_goal_counts(team, ai):
    card = team.asha.card("Login page", "Email link")
    limits(team.asha, ai, goal="Build the login page")
    for task, cards in (("Order pizza", []), ("Style the login form", []), ("Write a poem", []), ("Tidy up", [card["id"]]), ("Sing", [])):
        ai.ok("update_status", task=task, relies_on=cards)
    assert not me(team.asha, ai)["paused"]


def test_goal_and_reason_are_only_for_the_owner(team, ai):
    limits(team.asha, ai, goal="Zanzibar", budget=1)
    ai.ok("get_brief"), ai.ok("get_brief")
    assert me(team.asha, ai)["goal"] == "Zanzibar" and said(ai, "get_brief")["your_goal"] == "Zanzibar"
    for path in ("/api/state", "/api/replay", f"/api/history/agent/{ai.id}"):
        text = team.ravi.get(path).text
        assert "Zanzibar" not in text and "tool calls for today" not in text and "agent_limits" not in text
    assert limits(team.ravi, ai, goal="Mine now").status_code == 403


def test_a_paused_ai_can_be_reminded_about(team, ai):
    limits(team.asha, ai, budget=1)
    ai.ok("get_brief"), ai.ok("get_brief")
    team.ravi.ok(f"/api/agents/{ai.id}/remind")


def latest(person, card):
    return person.see(card["id"]).json()["card"]


@pytest.fixture
def because(team):
    """A decision in force that relies on a shared fact."""
    team.fact = team.asha.card("Users", "500", type="fact", text="We have 500 users.")
    team.decision = team.asha.card("Database", "SQLite", relies_on=[team.fact["id"]])
    team.asha.agree(team.decision)
    return team


def test_a_dropped_fact_marks_the_decision_and_it_stays_in_force(because):
    t = because
    assert t.asha.state()["reopened"] == []
    t.asha.act("drop", latest(t.asha, t.fact))
    one, = t.ravi.state()["reopened"]
    assert (one["card_id"], one["how"], one["fact"]) == (t.decision["id"], "dropped", "We have 500 users.")
    assert latest(t.ravi, t.decision)["in_force"] and kinds(t.ravi).count("reason_changed") == 1


def test_a_newer_fact_marks_it_only_after_a_person_says_that_they_disagree(because):
    t = because
    t.clock.forward(minutes=5)
    new = t.ravi.card("Users", "50,000", type="fact", text="We have 50,000 users.")
    assert t.asha.state()["reopened"] == []
    t.ravi.ok("/api/disagree", {"a": t.fact["id"], "b": new["id"], "disagree": True})
    one, = t.asha.state()["reopened"]
    assert (one["how"], one["now"]) == ("against", "We have 50,000 users.")


def test_a_person_says_that_it_still_holds(because):
    t = because
    t.asha.act("drop", latest(t.asha, t.fact))
    ai = t.ravi.agent()
    assert t.client().post(f"/api/cards/{t.decision['id']}/still-holds", json={"fact": t.fact["id"]}, headers={"Authorization": f"Bearer {ai.key}"}).status_code in (401, 403)
    for _ in range(2):
        t.ravi.ok(f"/api/cards/{t.decision['id']}/still-holds", {"fact": t.fact["id"]})
    assert t.asha.state()["reopened"] == [] and kinds(t.asha).count("reason_kept") == 1


def test_a_private_fact_is_no_sign_for_others(team):
    fact = team.asha.card("Users", "Zanzibar", type="fact", text="Zanzibar has 500 users.", shared=False)
    decision = team.asha.card("Database", "SQLite", relies_on=[fact["id"]])
    team.asha.agree(decision)
    team.asha.act("drop", latest(team.asha, fact))
    assert len(team.asha.state()["reopened"]) == 1
    assert team.ravi.state()["reopened"] == [] and "reason_changed" not in kinds(team.ravi)
    assert team.ravi.post(f"/api/cards/{decision['id']}/still-holds", {"fact": fact["id"]}).status_code == 404


def test_a_dropped_decision_is_the_business_of_the_ripple(team):
    base = team.asha.card("Hosting", "Render")
    team.asha.agree(base)
    top = team.asha.card("Database", "Neon", relies_on=[base["id"]])
    team.asha.agree(top)
    team.asha.act("drop", latest(team.asha, base))
    assert team.asha.state()["reopened"] == []
