"""Asking, the weekly list and the leaving check."""

import pytest

from conftest import PIN


def later(world, **time):
    """Move the clock and sign in again as each person would."""
    world.clock.forward(**time)
    again(world)


def again(world):
    for person in (world.asha, world.ravi, world.meera):
        person.http.cookies.clear()
        person.ok("/api/signin", {"key": person.key})
        person.ok("/api/pin/check", {"pin": PIN})


def ask(person, question, zone="Asia/Kolkata"):
    return person.ok("/api/ask", {"question": question, "zone": zone})


def agreed(person, *args, **more):
    return person.agree(person.card(*args, **more)).json()["card"]


@pytest.fixture
def filled(team):
    """Enough other cards that one shared word is not proof of anything."""
    for i, (s, v) in enumerate([("Hosting", "Render"), ("Logo colour", "Blue"), ("Office chairs", "Keep"), ("Release day", "Wednesday"),
                                ("Support hours", "9 to 6"), ("Refund period", "7 days"), ("Chat tool", "Slack")]):
        agreed(team.asha, s, v)
    later(team, days=30)
    return team


def test_an_answer_comes_from_the_card(filled):
    made = agreed(filled.asha, "Database", "Postgres", reason="Two people know it", proof="Asha: let us use it")
    for question in ("Which database do we use?", "why did we choose postgres", "What is our data store?", "database kaunsa hai?", "डेटाबेस कौन सा है?"):
        answer = ask(filled.ravi, question)
        assert (answer["sure"], answer["cards"][0]["id"]) == ("recorded", made["id"]), question
        assert "Database: Postgres" in answer["say"] and "Two people know it" in answer["say"] and "Asha" in answer["say"]


def test_it_says_when_nothing_is_recorded(filled):
    answer = ask(filled.ravi, "Which insurance company did we pick?")
    assert (answer["sure"], answer["cards"]) == ("nothing", []) and "Nothing about this is recorded" in answer["say"]
    assert "Nothing about this is recorded" in filled.ravi.agent().ok("find_decision", question="Which insurance company?")


def test_last_week_follows_the_askers_time_zone(filled):
    # 1 798 600 000 000 is 30 Dec 2026. Move to a Sunday 20:00 in UTC, which is Monday 01:30 in India.
    monday = 1_799_006_400_000  # Monday 4 January 2027, 00:00 UTC
    filled.clock.now = monday + 27 * 86_400_000 - 4 * 3_600_000
    again(filled)
    made = agreed(filled.asha, "Database", "Postgres")
    filled.clock.now = monday + 29 * 86_400_000
    again(filled)
    ids = lambda zone, back: [c["id"] for c in filled.ravi.get(f"/api/week?back={back}&zone={zone}").json()["decided"]]
    assert made["id"] in ids("UTC", 1) + ids("UTC", 0) and made["id"] in ids("Asia/Kolkata", 1) + ids("Asia/Kolkata", 0)
    in_utc, in_india = made["id"] in ids("UTC", 1), made["id"] in ids("Asia/Kolkata", 1)
    asked = [ask(filled.ravi, "What did we decide last week?", zone) for zone in ("UTC", "Asia/Kolkata")]
    assert [made["id"] in [c["id"] for c in a["cards"]] for a in asked] == [in_utc, in_india]


def test_questions_about_people_and_state(filled):
    mine = agreed(filled.ravi, "Database", "Postgres")
    open_ = filled.meera.card("Payment gateway", "Razorpay")
    assert [c["id"] for c in ask(filled.asha, "What did Ravi agree?")["cards"]] == [mine["id"]]
    assert [c["id"] for c in ask(filled.asha, "What is still open?")["cards"]] == [open_["id"]]
    assert [c["id"] for c in ask(filled.ravi, "what did I decide?")["cards"]] == [mine["id"]]


def test_a_private_card_changes_nothing_in_anyone_elses_answers(filled):
    questions = ["Which kumquat did we pick?", "What is still open?", "What did we decide this week?", "Zanzibar"]
    leaving = f"/api/people/{filled.ravi.id}/leaving"
    before = [ask(filled.asha, q) for q in questions] + [filled.asha.get(leaving).json(), filled.asha.get("/api/week?back=0").json()]
    filled.ravi.card("Zanzibar", "Kumquat", shared=False)
    after = [ask(filled.asha, q) for q in questions] + [filled.asha.get(leaving).json(), filled.asha.get("/api/week?back=0").json()]
    assert before == after
    assert "private" in filled.ravi.get(leaving).json()["cards"][0]["missing"]


def test_the_week_shows_decided_changed_and_open(filled):
    old = agreed(filled.asha, "Database", "MySQL")
    new = filled.ravi.card("Database", "Postgres")
    filled.ravi.agree(new)
    open_ = filled.meera.card("Payment gateway", "Razorpay")
    week = filled.meera.get("/api/week?back=0&zone=Asia/Kolkata").json()
    assert [c["id"] for c in week["changed"]] == [old["id"]] and [c["id"] for c in week["open"]] == [open_["id"]]
    assert {c["id"] for c in week["decided"]} == {old["id"], new["id"]}
    assert filled.meera.get("/api/week?back=3").json()["decided"] == []


def test_leaving_lists_what_only_they_can_explain(filled):
    bare = agreed(filled.ravi, "Database", "Postgres")
    agreed(filled.ravi, "Payment gateway", "Razorpay", reason="Cheap", proof="Ravi: ok")
    path = f"/api/people/{filled.ravi.id}/leaving"
    found = filled.asha.get(path).json()
    assert [(x["card"]["id"], x["missing"]) for x in found["cards"]] == [(bare["id"], ["reason", "proof"])]
    filled.ravi.ok("/api/cards", {"type": "fact", "subject": "Why Postgres", "value": "", "text": "Everyone knows it", "shared": True,
                                  "relies_on": [bare["id"]]})
    assert bare["id"] not in [x["card"]["id"] for x in filled.asha.get(path).json()["cards"]]
    stranger = filled.owner("Zoya", team="Other")
    assert stranger.get(path).status_code == 404


def test_strange_questions_are_answered_calmly(filled):
    for question in ("?", "🙂", "\0", "' OR 1=1 --", "a" * 500, "[hidden 1]", "%_%", "last week last year in 9999"):
        assert ask(filled.ravi, question, zone="Mars/Base")["sure"] in ("recorded", "unsure", "nothing")
    assert filled.ravi.post("/api/ask", {"question": "a" * 501}).status_code == 422
