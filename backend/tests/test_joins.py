"""Joined subjects. A join that touches a private card works only for its owner until that card is shared."""

import pytest


def join(person, a, b, same=True, **more):
    return person.post("/api/subjects", {"a": a["id"], "b": b["id"], "same": same}, **more)


def card(person, item):
    return person.see(item["id"]).json()["card"]


def everything(person, agent):
    return "\n".join([person.get("/api/state").text, person.get("/api/subjects").text, person.get("/api/week?back=0").text,
                      person.ok_text("which data store do we use?"), agent.ok("find_decision", question="data store"),
                      agent.ok("get_brief")])


@pytest.fixture
def pair(team):
    """Asha's shared card and Ravi's private card, about the same thing in other words."""
    for p in (team.asha, team.ravi, team.meera):
        p.ok_text = lambda q, p=p: p.post("/api/ask", {"question": q}).text
    team.shared = team.asha.card("Database", "Postgres")
    team.private = team.ravi.card("Data store", "Quokka", shared=False)
    return team


def test_a_join_with_a_private_card_works_only_for_its_owner(pair):
    before = {p: [len(p.state()["events"]), p.get("/api/subjects").json()] for p in (pair.asha, pair.meera)}
    ai = pair.asha.agent()
    ai.ok("get_brief")
    before = {p: [len(p.state()["events"]), p.get("/api/subjects").json()] for p in (pair.asha, pair.meera)}
    assert join(pair.ravi, pair.shared, pair.private).status_code == 200
    # Ravi sees the clash.
    assert [x["other"]["id"] for x in card(pair.ravi, pair.shared)["clashes"]] == [pair.private["id"]]
    assert pair.ravi.get("/api/subjects").json()["made"][0]["only_you"] is True
    # Nobody else sees anything, not even that something happened.
    for person in (pair.asha, pair.meera):
        assert [len(person.state()["events"]), person.get("/api/subjects").json()] == before[person]
        assert card(person, pair.shared)["clashes"] == [] and card(person, pair.shared)["also"] == []
    seen = everything(pair.asha, ai)
    for hidden in ("Data store", "Quokka", pair.private["id"], "subjects_"):
        assert hidden not in seen.replace("data store", "")


def test_the_join_works_for_everyone_once_the_card_is_shared(pair):
    join(pair.ravi, pair.shared, pair.private)
    assert pair.ravi.act("share", card(pair.ravi, pair.private)).status_code == 200
    for person in (pair.asha, pair.meera):
        assert [x["other"]["id"] for x in card(person, pair.shared)["clashes"]] == [pair.private["id"]]
        made = person.get("/api/subjects").json()["made"]
        assert made[0]["by"] == "Ravi" and made[0]["only_you"] is False
        kinds = [e["kind"] for e in person.state()["events"]]
        assert "subjects_joined" in kinds and "clash" in kinds
    assert pair.asha.get("/api/log/check").json()["intact"] is True


def test_an_agreement_never_depends_on_a_join_that_only_one_person_sees(pair):
    agreed = pair.asha.agree(card(pair.asha, pair.shared)).json()["card"]
    join(pair.ravi, pair.shared, pair.private)
    assert card(pair.ravi, pair.private)["would_replace"] == []
    pair.ravi.act("share", card(pair.ravi, pair.private))
    mine = card(pair.ravi, pair.private)
    assert [x["id"] for x in mine["would_replace"]] == [agreed["id"]]
    assert pair.ravi.agree(mine).status_code == 200
    assert card(pair.meera, pair.shared)["status"] == "replaced"


def test_nobody_can_join_or_undo_with_a_card_they_cannot_see(pair):
    other = pair.owner("Zoya", team="Other").card()
    for hidden in (pair.private, other, {"id": "0" * 16}):
        reply = join(pair.asha, pair.shared, hidden)
        assert (reply.status_code, reply.json()["code"]) == (404, "missing")
    join(pair.ravi, pair.shared, pair.private)
    match = pair.ravi.get("/api/subjects").json()["made"][0]["id"]
    assert pair.asha.post(f"/api/subjects/{match}/undo").status_code == 404
    assert pair.ravi.post(f"/api/subjects/{match}/undo").status_code == 200


def test_any_member_can_undo_and_the_log_says_who(pair):
    b = pair.ravi.card("Data store", "MySQL")
    join(pair.ravi, pair.shared, b)
    match = pair.meera.get("/api/subjects").json()["made"][0]
    pair.meera.ok(f"/api/subjects/{match['id']}/undo")
    assert card(pair.asha, b)["clashes"] == []
    events = [(e["kind"], e["by"]) for e in pair.asha.state()["events"] if e["kind"] in ("subjects_joined", "join_undone")]
    assert sorted(events) == [("join_undone", "Meera"), ("subjects_joined", "Ravi")]
    assert pair.asha.post(f"/api/subjects/{match['id']}/undo").status_code == 404  # already undone


def test_atoll_suggests_and_never_asks_again_after_an_answer(pair):
    b = pair.ravi.card("Data store", "MySQL")
    suggested = pair.meera.get("/api/subjects").json()["suggested"]
    assert {suggested[0]["a"]["id"], suggested[0]["b"]["id"]} == {pair.shared["id"], b["id"]}
    assert card(pair.meera, b)["clashes"] == []  # a suggestion alone changes nothing
    join(pair.meera, pair.shared, b, same=False)
    assert pair.asha.get("/api/subjects").json()["suggested"] == []
    assert card(pair.meera, b)["clashes"] == []
    # Another person may answer differently. The new answer takes the place of the old one.
    join(pair.asha, pair.shared, b)
    made = pair.asha.get("/api/subjects").json()["made"]
    assert [(m["same"], m["by"]) for m in made] == [(True, "Asha")]


def test_a_suggestion_never_shows_a_private_card_to_others(pair):
    assert pair.asha.get("/api/subjects").json()["suggested"] == []
    assert len(pair.ravi.get("/api/subjects").json()["suggested"]) == 1


def test_joins_reach_through_a_third_subject(pair):
    b, c = pair.ravi.card("Data store", "MySQL"), pair.meera.card("Where records live", "Mongo")
    join(pair.asha, pair.shared, b)
    join(pair.asha, b, c)
    assert {x["other"]["id"] for x in card(pair.asha, pair.shared)["clashes"]} == {b["id"], c["id"]}
    assert join(pair.asha, pair.shared, c, same=False).json()["code"] == "joined"


def test_a_repeated_join_counts_once_and_new_words_end_it(pair):
    b = pair.ravi.card("Data store", "MySQL")
    for _ in range(2):
        assert join(pair.asha, pair.shared, b, key="one").status_code == 200
    assert join(pair.meera, pair.shared, b).status_code == 200
    assert len(pair.asha.get("/api/subjects").json()["made"]) == 1
    pair.ravi.act("edit", card(pair.ravi, b), {"subject": "Coffee brand", "value": "Blue Tokai", "text": "x"})
    assert pair.asha.get("/api/subjects").json()["made"] == []


def test_an_ai_cannot_join(pair):
    ai = pair.ravi.agent()
    reply = ai.http.post("/api/subjects", headers={**ai.headers, "Origin": "http://127.0.0.1:8000", "Idempotency-Key": "k"},
                         json={"a": pair.shared["id"], "b": pair.private["id"], "same": True})
    assert reply.status_code == 401
