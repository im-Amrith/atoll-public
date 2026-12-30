"""Ships show a person's own imports and moves. Nobody else may see a ship, a crate or any sign of one."""

from test_handoff import answer, make, start
from test_imports import look, send, settle


def harbour(person):
    return person.get("/api/harbour").json()


def everything(person, *others):
    """All that a person's island is drawn from, without the clock."""
    state = person.state()
    state.pop("now")
    return [state, harbour(person), person.get("/api/ripples").json(), person.get("/api/handoffs").json(), person.get("/api/imports").json(),
            *(person.get(f"/api/history/{kind}/{i}").json() for kind, i in others)]


def test_a_ship_comes_with_an_import_and_leaves_when_the_review_is_finished(team):
    assert harbour(team.asha) == {"imports": [], "moves": []}
    job = send(team.asha)
    settle(team)
    ship = harbour(team.asha)["imports"][0]
    assert ship["id"] == job and ship["state"] == "review" and ship["left_at"] is None and ship["parts"] >= 1
    assert sum(ship["groups"].values()) == ship["waiting"] == sum(x["state"] == "waiting" for x in look(team.asha, job)["finds"]) > 0
    team.asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})
    gone = harbour(team.asha)["imports"][0]
    assert gone["left_at"] and not any(gone["groups"].values())  # it is still seen leaving
    team.clock.forward(minutes=2)
    assert harbour(team.asha)["imports"] == []


def test_a_boat_brings_the_new_ai_and_says_whether_it_passed(team):
    cards = [team.asha.card("Database", "Postgres", shared=False), team.asha.card("Refund time", "14 days", shared=False)]
    made, new = make(team.asha, cards), team.asha.agent("New chat")
    boat = harbour(team.asha)["moves"][0]
    assert boat["state"] == "open" and boat["agent_id"] is None and not boat["merge"] and not boat["passed"]
    said = start(new, made["code"])
    boat = harbour(team.asha)["moves"][0]
    assert boat["state"] == "running" and boat["agent_id"] == new.id and boat["done_at"] is None
    for _ in range(3):
        said = answer(new, said, goal="Open the shop")
    boat = harbour(team.asha)["moves"][0]
    assert boat["state"] == "done" and not boat["passed"] and (boat["score"], boat["questions"]) == (1, 4) and boat["done_at"]
    team.asha.ok(f"/api/handoffs/{boat['id']}/end")
    boat = harbour(team.asha)["moves"][0]
    assert boat["left_at"] and boat["goal"] == ""
    team.clock.forward(minutes=2)
    assert harbour(team.asha)["moves"] == []


def test_a_merge_says_that_it_is_one(team):
    a, b = team.asha.card("Database", "Postgres", shared=False), team.asha.card("Refund time", "14 days", shared=False)
    team.asha.ok("/api/handoffs", {"goal": "g", "next_step": "n", "cards": [a["id"], b["id"]], "merged": True})
    assert harbour(team.asha)["moves"][0]["merge"] is True


def differences(a, b, path=""):
    if type(a) is not type(b) or not isinstance(a, (dict, list)) or len(a) != len(b):
        times = ("/at", "/last_at", "/activity_at")  # the test clock moves with every request
        return [] if a == b or path.endswith(times) and a and b else [(path, a, b)]
    keys = a if isinstance(a, dict) else range(len(a))
    return [d for k in keys for d in differences(a[k], b[k] if isinstance(b, list) else b.get(k), f"{path}/{k}")]


def test_nobody_else_sees_a_ship_or_any_sign_of_one(team):
    new, asha = team.asha.agent("New chat"), team.asha.state()["me"]["id"]
    cards = [team.asha.card("Database", "Postgres", shared=False), team.asha.card("Refund time", "14 days", shared=False)]
    ask = lambda: everything(team.ravi, ("agent", new.id), ("person", asha))
    new.ok("get_brief")  # that an AI is active is shown to the team, whatever it does
    before = ask()
    job = send(team.asha)
    settle(team)
    assert differences(before, ask()) == []
    made = team.asha.ok("/api/handoffs", {"goal": "Zanzibar", "next_step": "n", "cards": [c["id"] for c in cards], "merged": True})
    assert differences(before, ask()) == []
    said = start(new, made["code"])
    assert differences(before, ask()) == []
    for _ in range(3):
        said = answer(new, said, goal="Zanzibar")
    team.asha.ok(f"/api/handoffs/{made['id']}/end")
    team.asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})
    assert differences(before, ask()) == []
    assert harbour(team.asha)["moves"] and harbour(team.asha)["imports"]  # and there really was something


def test_the_events_of_a_ship_belong_to_its_owner_alone(team):
    """Replay is built from these events, so nobody else may ever read one, now or later."""
    job = send(team.asha)
    settle(team)
    team.asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})
    made = make(team.asha, [team.asha.card(shared=False)])
    team.asha.ok(f"/api/handoffs/{made['id']}/end")
    team.clock.forward(days=3)
    kinds = lambda p: {e["kind"] for e in p.state()["events"]} & {"import_started", "import_finished", "handoff_made", "handoff_ended"}
    assert len(kinds(team.asha)) == 4 and kinds(team.ravi) == set()
    assert team.asha.get("/api/log/check").json()["intact"]


def test_an_ai_cannot_read_the_harbour(team):
    key = team.asha.agent().key
    assert team.client().get("/api/harbour", headers={"Authorization": f"Bearer {key}"}).status_code == 401
