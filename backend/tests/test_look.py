"""Only the owner of an AI chooses its character, and only a person chooses their own."""

import pytest


def looks(person):
    state = person.state()
    return {a["name"]: a["look"] for a in state["agents"]}, {p["name"]: p["look"] for p in state["people"]}


def test_an_owner_chooses_a_character_and_everybody_sees_it(team):
    ai = team.asha.agent("Claude")
    assert looks(team.ravi)[0] == {"Claude": None}
    team.asha.ok(f"/api/agents/{ai.id}/look", {"look": "panda"})
    team.asha.ok(f"/api/agents/{ai.id}/look", {"look": "panda"})  # once more changes nothing
    team.ravi.ok("/api/me/look", {"look": "male-b"})
    ais, people = looks(team.ravi)
    assert ais == {"Claude": "panda"} and (people["Asha"], people["Ravi"]) == (None, "male-b")
    changed = [e for e in team.ravi.state()["events"] if e["kind"] == "look_changed"]
    assert [(e["by"], e["agent"], e["detail"]) for e in changed] == [("Ravi", None, "male-b"), ("Asha", "Claude", "panda")]
    team.asha.ok(f"/api/agents/{ai.id}/look", {"look": None})
    assert looks(team.ravi)[0] == {"Claude": None} and team.asha.get("/api/log/check").json()["intact"]


def test_nobody_else_chooses_it(team, world):
    ai = team.asha.agent()
    assert team.ravi.post(f"/api/agents/{ai.id}/look", {"look": "panda"}).status_code == 403
    other = world.owner("Zoe", "Other")
    assert other.post(f"/api/agents/{ai.id}/look", {"look": "panda"}).status_code == 404
    assert team.client().post(f"/api/agents/{ai.id}/look", json={"look": "panda"}, headers={"Authorization": f"Bearer {ai.key}"}).status_code in (401, 403)
    assert looks(team.asha)[0] == {"Claude": None}


@pytest.mark.parametrize("look", ["dragon", "", "../x", "male-a", 7])
def test_only_characters_that_exist(team, look):
    assert team.asha.post(f"/api/agents/{team.asha.agent().id}/look", {"look": look}).status_code == 422
    assert team.asha.post("/api/me/look", {"look": "panda"}).status_code == 422
