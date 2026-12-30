"""Disagreements that a person answers, and links that Atoll only suggests."""

import json

import pytest

from atoll import clash


class C:
    def __init__(self, subject, value, text="", type="decision"):
        self.type, self.subject, self.value, self.text = type, subject, value, text


@pytest.mark.parametrize("a, b, answer", [
    (C("Database", "Postgres"), C("Database", "MongoDB"), "disagree"),
    (C("Database", "Postgres"), C("Database", "PostgreSQL 18"), ""),
    (C("Fee", "\u20b9500"), C("Fee", "500 rupees"), ""),
    (C("Fee", "\u20b91.5 lakh"), C("Fee", "Rs 150,000"), ""),
    (C("Fee", "\u20b9500"), C("Fee", "\u20b9600"), "disagree"),
    (C("Standup", "11:30 am"), C("Standup", "11.30 am"), ""),
    (C("Standup", "5 pm"), C("Standup", "17:00"), ""),
    (C("Standup", "5 pm"), C("Standup", "5 am"), "disagree"),
    (C("Notice", "2 weeks"), C("Notice", "14 days"), ""),
    (C("Database", "SQLite", "Tests run on SQLite."), C("Database", "Postgres", "The live site runs on Postgres."), ""),
    (C("Cash on delivery", "Yes"), C("Cash on delivery", "Not offered"), "disagree"),
    (C("Upload size", "10 MB", "At most 10 MB.", "limit"), C("Upload size", "8 MB"), ""),
    (C("Upload size", "10 MB", "At most 10 MB.", "limit"), C("Upload size", "25 MB"), "disagree"),
    (C("Age", "18 or older", "At least 18.", "limit"), C("Age", "16 years"), "disagree"),
    (C("Launch", "2 February"), C("Launch", "14 January"), "disagree"),
    (C("Database", "Postgres", type="question"), C("Database", "MongoDB"), ""),
])
def test_rules(a, b, answer):
    assert clash.judge(a, b, True) == clash.judge(b, a, True) == answer


def decision(person, subject, value, **more):
    card = person.card(subject, value, **more)
    return person.agree(card).json()["card"]


def tell(bot, **said):
    return json.loads(bot.ok("update_status", **said))


def fresh(person, card):
    return person.see(card["id"]).json()["card"]


def others(person, card):
    return [x["other"]["id"] for x in fresh(person, card)["clashes"]]


def test_a_person_can_say_that_two_cards_do_not_disagree(team):
    a = team.asha.card("Database", "Postgres")
    b = team.ravi.card("Database", "MongoDB")
    assert others(team.asha, a) == [b["id"]]
    team.meera.ok("/api/disagree", {"a": a["id"], "b": b["id"], "disagree": False})
    for person in (team.asha, team.ravi, team.meera):
        assert others(person, a) == [] and others(person, b) == []
    # Both hold, so agreeing one does not end the other.
    team.asha.agree(a)
    assert fresh(team.ravi, b)["would_replace"] == []
    team.ravi.ok("/api/disagree", {"a": b["id"], "b": a["id"], "disagree": True})
    assert others(team.meera, a) == [b["id"]] and [x["id"] for x in fresh(team.ravi, b)["would_replace"]] == [a["id"]]
    kinds = [e["kind"] for e in team.asha.state()["events"]]
    assert "clash_denied" in kinds and "clash_confirmed" in kinds
    assert team.asha.get("/api/log/check").json() == {"intact": True}


def test_an_answer_about_a_private_card_stays_with_its_owner(team):
    shared = team.asha.card("Database", "Postgres")
    hidden = team.ravi.card("Backup plan", shared=False, value="Nightly")
    before = team.asha.state()["events"], fresh(team.asha, shared)
    team.ravi.ok("/api/disagree", {"a": hidden["id"], "b": shared["id"], "disagree": True})
    assert others(team.ravi, shared) == [hidden["id"]]
    assert (team.asha.state()["events"], fresh(team.asha, shared)) == before
    assert team.asha.post("/api/disagree", {"a": hidden["id"], "b": shared["id"], "disagree": True}).status_code == 404
    team.ravi.act("share", hidden)
    assert others(team.asha, shared) == [hidden["id"]]


def test_unclear_pairs_are_asked_once_and_only_of_those_who_see_both(team):
    limit = team.asha.card("Hosting spend", "\u20b95,000 a month", type="limit", text="Spend at most \u20b95,000 a month on hosting.")
    plan = team.ravi.card("Server plan", shared=False, value="\u20b99,000 a month", text="We take the server plan that costs \u20b99,000 a month.")
    pair = lambda person: [{x["a"]["id"], x["b"]["id"]} for x in person.get("/api/doubts").json()["disagree"]]
    assert pair(team.ravi) == [{limit["id"], plan["id"]}]
    assert pair(team.asha) == []
    team.ravi.act("share", plan)
    assert pair(team.asha) == [{limit["id"], plan["id"]}]
    team.asha.ok("/api/disagree", {"a": plan["id"], "b": limit["id"], "disagree": True})
    assert pair(team.asha) == pair(team.ravi) == []
    assert others(team.meera, plan) == [limit["id"]]


def test_a_suggested_link_is_only_a_guess_until_someone_confirms_it(team):
    db = decision(team.asha, "Database", "Postgres")
    task = team.ravi.card("Migrations", "", type="task", text="Write the Postgres migrations.")
    now = fresh(team.ravi, task)
    assert now["relies_on"] == [] and [x["id"] for x in now["may_rely_on"]] == [db["id"]]
    links = team.ravi.get("/api/doubts").json()["links"]
    assert [(x["name"], x["to"]["value"], x["mine"]) for x in links] == [("Migrations", "Postgres", True)]
    new = team.asha.card("Database", "SQLite", replaces=db["id"])
    item = lambda: next(x for x in team.asha.get(f"/api/cards/{new['id']}/touches").json()["items"] if x["id"] == task["id"])
    assert item()["group"] == "check" and item()["because"] in ("suggested", "subject")
    team.meera.ok(f"/api/links/{links[0]['id']}", {"right": True})
    assert item()["group"] == "must"
    assert [x["id"] for x in fresh(team.ravi, task)["relies_on"]] == [db["id"]]
    assert team.meera.post(f"/api/links/{links[0]['id']}", {"right": False}).status_code == 409
    assert team.asha.get("/api/log/check").json() == {"intact": True}


def test_a_removed_link_is_remembered(team):
    decision(team.asha, "Database", "Postgres")
    bot = team.ravi.agent()
    said = tell(bot, task="Writing the Postgres migrations")
    assert [x["value"] for x in said["may_rely_on"]] == ["Postgres"]
    said = tell(bot, task="Writing the Postgres migrations", unrelated=[said["may_rely_on"][0]["id"]])
    assert said["may_rely_on"] == []
    assert tell(bot, task="Writing the Postgres migrations")["may_rely_on"] == []
    assert team.ravi.get("/api/doubts").json()["links"] == []


def test_a_link_from_a_private_card_is_seen_by_nobody_else(team):
    decision(team.asha, "Database", "Postgres")
    team.ravi.card("Migrations", shared=False, value="", type="task", text="Write the Postgres migrations.")
    link = team.ravi.get("/api/doubts").json()["links"][0]
    assert team.asha.get("/api/doubts").json()["links"] == []
    events = team.asha.state()["events"]
    assert team.asha.post(f"/api/links/{link['id']}", {"right": True}).status_code == 404
    team.ravi.ok(f"/api/links/{link['id']}", {"right": True})
    assert team.asha.state()["events"] == events
