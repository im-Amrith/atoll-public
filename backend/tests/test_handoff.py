"""Moving a chat: only its owner's AIs, no answers kept, and doubt never counts as right."""

import json

import httpx
import pytest

from atoll import db, handoff, helper
from test_helper import KEY, Pretend


def make(person, cards, goal="Open the shop", next_step="Call the printer"):
    return person.ok("/api/handoffs", {"goal": goal, "next_step": next_step, "cards": [c["id"] for c in cards]})


def start(agent, code):
    return json.loads(agent.ok("start_handoff", code=code))


def answer(agent, said, **answers):
    return json.loads(agent.ok("answer_quiz", handoff=said["handoff"], round=said["round"], answers=answers))


@pytest.fixture
def moved(team):
    team.cards = [team.asha.card("Database", "Postgres", shared=False), team.asha.card("Refund time", "14 days", shared=False)]
    team.made = make(team.asha, team.cards)
    team.new = team.asha.agent("New chat")
    return team


def test_the_score_climbs_and_only_wrong_cards_are_sent_again(moved):
    said = start(moved.new, moved.made["code"])
    assert "Postgres" in said["pack"] and len(said["questions"]) == 4
    ids = {q["question"]: q["id"] for q in said["questions"]}
    db_q, refund = (next(i for w, i in ids.items() if s in w) for s in ("Database", "Refund"))
    said = answer(moved.new, said, goal="Open the shop", next="Call the printer", **{db_q: "MongoDB", refund: "two weeks"})
    assert said["score"] == "3 of 4" and [q["id"] for q in said["questions"]] == [db_q]
    assert "Postgres" in str(said["read_again"]) and "14 days" not in str(said["read_again"])
    said = answer(moved.new, said, **{db_q: "PostgreSQL"})
    assert said["score"] == "4 of 4" and said["done"] and said["passed"]
    seen = moved.asha.get("/api/handoffs").json()["handoffs"][0]
    assert seen["scores"] == [3, 4] and seen["questions"] == 4 and seen["state"] == "done"


def test_nobody_else_can_use_or_see_it(moved):
    ravis = moved.ravi.agent("Ravi's")
    assert not ravis.call("start_handoff", code=moved.made["code"])[0]
    assert moved.ravi.get("/api/handoffs").json()["handoffs"] == []
    said = start(moved.new, moved.made["code"])
    assert not ravis.call("answer_quiz", handoff=said["handoff"], round=1, answers={})[0]
    assert moved.ravi.post(f"/api/handoffs/{said['handoff']}/answer", {"round": 1, "answers": {}}).status_code == 404
    assert moved.ravi.post(f"/api/handoffs/{said['handoff']}/end").status_code == 404
    assert not [e for e in moved.ravi.state()["events"] if e["kind"].startswith("handoff")]
    assert [e for e in moved.asha.state()["events"] if e["kind"] == "handoff_made"]


def test_a_pack_holds_only_cards_that_its_owner_may_see(team):
    secret = team.ravi.card("Salary", "SECRETVALUE", shared=False)
    assert team.asha.post("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [secret["id"]]}).status_code == 404


def test_the_code_works_for_one_ai_and_one_day_and_only_its_hash_is_kept(moved):
    code = moved.made["code"]
    assert code not in moved.everything()
    first = start(moved.new, code)
    assert start(moved.new, code)["handoff"] == first["handoff"]  # its answer may have been lost on the way
    assert not moved.asha.agent("Another").call("start_handoff", code=code)[0]
    late = make(moved.asha, moved.cards)["code"]
    moved.clock.forward(hours=25)
    assert not moved.new.call("start_handoff", code=late)[0]


def test_answers_are_never_kept(moved):
    said = start(moved.new, moved.made["code"])
    answer(moved.new, said, goal="ZEBRAWORD", next="ZEBRAWORD")
    assert "ZEBRAWORD" not in moved.everything()


def test_a_repeated_answer_counts_once_and_a_quiz_ends_after_three_rounds(moved):
    said = start(moved.new, moved.made["code"])
    first = answer(moved.new, said, goal="Open the shop")
    again = answer(moved.new, said, goal="Open the shop", next="Call the printer")
    assert again["round"] == first["round"] == 2 and again["score"] == first["score"] == "1 of 4"
    for _ in range(2):
        first = answer(moved.new, first)
    assert first["done"] and not first["passed"] and first["questions"] == []
    assert not moved.new.call("answer_quiz", handoff=said["handoff"], round=4, answers={})[0]


def test_a_card_that_the_team_overruled_is_given_as_out_of_date(moved):
    team = moved.ravi.card("Database", "MariaDB")
    assert moved.meera.agree(moved.meera.see(team["id"]).json()["card"]).status_code == 200
    pack = start(moved.new, moved.made["code"])["pack"]
    assert "Out of date: Database was Postgres" in pack and "MariaDB" in pack


def test_a_person_can_paste_the_answers_and_moving_agrees_nothing(moved):
    seen = moved.asha.get("/api/handoffs").json()["handoffs"][0]
    said = moved.asha.ok(f"/api/handoffs/{seen['id']}/answer", {"round": 1, "answers": {"goal": "Open the shop"}})
    assert said["score"] == "1 of 4"
    assert {c["status"] for c in moved.asha.state()["cards"]} == {"proposed"}
    assert moved.asha.get("/api/log/check").json() == {"intact": True}


def test_ending_it_deletes_its_words_and_so_do_seven_days(moved):
    seen = moved.asha.get("/api/handoffs").json()["handoffs"][0]
    moved.asha.ok(f"/api/handoffs/{seen['id']}/end")
    make(moved.asha, moved.cards, goal="ANOTHERGOAL")
    moved.clock.forward(days=8)
    handoff.sweep(moved.store)
    assert "Open the shop" not in moved.everything() and "ANOTHERGOAL" not in moved.everything()


def test_the_model_judges_only_unclear_answers_and_only_with_both_permissions(moved, monkeypatch):
    monkeypatch.setenv("ATOLL_HOSTED_MODELS", "adaption")
    monkeypatch.setenv("ADAPTION_API_KEY", KEY)
    pretend = Pretend(lambda words, _: {"answers": [{"id": "a1", "same": "yes"}, {"id": "a99", "same": "yes"}]})
    moved.store.helper = helper.Helper(moved.store, httpx.Client(transport=httpx.MockTransport(pretend)))
    said = start(moved.new, moved.made["code"])
    said = answer(moved.new, said, goal="Get the store running")
    assert said["score"] == "0 of 4" and pretend.sent == []
    moved.asha.ok("/api/helper", {"allowed": True})
    moved.asha.ok("/api/helper/private", {"allowed": True})
    refund = next(q["id"] for q in said["questions"] if "Refund" in q["question"])
    said = answer(moved.new, said, goal="Get the store running", **{refund: "30 days"})
    assert said["score"] == "1 of 4" and len(pretend.sent) == 1 and "30 days" not in pretend.sent[0]  # another number is wrong, whatever a model says


def test_secrets_are_removed_from_what_the_person_writes(moved):
    make(moved.asha, moved.cards, goal="Use ghp_" + "aB3dE6gH9k" * 4)
    assert "aB3dE6gH9k" not in moved.everything()


def test_deleting_the_team_deletes_it(moved):
    moved.asha.ok("/api/team/delete", {"name": "Coconut"})
    with moved.engine.connect() as c:
        assert not c.execute(db.handoff.select()).all()


def side(person, first, second):
    pairs = person.ok("/api/handoffs/compare", {"first": [c["id"] for c in first], "second": [c["id"] for c in second]})["pairs"]
    return {(x["kind"], (x["first"] or {}).get("value"), (x["second"] or {}).get("value")) for x in pairs}


def test_two_chats_side_by_side(team):
    a, card = team.asha, lambda s, v: team.asha.card(s, v, shared=False)
    first = [card("Database", "Postgres"), card("Refund time", "14 days"), card("Main font", "Inter")]
    second = [card("our database", "PostgreSQL"), card("Refund time", "30 days"), card("Office lunch", "Rice")]
    before = a.state()["cards"]
    assert side(a, first, second) == {("both", "Postgres", "PostgreSQL"), ("disagree", "14 days", "30 days"), ("first", "Inter", None), ("second", None, "Rice")}
    assert a.state()["cards"] == before


def test_what_is_left_open_never_looks_decided(team):
    x, y = (team.asha.card("Refund time", v, shared=False) for v in ("14 days", "30 days"))
    made = team.asha.ok("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [], "open": [[x["id"], y["id"]]]})
    said = start(team.asha.agent(), made["code"])
    line = next(w for w in said["pack"].splitlines() if "14 days" in w)
    assert line.startswith("- Still open") and "30 days" in line and not [q for q in said["questions"] if "Refund" in q["question"]]
    assert {c["status"] for c in team.asha.state()["cards"]} == {"proposed"}


def test_the_team_can_decide_it_meanwhile(team):
    x, y = team.asha.card("Refund time", "14 days"), team.asha.card("Refund time", "30 days")
    made = team.asha.ok("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [], "open": [[x["id"], y["id"]]]})
    assert team.ravi.agree(team.ravi.see(y["id"]).json()["card"]).status_code == 200
    said = start(team.asha.agent(), made["code"])
    assert "Still open" not in said["pack"] and "30 days (agreed by the team)" in said["pack"]


def test_merging_shows_nothing_that_the_person_may_not_see(team):
    mine, secret = team.asha.card("Database", "Postgres"), team.ravi.card("Salary", "SECRETVALUE", shared=False)
    for path, body in (("/api/handoffs/compare", {"first": [mine["id"]], "second": [secret["id"]]}),
                       ("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [], "open": [[mine["id"], secret["id"]]]})):
        reply = team.asha.post(path, body)
        assert reply.status_code == 404 and "SECRETVALUE" not in reply.text


def test_finishing_an_import_suggests_a_move_and_saves_none_of_it(team):
    from test_imports import look, send
    job = send(team.asha, "[2026-09-21 10:00] Asha: I want to open a small bakery by November.\n[2026-09-21 10:01] Assistant: Good. Which oven?\n"
               "[2026-09-21 10:02] Asha: Let's go with the deck oven.\n[2026-09-21 10:03] Asha: Tomorrow I will get two quotes for it.\n")
    find = look(team.asha, job)["finds"][0]
    team.asha.ok(f"/api/imports/{job}/finds/{find['id']}/keep", {k: find[k] for k in ("type", "subject", "value", "text", "reason", "proof")})
    move = team.asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})["move"]
    assert "small bakery" in move["goal"] and "two quotes" in move["next_step"] and len(move["cards"]) == 1
    assert "small bakery" not in team.everything()
    assert team.asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})["move"] == {}


def test_the_owners_open_page_hears_of_every_round_and_nobody_elses_does(moved):
    heard = {"asha": [], "ravi": []}
    people = {p["name"].lower(): p["id"] for p in moved.asha.state()["people"]}
    with moved.engine.connect() as c:
        team_id = c.scalar(db.team.select().with_only_columns(db.team.c.id))
    said = start(moved.new, moved.made["code"])
    stops = [moved.store.live.listen(team_id, people[n], heard[n].append) for n in heard]
    answer(moved.new, said, goal="Open the shop")
    assert heard["asha"] and not heard["ravi"]
    [stop() for stop in stops]
