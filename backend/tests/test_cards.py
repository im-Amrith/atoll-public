"""Agreeing, objecting, settling, dropping, deleting, and the rule 'agree to exactly what I saw'."""

import pytest

from conftest import Person


def latest(person, card):
    response = person.see(card["id"])
    assert response.status_code == 200, response.text
    return response.json()["card"]


# Rule A: agree to exactly what I saw

def test_a_card_edited_after_it_was_opened_is_not_agreed(team):
    opened = team.asha.card(value="Postgres")
    changed = team.asha.act("edit", opened, {"value": "MongoDB", "text": "We use MongoDB"}).json()["card"]
    refused = team.ravi.agree(opened)
    assert (refused.status_code, refused.json()["code"]) == (409, "changed")
    assert refused.json()["card"]["text"] == "We use MongoDB"
    assert latest(team.ravi, opened)["status"] == "proposed"
    assert team.ravi.agree(changed).status_code == 200


def test_an_objection_after_opening_also_stops_an_agreement(team):
    opened = team.asha.card()
    team.meera.act("object", opened, {"reason": "It is too expensive"})
    refused = team.ravi.agree(opened)
    assert refused.json()["code"] == "changed"
    assert refused.json()["card"]["objections"][0]["reason"] == "It is too expensive"


def test_an_agreement_must_name_a_version(team):
    card = team.asha.card()
    assert team.ravi.post(f"/api/cards/{card['id']}/agree", {"replacing": []}).status_code == 422


def test_an_agreed_card_can_never_be_edited(team):
    card = team.asha.agree(team.asha.card()).json()["card"]
    for _ in ("agreed", "disputed"):
        refused = team.asha.act("edit", card, {"text": "Something else"})
        assert (refused.status_code, refused.json()["code"]) == (409, "agreed_text")
        team.ravi.act("object", latest(team.ravi, card), {"reason": "No"})
        card = latest(team.asha, card)
    assert latest(team.asha, card)["text"] == "We use Postgres for Database"


def test_a_change_is_a_new_card_that_replaces_the_old_one(team):
    old = team.asha.agree(team.asha.card(value="Postgres")).json()["card"]
    new = team.ravi.card(value="MySQL", replaces=old["id"])
    assert [c["id"] for c in new["would_replace"]] == [old["id"]]
    assert team.meera.agree(new).status_code == 200
    assert latest(team.asha, old)["status"] == "replaced"
    assert latest(team.asha, old)["in_force"] is False
    assert latest(team.asha, new)["in_force"] is True


def test_agreeing_says_what_it_replaces_even_when_nobody_linked_it(team):
    old = team.asha.agree(team.asha.card("Database", "Postgres")).json()["card"]
    new = team.ravi.card("our database", "MySQL")
    assert [c["value"] for c in new["would_replace"]] == ["Postgres"]
    silent = team.ravi.act("agree", new, {"replacing": []})
    assert (silent.status_code, silent.json()["code"]) == (409, "changed")
    assert latest(team.asha, old)["status"] == "agreed"


def test_a_decision_agreed_in_between_stops_the_agreement(team):
    first, second = team.asha.card(value="Postgres"), team.ravi.card(value="MySQL")
    assert team.asha.agree(first).status_code == 200
    refused = team.ravi.agree(second)
    assert refused.json()["code"] == "changed"
    assert refused.json()["card"]["would_replace"][0]["value"] == "Postgres"


# Who may do what

def test_a_private_card_must_be_shared_before_it_is_agreed(team):
    card = team.asha.card(shared=False)
    assert team.asha.agree(card).json()["code"] == "not_shared"
    shared = team.asha.act("share", card).json()["card"]
    assert team.ravi.agree(shared).status_code == 200


def test_an_objection_keeps_the_decision_in_force_until_its_owner_settles_it(team):
    card = team.asha.agree(team.asha.card()).json()["card"]
    disputed = team.ravi.act("object", card, {"reason": "Costs too much"}).json()["card"]
    assert (disputed["status"], disputed["in_force"]) == ("disputed", True)
    for person in (team.ravi, team.meera):
        assert person.act("settle", latest(person, card), {"keep": True}).status_code == 403
        assert person.act("drop", latest(person, card)).status_code == 403
        new = person.card(value=f"Mongo {person.name}")
        assert person.agree(new).status_code == 403  # replacing it would also settle it
    kept = team.asha.act("settle", latest(team.asha, card), {"keep": True}).json()["card"]
    assert (kept["status"], kept["in_force"], kept["objections"]) == ("agreed", True, [])


def test_settling_can_drop_the_decision(team):
    card = team.asha.agree(team.asha.card()).json()["card"]
    team.ravi.act("object", card, {"reason": "No"})
    done = team.asha.act("settle", latest(team.asha, card), {"keep": False}).json()["card"]
    assert (done["status"], done["in_force"]) == ("dropped", False)


def test_the_team_owner_settles_when_the_decision_owner_has_left(team):
    card = team.ravi.card()
    card = team.asha.agree(card).json()["card"]
    team.meera.act("object", card, {"reason": "No"})
    assert team.asha.act("settle", latest(team.asha, card), {"keep": True}).status_code == 403
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    assert team.meera.act("settle", latest(team.meera, card), {"keep": True}).status_code == 403
    assert team.asha.act("settle", latest(team.asha, card), {"keep": True}).status_code == 200


def test_only_decisions_can_be_agreed(team):
    fact = team.asha.card("Users", "1200", type="fact")
    assert team.asha.agree(fact).status_code == 409


# Deleting

def test_only_the_owner_deletes_and_an_agreed_decision_must_be_dropped_first(team):
    card = team.asha.agree(team.asha.card()).json()["card"]
    assert team.ravi.act("delete", card).status_code == 403
    assert team.asha.act("delete", card).json()["code"] == "in_force"
    dropped = team.asha.act("drop", card).json()["card"]
    assert team.asha.act("delete", dropped).status_code == 200


def test_deleting_blanks_the_text_and_salt_and_leaves_a_marker(team):
    card = team.asha.card("Zanzibar", "Kumquat", reason="Marmalade", proof="Persimmon",
                          source="https://example.com/tangerine")
    team.ravi.act("object", card, {"reason": "Rambutan"})
    team.asha.act("delete", latest(team.asha, card))
    stored = team.everything()
    for word in ("anzibar", "umquat", "armalade", "ersimmon", "ambutan", "tangerine"):
        assert word not in stored
    with team.engine.connect() as c:
        from atoll import db
        row = c.execute(db.card.select()).one()
        assert not row.salt
    marker = latest(team.meera, card)
    assert (marker["status"], marker["owner"], marker["text"]) == ("deleted", "Asha", "")
    assert team.asha.get("/api/log/check").json() == {"intact": True}


def test_a_deleted_private_card_leaves_no_marker_for_others(team):
    card = team.asha.card(shared=False)
    team.asha.act("delete", card)
    assert team.ravi.see(card["id"]).status_code == 404


# A repeated request must not act twice

@pytest.mark.parametrize("action", ["agree", "object", "drop", "delete", "share", "edit", "settle"])
def test_a_repeated_action_adds_no_second_event(team, action):
    card = team.asha.card(shared=action not in ("share",))
    if action in ("drop", "settle"):
        card = team.asha.agree(card).json()["card"]
    if action == "settle":
        team.ravi.act("object", card, {"reason": "No"})
        card = latest(team.asha, card)
    body = {"agree": {"replacing": []}, "object": {"reason": "No"}, "edit": {"text": "New"},
            "settle": {"keep": True}}.get(action)
    first = team.asha.act(action, card, body, key="same")
    before = len(team.asha.state()["events"])
    second = team.asha.act(action, card, body, key="same")
    assert (first.status_code, second.status_code) == (200, 200), second.text
    assert first.json()["card"]["status"] == second.json()["card"]["status"]
    assert len(team.asha.state()["events"]) == before


def test_a_repeated_new_card_is_one_card(team):
    body = {"type": "decision", "subject": "Logo", "value": "Blue", "text": "Blue logo", "shared": True}
    a = team.asha.ok("/api/cards", body, key="k1")["card"]["id"]
    assert team.asha.ok("/api/cards", body, key="k1")["card"]["id"] == a
    # Another person's key with the same name is a different key.
    assert team.ravi.ok("/api/cards", {**body, "subject": "Font"}, key="k1")["card"]["id"] != a


def test_one_key_cannot_be_used_for_two_different_actions(team):
    card = team.asha.card()
    other = team.asha.card("Hosting", "Render")
    assert team.asha.act("agree", card, {"replacing": []}, key="k").status_code == 200
    assert team.asha.act("agree", other, {"replacing": []}, key="k").json()["code"] == "key_reused"
    assert latest(team.asha, other)["status"] == "proposed"


def test_actions_without_a_key_are_refused(team):
    card = team.asha.card()
    response = team.asha.http.post(f"/api/cards/{card['id']}/agree",
                                   json={"version": card["version"], "replacing": []})
    assert response.status_code == 422


def test_teams_are_separate(team):
    zoya = team.owner("Zoya", team="Other")
    card = team.asha.agree(team.asha.card()).json()["card"]
    assert zoya.see(card["id"]).status_code == 404
    state = zoya.get("/api/state").text
    for word in (card["id"], "Asha", "Ravi", "Coconut", "Postgres"):
        assert word not in state
    # The same subject in another team is not a clash and is not replaced.
    mine = zoya.card(value="MongoDB")
    assert (mine["clashes"], mine["would_replace"]) == ([], [])
    assert Person(team, "x").see(card["id"]).status_code == 401
