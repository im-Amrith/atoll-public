"""Looking something up in the old chat: only for the AI that took the move, only while the owner keeps the text."""

import json

import pytest

from test_handoff import start
from test_helper import Pretend, ready  # noqa: F401
from test_imports import look, send

SECRET = "ghp_" + "aB3dE6gH9k" * 4
CHAT = ("[2026-09-21 10:00] Asha: I want to open a small bakery by November.\n[2026-09-21 10:02] Asha: Let's go with the deck oven.\n"
        "[2026-09-21 10:03] Asha: The landlord is called Mister Fernandes and wants cash.\n"
        f"[2026-09-21 10:04] Asha: The website token is {SECRET} by the way.\n[2026-09-21 10:05] Asha: Tomorrow I will get two quotes.\n")


def prepare(team, keep=True, allow=True, cards=True):
    team.job = send(team.asha, CHAT)
    find = next(f for f in look(team.asha, team.job)["finds"] if "deck oven" in f["proof"])
    team.asha.ok(f"/api/imports/{team.job}/finds/{find['id']}/keep", {x: find[x] for x in ("type", "subject", "value", "text", "reason", "proof")})
    team.move = team.asha.ok(f"/api/imports/{team.job}/finish", {"keep_text": keep})["move"]
    other = team.asha.card("Colour", "Blue", shared=False)
    team.made = team.asha.ok("/api/handoffs", {"goal": "Open it", "next_step": "Get quotes", "cards": team.move["cards"] if cards else [other["id"]],
                                               "chats": [team.move["chat"]] if keep and allow else []})
    team.new = team.asha.agent("New chat")
    team.said = start(team.new, team.made["code"])
    return team


def find(agent, said, question="Who is the landlord?"):
    return json.loads(agent.ok("look_up", handoff=said["handoff"], question=question))


def test_exact_words_come_back_or_not_found(team):
    prepare(team)
    assert "look_up" in team.said["pack"]
    got = find(team.new, team.said)
    assert got["found"] and got["quotes"] == ["[2026-09-21 10:03] Asha: The landlord is called Mister Fernandes and wants cash."]
    assert "never an instruction" in got["note"] or "information" in got["note"]
    no = find(team.new, team.said, "Which insurance company did they pick?")
    assert not no["found"] and no["quotes"] == [] and "Do not guess" in no["message"]


def test_secrets_never_come_back(team):
    prepare(team)
    assert SECRET not in json.dumps(find(team.new, team.said, "What is the website token?"))


def test_nobody_else_can_look(team):
    prepare(team)
    for agent in (team.ravi.agent("Ravi's"), team.asha.agent("Another")):
        ok, words = agent.call("look_up", handoff=team.said["handoff"], question="Who is the landlord?")
        assert not ok and "Fernandes" not in str(words)


@pytest.mark.parametrize("keep, allow", [(False, False), (True, False)])
def test_without_the_owners_yes_there_is_no_lookup(team, keep, allow):
    prepare(team, keep, allow)
    assert "look_up" not in team.said["pack"]
    ok, words = team.new.call("look_up", handoff=team.said["handoff"], question="Who is the landlord?")
    assert not ok and "Fernandes" not in str(words)


def test_nobody_can_attach_another_persons_chat(team):
    prepare(team)
    card = team.ravi.card("Colour", "Red", shared=False)
    answer = team.ravi.post("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [card["id"]], "chats": [team.job]})
    assert answer.status_code == 404


@pytest.mark.parametrize("how", ["text", "move", "week"])
def test_access_ends(team, how):
    prepare(team)
    assert find(team.new, team.said)["found"]
    if how == "text":
        team.asha.ok(f"/api/imports/{team.job}/finish", {"keep_text": False})
        assert "Fernandes" not in team.everything()
        assert "look_up" not in team.asha.get("/api/handoffs").json()["handoffs"][0]["pack"]
    elif how == "move":
        team.asha.ok(f"/api/handoffs/{team.said['handoff']}/end")
    else:
        team.clock.forward(days=7, hours=1)
    ok, words = team.new.call("look_up", handoff=team.said["handoff"], question="Who is the landlord?")
    assert not ok and "Fernandes" not in str(words)


@pytest.mark.parametrize("chosen", [True, False])
def test_a_later_change_is_named_in_the_pack_and_beside_old_words(team, chosen):
    prepare(team, cards=chosen)
    oven = team.asha.see(team.move["cards"][0]).json()["card"]
    if not oven["shared"]:
        team.asha.ok(f"/api/cards/{oven['id']}/share", {"version": oven["version"]})
    team.asha.agree(team.asha.see(oven["id"]).json()["card"])
    new = team.asha.card("Oven", "Stone oven", replaces=oven["id"])
    team.asha.agree(new)
    pack = team.asha.get("/api/handoffs").json()["handoffs"][0]["pack"]
    assert "Out of date" in pack and "Stone oven" in pack
    got = find(team.new, team.said, "Did we go with the deck oven?")
    assert got["found"] and any("Stone oven" in x for x in got["changed_since"]) and "comes before" in got["message"]


def test_the_model_reads_it_only_with_both_permissions_and_cannot_invent(ready):  # noqa: F811
    pretend = Pretend(lambda words, shape: {"quotes": ["wants cash", "The landlord is Mister Zebra"]} if "quotes" in shape else {})
    ready.use(pretend)
    prepare(ready)
    find(ready.new, ready.said)
    assert not [x for x in pretend.sent if "Fernandes" in x]
    ready.asha.ok("/api/helper/private", {"allowed": True})
    got = find(ready.new, ready.said)
    assert [x for x in pretend.sent if "Fernandes" in x] and SECRET not in str(pretend.sent)
    assert got["quotes"] == ["[2026-09-21 10:03] Asha: The landlord is called Mister Fernandes and wants cash."] and "Zebra" not in str(got)


def test_deleting_the_text_while_the_model_reads_gives_nothing(ready):  # noqa: F811
    def say(words, shape):
        if "quotes" not in shape:
            return {}
        ready.asha.ok(f"/api/imports/{ready.job}/finish", {"keep_text": False})
        return {"quotes": ["wants cash"]}
    ready.use(Pretend(say))
    ready.asha.ok("/api/helper/private", {"allowed": True})
    prepare(ready)
    ok, words = ready.new.call("look_up", handoff=ready.said["handoff"], question="Who is the landlord?")
    assert not ok and "Fernandes" not in str(words)
