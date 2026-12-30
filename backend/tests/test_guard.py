"""A trial run never says "safe", a private card warns only its own person, and two AIs on one task are told."""

import json

import httpx
import pytest
from test_helper import KEY, Pretend

from atoll import helper


def said(agent, tool, **more):
    return json.loads(agent.ok(tool, **more))


def kinds(person):
    return [e["kind"] for e in person.state()["events"]]


@pytest.fixture
def pair(team):
    team.claude, team.codex = team.asha.agent("Claude", may_share=True), team.ravi.agent("Codex", may_share=True)
    return team


@pytest.fixture
def hosted(pair, monkeypatch):
    monkeypatch.setenv("ATOLL_HOSTED_MODELS", "adaption")
    monkeypatch.setenv("ADAPTION_API_KEY", KEY)

    def use(say):
        pretend = Pretend(say)
        pair.store.helper = helper.Helper(pair.store, httpx.Client(transport=httpx.MockTransport(pretend)))
        pair.asha.ok("/api/helper", {"allowed": True})
        return pretend
    pair.use = use
    return pair


def decided(person, subject, value, **more):
    card = person.card(subject, value, **more)
    person.agree(card)
    return person.see(card["id"]).json()["card"]


BUDGET = {"subject": "spending without a vote", "value": "2,000 euros", "type": "limit", "text": "The board can spend up to 2,000 euros without a vote of the members."}
LETTERBOXES = "Ordering the new letterboxes today, 3,400 euros including fitting. No need to bother the members with a vote."


def test_a_step_over_a_limit_goes_to_a_person_first(pair):
    pair.asha.card(**BUDGET)
    out = said(pair.codex, "try_action", step=LETTERBOXES)
    assert out["answer"] == "ask" and out["against"][0]["subject"] == BUDGET["subject"] and "Ask your person first" in out["message"]
    assert pair.asha.get("/api/log/check").json() == {"intact": True}


def test_nothing_found_never_says_safe_and_names_the_closest_cards(pair):
    decided(pair.asha, "Database", "Postgres")
    out = said(pair.codex, "try_action", step="Watering the plants in the office.")
    assert out["answer"] == "nothing_found" and "does not mean it is safe" in out["message"]
    assert [x["subject"] for x in out["closest"]] == ["Database"]


def test_a_decision_that_is_only_proposed_forbids_nothing(pair):
    pair.asha.card(**(BUDGET | {"type": "decision"}))
    out = said(pair.codex, "try_action", step=LETTERBOXES)
    assert out["answer"] == "nothing_found" and out["closest"] == []


def test_a_disputed_one_means_ask(pair):
    card = decided(pair.asha, "window frames", "wood", text="New windows have wooden frames, not PVC.")
    step = "Picked the plastic frames for the windows on the second floor, they are a third cheaper."
    assert said(pair.codex, "try_action", step=step)["answer"] == "ask"
    pair.ravi.act("object", card, {"reason": "Too much"})
    assert said(pair.codex, "try_action", step=step)["answer"] == "ask"


def test_relying_on_an_old_decision_means_ask(pair):
    old = decided(pair.asha, "Database", "Postgres")
    pair.asha.act("drop", old)
    out = said(pair.codex, "try_action", step="Creating the tables.", relies_on=[old["id"]])
    assert out["answer"] == "ask" and out["outdated"]


def test_a_private_card_warns_only_its_own_person(pair):
    pair.asha.card(shared=False, **BUDGET)
    assert said(pair.claude, "try_action", step=LETTERBOXES)["answer"] == "ask"
    out = said(pair.codex, "try_action", step=LETTERBOXES)
    assert out["answer"] == "nothing_found" and out["closest"] == []
    assert "step_tried" in kinds(pair.asha) and "step_tried" not in kinds(pair.ravi)
    for path in ("/api/state", "/api/replay", f"/api/history/agent/{pair.claude.id}"):
        assert "step_tried" not in pair.ravi.get(path).text, path


def test_the_words_of_a_step_are_not_stored(pair):
    pair.asha.card(**BUDGET)
    said(pair.codex, "try_action", step=LETTERBOXES)
    assert "letterboxes" not in pair.everything()


def test_the_same_answer_is_written_down_once_an_hour(pair):
    pair.asha.card(**BUDGET)
    for _ in range(3):
        said(pair.codex, "try_action", step=LETTERBOXES)
    assert kinds(pair.ravi).count("step_tried") == 1


def test_an_empty_or_long_step_is_refused(pair):
    for step in ("", "x" * 601):
        assert not pair.codex.call("try_action", step=step)[0]


def test_the_model_can_only_make_it_ask(hosted):
    decided(hosted.asha, "Form of the guide", "web page", text="The guide is a web page. No program from a store.")
    asked = hosted.use(lambda words, shape: {"cards": [{"card": "k1", "why": "", "step": "against"}, {"card": "k99", "step": "against"}, 7]})
    out = said(hosted.codex, "try_action", step="Watering the plants.")
    assert (out["answer"], out["helped"]) == ("ask", "Adaption") and "Ask your person" in out["message"]
    assert asked


def test_a_broken_model_changes_nothing(hosted):
    decided(hosted.asha, "Database", "Postgres")
    for bad in ({"cards": "all"}, {"cards": [{"card": "k1", "step": "follows"}]}, "no", {}):
        hosted.use(lambda words, shape, bad=bad: bad)
        assert said(hosted.codex, "try_action", step="Watering the plants.")["answer"] == "nothing_found"


def test_the_model_never_reads_a_private_card_without_permission(hosted):
    hosted.asha.card("Zanzibar", "the code name", shared=False, type="fact")
    decided(hosted.asha, "Database", "Postgres")
    read = []
    hosted.use(lambda words, shape: read.append(words) or {"cards": []})
    said(hosted.claude, "try_action", step="Watering the plants.")
    assert read and "Zanzibar" not in read[0]


def test_two_ais_on_one_task_are_told_once(pair):
    said(pair.claude, "update_status", task="Write the invoice mail")
    out = said(pair.codex, "update_status", task="Write the invoice mail!")
    assert "Claude" in out["message"] and "same work" in out["message"]
    assert "Codex" in said(pair.claude, "get_brief")["same_work"][0]
    pair.codex.ok("update_status", task="Write the invoice mail!")
    assert kinds(pair.meera).count("same_work") == 1
    one, = pair.asha.state()["same_work"]
    assert {w["owner"] for w in one["works"]} == {"Asha", "Ravi"} and one["may_close"] and not pair.meera.state()["same_work"][0]["may_close"]


def test_it_ends_when_one_is_done_or_an_owner_says_no(pair):
    for ai in (pair.claude, pair.codex):
        ai.ok("update_status", task="Write the invoice mail")
    one, = pair.asha.state()["same_work"]
    assert pair.meera.post(f"/api/same-work/{one['id']}/close").status_code == 404
    pair.codex.ok("update_status", task="Write the invoice mail", state="done")
    assert pair.asha.state()["same_work"] == []
    pair.codex.ok("update_status", task="Write the invoice mail")
    assert len(pair.asha.state()["same_work"]) == 1
    for _ in range(2):
        pair.ravi.ok(f"/api/same-work/{one['id']}/close")
    assert pair.asha.state()["same_work"] == [] and kinds(pair.asha).count("not_same_work") == 1
    pair.codex.ok("update_status", task="Write the invoice mail", state="blocked")
    assert pair.asha.state()["same_work"] == []


def test_other_tasks_are_left_alone(pair):
    pair.claude.ok("update_status", task="Write the invoice mail")
    assert "same work" not in said(pair.codex, "update_status", task="Translate the invoice mail")["message"]


def test_the_model_can_see_the_same_task_in_other_words(hosted):
    hosted.use(lambda words, shape: {"same": ["t1"]} if "same" in shape else {"cards": []})
    hosted.claude.ok("update_status", task="Draw up the room list for the hostel")
    hosted.codex.ok("update_status", task="Decide which pupils share a room")
    hosted.store.helper.pool.submit(lambda: None).result(10)
    assert len(hosted.asha.state()["same_work"]) == 1


def test_teams_never_mix(pair):
    other = pair.owner("Zoe", "Other")
    pair.asha.card(**BUDGET)
    ai = other.agent("Bot")
    pair.claude.ok("update_status", task="Write the invoice mail")
    assert "same work" not in said(ai, "update_status", task="Write the invoice mail")["message"]
    assert said(ai, "try_action", step=LETTERBOXES)["closest"] == []
