"""Only a person can agree. Invites, keys, PINs, sessions and requests from other sites."""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import PIN, SITE, Person


def test_a_person_agrees_and_their_name_is_recorded(team):
    card = team.asha.card()
    reply = team.ravi.agree(team.ravi.see(card["id"]).json()["card"])
    assert reply.status_code == 200
    seen = team.meera.see(card["id"]).json()["card"]
    assert (seen["status"], seen["in_force"], seen["agreed_by"]) == ("agreed", True, "Ravi")


PERSON_ONLY = [
    ("POST", "/api/cards/{c}/agree"), ("POST", "/api/cards/{c}/settle"),
    ("POST", "/api/cards/{c}/drop"), ("POST", "/api/cards/{c}/object"),
    ("POST", "/api/cards/{c}/share"), ("POST", "/api/cards/{c}/delete"),
    ("POST", "/api/cards/{c}/edit"), ("POST", "/api/cards"), ("POST", "/api/agents"),
    ("POST", "/api/invites"), ("POST", "/api/team/delete"), ("POST", "/api/pin/check"),
    ("GET", "/api/state"), ("GET", "/api/live"), ("GET", "/api/log/check"),
]


@pytest.mark.parametrize("method,path", PERSON_ONLY)
def test_an_agent_key_is_refused_wherever_a_person_is_needed(team, method, path):
    card = team.asha.card()
    agent = team.asha.agent(may_share=True)
    stranger = Person(team, "nobody")
    for headers in ({"Authorization": f"Bearer {agent.key}"},
                    {"Cookie": f"atoll_session={agent.key}"}):
        response = stranger.http.request(
            method, path.format(c=card["id"]), headers={**headers, "Idempotency-Key": "k"},
            json={"version": card["version"], "pin": PIN, "replacing": []})
        assert response.status_code == 401, (path, response.text)
    assert stranger.post("/api/signin", {"key": agent.key}).status_code == 401
    assert team.asha.see(card["id"]).json()["card"]["status"] == "proposed"


def test_no_tool_lets_an_ai_agree(team):
    agent = team.asha.agent(may_share=True)
    names = {t["name"] for t in agent.rpc("tools/list").json()["result"]["tools"]}
    assert names == {"get_brief", "share_card", "find_decision", "update_status", "confirm_change", "start_handoff", "answer_quiz", "look_up", "ask_agent", "reply", "try_action"}
    made = agent.share(status="agreed", in_force=True, agreed_by="Asha")
    card = team.asha.see(made["card"]["id"]).json()["card"]
    assert (card["status"], card["in_force"]) == ("proposed", False)


@pytest.mark.parametrize("action", ["agree", "drop", "settle"])
def test_the_pin_is_needed_again_after_30_minutes(team, action):
    card = team.asha.card()
    if action != "agree":
        card = team.asha.agree(card).json()["card"]
    if action == "settle":
        card = team.ravi.act("object", card, {"reason": "Too slow"}).json()["card"]
        card = team.asha.see(card["id"]).json()["card"]
    body = {"replacing": []} if action == "agree" else {"keep": True} if action == "settle" else {}
    team.clock.forward(minutes=31)
    refused = team.asha.act(action, card, body)
    assert (refused.status_code, refused.json()["code"]) == (403, "pin_needed")
    team.asha.ok("/api/pin/check", {"pin": PIN})
    assert team.asha.act(action, card, body).status_code == 200


def test_the_pin_lasts_30_minutes_and_is_per_browser(team):
    card = team.asha.card()
    team.clock.forward(minutes=29)
    assert team.asha.agree(card).status_code == 200
    other = Person(team, "Asha")
    other.ok("/api/signin", {"key": team.asha.key})
    new = other.card("Hosting", "Render")
    assert other.agree(new).json()["code"] == "pin_needed"


def test_guessing_the_pin_locks_it(team):
    for _ in range(5):
        assert team.asha.post("/api/pin/check", {"pin": "111222"}).json()["code"] == "pin_wrong"
    locked = team.asha.post("/api/pin/check", {"pin": PIN})
    assert (locked.status_code, locked.json()["code"]) == (429, "pin_locked")
    # A second browser does not give more tries.
    other = Person(team, "Asha")
    other.ok("/api/signin", {"key": team.asha.key})
    assert other.post("/api/pin/check", {"pin": PIN}).status_code == 429
    team.clock.forward(minutes=16)
    team.asha.ok("/api/pin/check", {"pin": PIN})


def test_guessing_the_pin_in_parallel_gives_no_extra_tries(team):
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(
            lambda i: team.asha.post("/api/pin/check", {"pin": f"11122{i % 10}"}).status_code,
            range(12)))
    assert sorted(codes) == [403] * 5 + [429] * 7


@pytest.mark.parametrize("pin", ["", "12345", "abcdef", "000000", "123456", "654321", "1" * 65])
def test_weak_pins_are_refused(world, pin):
    person = Person(world, "Asha")
    person.ok("/api/teams", {"team": "T", "name": "Asha"})
    assert person.post("/api/pin", {"pin": pin}).status_code == 422


def test_a_pin_cannot_be_replaced_with_only_a_session(team):
    assert team.asha.post("/api/pin", {"pin": "864209"}).status_code == 409
    team.asha.ok("/api/pin/check", {"pin": PIN})


def test_an_invite_works_once(team):
    invite = team.asha.ok("/api/invites", {"name": "Dev"})["invite"]
    people = [Person(team, "Dev") for _ in range(6)]
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda p: p.post("/api/join", {"invite": invite}).status_code, people))
    assert sorted(codes) == [200] + [404] * 5
    assert [p["name"] for p in team.asha.state()["people"]].count("Dev") == 1


def test_an_invite_expires_after_7_days(team):
    first = team.asha.ok("/api/invites", {"name": "Dev"})["invite"]
    second = team.asha.ok("/api/invites", {"name": "Eva"})["invite"]
    team.clock.forward(days=6, hours=23)
    assert Person(team, "Dev").post("/api/join", {"invite": first}).status_code == 200
    team.clock.forward(hours=2)
    late = Person(team, "Eva").post("/api/join", {"invite": second})
    never = Person(team, "Eva").post("/api/join", {"invite": "atl_i_never"})
    assert late.status_code == 404
    assert late.json() == never.json()


def test_only_the_team_owner_invites_and_removes(team):
    assert team.ravi.post("/api/invites", {"name": "Dev"}).status_code == 403
    assert team.ravi.post(f"/api/people/{team.meera.id}/remove").status_code == 403
    assert team.ravi.post(f"/api/people/{team.meera.id}/invite").status_code == 403


def test_a_lost_key_gets_a_new_one_and_the_old_key_stops(team):
    mine = team.ravi.card("Notes", "Private thing", shared=False)
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    assert team.ravi.get("/api/state").status_code == 401
    assert Person(team, "Ravi").post("/api/signin", {"key": team.ravi.key}).status_code == 401
    again = Person(team, "Ravi")
    again.enter(again.ok("/api/join", {"invite": invite}))
    assert again.id == team.ravi.id
    assert again.see(mine["id"]).status_code == 200
    assert Person(team, "Ravi").post("/api/signin", {"key": team.ravi.key}).status_code == 401
    # Everyone can see that it happened, because the team owner could have done it themselves.
    assert "key_replaced" in [e["kind"] for e in team.meera.state()["events"]]


def test_a_lost_key_also_disconnects_that_persons_ais_and_says_which(team):
    first, second = team.ravi.agent("Claude"), team.ravi.agent("Codex on the laptop", "codex")
    stopped = team.ravi.agent("Old one")
    team.ravi.ok(f"/api/agents/{stopped.id}/stop")
    meeras = team.meera.agent("Meera's AI")
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    for agent in (first, second):
        assert agent.rpc("tools/list").status_code == 401
        assert agent.hook("SessionStart").status_code == 401
    assert meeras.rpc("tools/list").status_code == 200

    again = Person(team, "Ravi")
    again.enter(again.ok("/api/join", {"invite": invite}))

    def waiting(person):
        return {a["name"] for a in person.state()["agents"] if a["reconnect"]}
    assert waiting(again) == {"Claude", "Codex on the laptop"}  # not the one Ravi had stopped before
    assert waiting(team.asha) == waiting(team.meera) == set()  # it is Ravi's list
    kinds = [e["kind"] for e in team.meera.state()["events"]]
    assert kinds.count("agent_stopped") == 3 and "key_replaced" in kinds

    # Only Ravi can settle it. Connecting again gives a new key. The old one stays dead.
    assert team.meera.post(f"/api/agents/{first.id}/leave").status_code == 404
    assert team.meera.post("/api/agents", {"name": "x", "tool": "codex", "again": first.id}).status_code == 404
    new = again.ok("/api/agents", {"name": "Claude", "tool": "claude-code", "again": first.id})
    assert new["key"] != first.key and first.rpc("tools/list").status_code == 401
    assert waiting(again) == {"Codex on the laptop"}
    again.ok(f"/api/agents/{second.id}/leave")
    assert waiting(again) == set()
    assert team.asha.get("/api/log/check").json() == {"intact": True}


def test_the_owners_ais_stop_too_when_the_server_makes_a_new_key(team):
    from atoll import keys
    agent = team.asha.agent("Claude")
    fresh = keys.new_owner_key(team.store, team.asha.state()["team"]["id"])
    assert agent.rpc("tools/list").status_code == 401
    person = Person(team, "Asha")
    person.ok("/api/signin", {"key": fresh})
    assert [a["reconnect"] for a in person.state()["agents"]] == [True]


def test_the_owner_who_lost_a_key_gets_one_from_the_server_script(team):
    from atoll import keys
    fresh = keys.new_owner_key(team.store, team.asha.state()["team"]["id"])
    assert team.asha.get("/api/state").status_code == 401
    person = Person(team, "Asha")
    person.ok("/api/signin", {"key": fresh})
    person.ok("/api/pin", {"pin": "864209"})
    assert person.state()["me"]["owner"] is True


def test_a_session_ends_after_7_days_and_on_sign_out(team):
    team.ravi.ok("/api/signout")
    assert team.ravi.get("/api/state").status_code == 401
    team.clock.forward(days=6, hours=23)
    assert team.asha.get("/api/state").status_code == 200
    team.clock.forward(hours=2)
    assert team.asha.get("/api/state").status_code == 401


@pytest.mark.parametrize("origin", ["https://evil.example", "null", None, "http://127.0.0.1:9999",
                                    "http://127.0.0.1.evil.example:8000"])
def test_another_site_cannot_use_my_sign_in(team, origin):
    card = team.asha.card()
    del team.asha.http.headers["Origin"]
    headers = {"Origin": origin} if origin else {}
    for path in (f"/api/cards/{card['id']}/agree", "/api/agents", "/api/signin", "/api/teams"):
        response = team.asha.http.post(path, headers={**headers, "Idempotency-Key": "k"}, json={
            "version": card["version"], "replacing": [], "name": "x", "tool": "codex",
            "key": team.asha.key, "team": "x"})
        assert (response.status_code, response.json()["code"]) == (403, "other_site")


def test_the_cookie_is_hidden_from_scripts_and_the_page_cannot_be_framed(team):
    person = Person(team, "Asha")
    response = person.post("/api/signin", {"key": team.asha.key})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def test_only_hashes_are_stored(team):
    agent = team.asha.agent()
    invite = team.asha.ok("/api/invites", {"name": "Dev"})["invite"]
    cookie = team.asha.http.cookies["atoll_session"]
    stored = team.everything()
    for secret in (team.asha.key, team.ravi.key, agent.key, invite, cookie, PIN):
        assert secret not in stored
        assert secret.rsplit("_", 1)[-1] not in stored


def test_keys_do_not_appear_in_any_later_reply(team):
    agent = team.asha.agent()
    for path in ("/api/state", "/api/log/check"):
        body = team.asha.get(path).text
        assert agent.key not in body and team.asha.key not in body
        assert not re.search(r"hash|salt|seq", body)


def test_removing_a_person_ends_their_access_and_keeps_their_shared_cards(team):
    shared = team.ravi.card("Hosting", "Render")
    agent = team.ravi.agent()
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    assert team.ravi.get("/api/state").status_code == 401
    assert Person(team, "Ravi").post("/api/signin", {"key": team.ravi.key}).status_code == 401
    assert agent.rpc("tools/list").status_code == 401
    assert team.meera.see(shared["id"]).json()["card"]["owner"] == "Ravi"
    assert team.asha.post(f"/api/people/{team.asha.id}/remove").status_code == 409


def test_deleting_a_team_removes_everything_of_that_team_only(team):
    other = team.owner("Zoya", team="Other")
    kept = other.card("Logo", "Blue")
    team.asha.agree(team.asha.card())
    agent = team.ravi.agent()
    team_id = team.asha.state()["team"]["id"]
    assert team.ravi.post("/api/team/delete", {"name": "Coconut"}).status_code == 403
    assert team.asha.post("/api/team/delete", {"name": "Wrong"}).status_code == 422
    team.asha.ok("/api/team/delete", {"name": "Coconut"})
    assert team_id not in team.everything()
    assert agent.rpc("tools/list").status_code == 401
    assert other.see(kept["id"]).status_code == 200
    assert other.get("/api/log/check").json() == {"intact": True}
