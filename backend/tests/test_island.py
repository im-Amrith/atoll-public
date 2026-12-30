"""What the island may know: the same as its viewer, and nothing that hints at more."""

import json


def mine(person, agent):
    return next(a for a in person.state()["agents"] if a["id"] == agent.id)


def history(person, kind, id_):
    response = person.get(f"/api/history/{kind}/{id_}")
    assert response.status_code == 200, response.text
    return response.json()["events"]


def test_an_ai_shows_what_its_task_really_relies_on(team):
    agent = team.asha.agent()
    old, new = team.asha.card(), team.asha.card("Hosting", "Render")
    assert mine(team.asha, agent)["relies_on"] == []
    agent.ok("update_status", task="Building login", state="working", relies_on=[old["id"]])
    assert [x["id"] for x in mine(team.ravi, agent)["relies_on"]] == [old["id"]]
    agent.ok("update_status", task="Setting up the server", state="working", relies_on=[new["id"]])
    assert [x["subject"] for x in mine(team.ravi, agent)["relies_on"]] == ["Hosting"]


def test_a_guess_is_not_shown_as_relied_on(team):
    team.asha.card("Payment provider", "Razorpay")
    agent = team.asha.agent()
    agent.ok("update_status", task="Connecting the payment provider Razorpay", state="working")
    assert mine(team.asha, agent)["relies_on"] == []


def test_others_get_no_sign_that_an_ai_relies_on_a_private_card(team):
    card = team.asha.card("Zanzibar", "Kumquat", shared=False)
    agent, plain = team.asha.agent(), team.asha.agent("Second")
    agent.ok("update_status", task="Building login", state="working", relies_on=[card["id"]])
    plain.ok("update_status", task="Building login", state="working")
    assert [x["id"] for x in mine(team.asha, agent)["relies_on"]] == [card["id"]]
    seen, other = mine(team.ravi, agent), mine(team.ravi, plain)
    assert seen["relies_on"] == other["relies_on"] == [] and seen.keys() == other.keys()
    for text in (json.dumps(seen), team.ravi.get(f"/api/history/agent/{agent.id}").text):
        assert card["id"] not in text and "Zanzibar" not in text


def test_each_ai_has_its_own_history_even_when_others_are_busy(team):
    quiet, busy = team.asha.agent("Quiet"), team.asha.agent("Busy")
    quiet.ok("get_brief")
    for _ in range(15):
        team.clock.forward(minutes=2)
        busy.ok("get_brief")
        busy.ok("update_status", task="Building login", state="working")
        busy.ok("update_status", task="Building login", state="blocked")
    # Its own reading is long gone from the page's short list, but not from its history.
    assert any(e["kind"] == "activity" and e["by"] == "Quiet" for e in history(team.ravi, "agent", quiet.id))
    one = mine(team.ravi, quiet)
    assert one["activity"] == "reading" and one["activity_at"] < mine(team.ravi, busy)["activity_at"]
    assert mine(team.ravi, busy)["task_at"] > one["activity_at"] and one["task_at"] is None


def test_the_history_of_a_card_starts_for_others_when_it_was_shared(team):
    card = team.asha.card(shared=False)
    for who in (team.ravi,):
        assert who.get(f"/api/history/card/{card['id']}").status_code == 404
    team.asha.ok(f"/api/cards/{card['id']}/share", {"version": card["version"]})
    assert [e["kind"] for e in history(team.ravi, "card", card["id"])] == ["card_shared"]
    assert [e["kind"] for e in history(team.asha, "card", card["id"])] == ["card_shared", "card_added"]


def test_the_history_never_holds_what_another_person_did_in_private(team):
    team.asha.card("Zanzibar", "Kumquat", shared=False)
    kinds = [e["kind"] for e in history(team.ravi, "person", team.asha.id)]
    assert "card_added" not in kinds
    assert "card_added" in [e["kind"] for e in history(team.asha, "person", team.asha.id)]


def test_another_team_gets_the_same_answer_as_for_nothing(team, world):
    other = world.owner("Zed")
    agent, card = team.asha.agent(), team.asha.card()
    nothing = other.get("/api/history/agent/0123456789abcdef")
    for kind, id_ in (("agent", agent.id), ("card", card["id"]), ("person", team.asha.id)):
        answer = other.get(f"/api/history/{kind}/{id_}")
        assert answer.status_code == 404 and answer.json() == nothing.json()
    assert team.asha.get("/api/history/team/x").status_code == 422


def test_each_ai_in_a_change_has_the_time_it_was_told(team):
    first, second = team.asha.agent("First"), team.ravi.agent("Second")
    old = team.asha.card()
    team.asha.act("agree", old, {"replacing": []})
    for agent in (first, second):
        agent.ok("update_status", task=f"Work of {agent.id}", state="working", relies_on=[old["id"]])
    new = team.asha.card(value="MongoDB", replaces=old["id"])
    seen = team.asha.see(new["id"]).json()["card"]
    team.asha.act("agree", seen, {"replacing": [{"id": x["id"], "version": x["version"]} for x in seen["would_replace"]]})
    ripple = team.asha.get("/api/ripples").json()["ripples"][0]
    assert all(x["told_at"] is None for x in ripple["items"])
    before = team.clock.now
    team.asha.ok(f"/api/ripples/{ripple['id']}/tell", {"seen": ripple["seen"], "include": []})
    items = team.ravi.get("/api/ripples").json()["ripples"][0]["items"]
    told = [x for x in items if x["status"] == "told"]
    assert told and all(x["told_at"] > before for x in told)
