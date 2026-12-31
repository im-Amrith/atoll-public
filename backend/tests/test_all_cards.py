"""With 100 cards or fewer the model reads all that the asker may see, and never one more."""

from atoll import ask
from test_helper import Pretend, ready  # noqa: F401


def picks(word):
    """A model that finds the card that holds a word, and answers with it."""
    def say(words, shape):
        lines = [x for x in words.splitlines() if '"subject"' in x and word in x]
        return {"cards": [x.split('"id": "')[1].split('"')[0] for x in lines], "fit": "answers" if lines else "none"}
    return Pretend(say)


def test_a_card_that_shares_no_word_with_the_question_is_found(ready):  # noqa: F811
    for n in range(30):
        ready.asha.card(f"Topic number {n}", f"Holiday plan {n}")
    ready.ravi.card("Drones", "Not allowed", text="Nobody flies a drone.")
    ready.use(picks("Drones"))
    got = ready.asha.ok("/api/ask", {"question": "are flying cameras fine on a holiday plan?"})
    assert [c["subject"] for c in got["cards"]] == ["Drones"] and got["helped"]


def test_private_cards_stay_out_and_the_owners_own_go_only_with_their_yes(ready):  # noqa: F811
    ready.asha.card("Lunch", "Noon")
    ready.ravi.card("Salary", "RAVISECRET", shared=False)
    ready.asha.card("Rent", "ASHASECRET", shared=False)
    pretend = picks("Lunch")
    ready.use(pretend)
    ready.asha.ok("/api/ask", {"question": "when do we eat?"})
    assert pretend.sent and "RAVISECRET" not in str(pretend.sent) and "ASHASECRET" not in str(pretend.sent)
    ready.asha.ok("/api/helper/private", {"allowed": True})
    ready.asha.ok("/api/ask", {"question": "when do we eat today then?"})
    assert "ASHASECRET" in str(pretend.sent) and "RAVISECRET" not in str(pretend.sent)


def test_a_large_team_still_sends_only_the_closest(ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ask, "ALL", 25)
    for n in range(26):
        ready.asha.card(f"Lunch place {n}", f"Room {n}")
    pretend = picks("Lunch")
    ready.use(pretend)
    ready.asha.ok("/api/ask", {"question": "which lunch place?"})
    assert pretend.sent[-1].count('"subject"') == ask.SENT


def test_code_keeps_only_the_named_persons_cards_in_a_list(ready):  # noqa: F811
    ready.asha.card("Lunch time", "Noon")
    ready.ravi.card("Lunch room", "Second floor")
    ready.ravi.card("Lunch bill", "Shared")
    ready.use(picks("Lunch"))
    got = ready.asha.ok("/api/ask", {"question": "which lunch cards are from Ravi?"})
    assert {c["subject"] for c in got["cards"]} == {"Lunch room", "Lunch bill"}


def test_a_failing_model_leaves_the_rules_answer(ready):  # noqa: F811
    ready.asha.card("Database", "Postgres")
    ready.use(Pretend(status=500))
    got = ready.asha.ok("/api/ask", {"question": "which database?"})
    assert got["cards"][0]["value"] == "Postgres" and not got["helped"]
