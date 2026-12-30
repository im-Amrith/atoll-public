"""The slider shows each moment as this viewer saw it then: no more, no less, and no sign of anything else."""

import json

from test_handoff import answer, make, start
from test_imports import send, settle
from test_ripple import agreed, change, notes, object_, tell
from test_ripple import settle as decide

ASLEEP = 15 * 60_000


def past(person, hours=24):
    reply = person.get(f"/api/replay?hours={hours}")
    assert reply.status_code == 200, reply.text
    return reply.json()


def pick(tracks, at):
    out = {}
    for key, steps in tracks.items():
        now = {}
        for when, what in steps:
            if when <= at:
                now |= what
        if now and not now.get("gone"):
            out[key] = now
    return out


def at_moment(data, at):
    """The same few lines as in the page (replay.ts)."""
    r = {k: pick(data[k], at) for k in ("cards", "agents", "people", "links", "clashes", "ripples", "parts", "imports", "moves")}
    relies = {}
    for x in r["links"].values():
        relies.setdefault(x["from"], set()).add(x["to"])
    cards = {i: [c["status"], c["in_force"], c["shared"], c["shared_at"], c["created_at"], c["agreed_by"], c["agreed_at"], [o["by"] for o in c["objections"]], c["value"],
                 sorted(relies.get(i, ()))] for i, c in r["cards"].items()}
    agents = {}
    for i, a in r["agents"].items():
        state = "stopped" if a["stopped"] else "never" if a["last_at"] is None else "asleep" if at - a["last_at"] > ASLEEP else "ended" if a["activity"] == "ended" else "active"
        agents[i] = [state, a["last_at"], a["activity"], a["activity_at"], a["connected_at"], a["task"], a["task_state"], a["task_at"], a["look"], sorted(relies.get(a["work"], ()))]
    clashes = sorted(sorted((x["card_id"], x["other_id"])) for x in r["clashes"].values() if all(r["cards"].get(x[k], {}).get("status") in ("proposed", "agreed", "disputed") for k in ("card_id", "other_id")))
    ripples = {i: [x["state"], x["paused"], x["opened_at"], x["done_at"], sorted([p["id"], p["status"], p["told_at"], p["place"] if p["status"] != "gone" else 0] for p in r["parts"].values() if p["ripple"] == i and x["state"] != "planned")]
               for i, x in r["ripples"].items()}
    return {"cards": cards, "agents": agents, "people": {i: [p["name"], p["left"], p["look"]] for i, p in r["people"].items()}, "clashes": clashes, "ripples": ripples,
            "imports": {i: [x["left_at"]] for i, x in r["imports"].items() if x["left_at"] is None},
            "moves": {i: [x["state"], x["agent_id"], x["passed"], x["done_at"]] for i, x in r["moves"].items() if x["left_at"] is None}}


def live(person):
    s, ripples, port = person.state(), person.get("/api/ripples").json()["ripples"], person.get("/api/harbour").json()
    # A pair where one takes the place of the other is no clash, and replaced ones are over.
    return s["now"], {
        "cards": {c["id"]: [c["status"], c["in_force"], c["shared"], c["shared_at"], c["created_at"], c["agreed_by"], c["agreed_at"], [o["by"] for o in c["objections"]], c["value"],
                            sorted(x["id"] for x in c["relies_on"])] for c in s["cards"] if c["status"] != "deleted"},
        "agents": {a["id"]: [a["state"], a["last_at"], a["activity"], a["activity_at"], a["connected_at"], a["task"], a["task_state"], a["task_at"], a["look"], sorted(x["id"] for x in a["relies_on"])] for a in s["agents"]},
        "people": {p["id"]: [p["name"], p["left"], p["look"]] for p in s["people"]}, "clashes": sorted(sorted((x["card_id"], x["other_id"])) for x in s["clashes"]),
        "ripples": {r["id"]: [r["state"], r["paused"], r["opened_at"], r["done_at"], sorted([i["id"], i["status"], i["told_at"], i["place"] if i["status"] != "gone" else 0] for i in r["items"] if i.get("part") and i["group"] == "must" and r["state"] != "planned")] for r in ripples},
        "imports": {i["id"]: [i["left_at"]] for i in port["imports"] if i["left_at"] is None},
        "moves": {m["id"]: [m["state"], m["agent_id"], m["passed"], m["done_at"]] for m in port["moves"] if m["left_at"] is None}}


class Camera:
    """Keeps what each person's page showed, moment by moment."""

    def __init__(self, team):
        self.team, self.shots = team, []

    def click(self, *_):
        for who in (self.team.asha, self.team.ravi):
            self.shots.append((who, *live(who)))
        self.team.clock.forward(seconds=20)

    def compare(self):
        now = {who.name: past(who) for who in (self.team.asha, self.team.ravi)}
        for n, (who, at, was) in enumerate(self.shots):
            then = at_moment(now[who.name], at)
            for part in was:
                assert then[part] == was[part], (n, who.name, part)
        return now


def test_the_replay_shows_each_moment_as_the_page_showed_it_then(team):
    look, asha, ravi = Camera(team), team.asha, team.ravi
    a, b = asha.agent("Asha’s Claude", may_share=True), ravi.agent("Ravi’s Codex", may_share=True)
    look.click(a.ok("get_brief"), b.ok("get_brief"))
    base = agreed(asha)
    look.click(a.ok("update_status", task="Build the shop", state="working", relies_on=[base["id"]]))
    look.click(b.ok("update_status", task="Write the app", state="working", relies_on=[base["id"]]))
    other = b.share("Database", "Firebase")["card"]
    look.click()
    look.click(asha.ok(f"/api/agents/{a.id}/look", {"look": "panda"}))
    secret = asha.card("Launch day", "Friday", shared=False)
    look.click()
    look.click(asha.act("share", secret))
    look.click(object_(ravi, asha.see(secret["id"]).json()["card"]))
    look.click(decide(asha, asha.see(secret["id"]).json()["card"], keep=True))
    look.click(ravi.act("drop", ravi.see(other["id"]).json()["card"]))
    change(asha)
    look.click()
    tell(asha)
    look.click()
    look.click(a.ok("get_brief"))
    look.click(a.ok("confirm_change", change=next(iter(notes(a))), result="changed"))
    look.click(b.ok("update_status", task="Write the app", state="blocked"))
    team.clock.forward(minutes=20)
    look.click()
    look.click(ravi.ok(f"/api/agents/{b.id}/stop"))
    job = send(asha)
    settle(team)
    look.click()
    look.click(asha.ok(f"/api/imports/{job}/finish", {"keep_text": False}))
    look.compare()


def test_an_objection_on_the_way_and_the_old_decision_that_comes_back(team):
    look, asha, ravi = Camera(team), team.asha, team.ravi
    a, b = asha.agent("Asha’s Claude", may_share=True), ravi.agent("Ravi’s Codex", may_share=True)
    base = agreed(asha)
    for ai, task in ((a, "Build the shop"), (b, "Write the app")):
        ai.ok("get_brief")
        ai.ok("update_status", task=task, state="working", relies_on=[base["id"]])
    new = change(asha)
    assert tell(asha).status_code == 200
    look.click()
    look.click(a.ok("get_brief"))
    look.click(object_(ravi, asha.see(new["id"]).json()["card"]))
    look.click(decide(asha, asha.see(new["id"]).json()["card"], keep=True))
    a.ok("confirm_change", change=next(iter(notes(a))), result="changed")
    look.click()
    look.click(object_(ravi, asha.see(new["id"]).json()["card"]))
    look.click(decide(asha, asha.see(new["id"]).json()["card"], keep=False))
    look.compare()


def test_nothing_says_that_a_card_was_there_before_it_was_shared(team):
    asha, ravi = team.asha, team.ravi
    a = asha.agent("Asha’s Claude", may_share=True)
    a.ok("get_brief")
    secret = asha.card("Launch day", "Friday", shared=False)
    a.ok("update_status", task="Plan the launch", state="working", relies_on=[secret["id"]])
    team.clock.forward(hours=1)
    before = ravi.state()["now"]
    assert secret["id"] not in json.dumps(past(ravi)) and "Friday" not in json.dumps(past(ravi))
    asha.act("share", secret)
    data = past(ravi)
    for kind in ("cards", "links", "clashes", "ripples", "parts"):  # nothing about it before that moment
        for key, steps in data[kind].items():
            assert steps[0][0] > before, (kind, key)
    assert data["cards"][secret["id"]][0][1]["created_at"] is None
    assert not [e for e in data["events"] if e["at"] <= before and (e["card_id"] == secret["id"] or e["subject"])]
    own = past(asha)["cards"][secret["id"]]  # its owner still sees the true time
    assert own[0][0] < before and own[0][1]["created_at"] == own[0][0]


def test_ships_are_in_the_replay_of_their_owner_only(team):
    asha, ravi, new = team.asha, team.ravi, team.asha.agent("New chat")
    new.ok("get_brief")
    asha_id = asha.state()["me"]["id"]
    quiet = lambda: {k: v for k, v in past(ravi).items() if k not in ("to", "agents")}
    before = quiet()
    job = send(asha)
    settle(team)
    asha.ok(f"/api/imports/{job}/finish", {"keep_text": False})
    made = make(asha, [asha.card("Database", "Postgres", shared=False), asha.card("Refund time", "14 days", shared=False)])
    said = start(new, made["code"])
    for _ in range(3):
        said = answer(new, said, goal="Open the shop")
    mine = past(asha)
    ship, boat = mine["imports"][job], next(iter(mine["moves"].values()))
    assert [s[1].get("state") for s in ship if "state" in s[1]] == ["reading", "review", "done"] and ship[-1][1]["left_at"]
    assert [s[1]["state"] for s in boat if "state" in s[1]][:3] == ["open", "running", "done"] and boat[1][1]["agent_id"] == new.id
    asha.ok(f"/api/handoffs/{next(iter(mine['moves']))}/end")
    assert quiet() == before and past(ravi)["imports"] == past(ravi)["moves"] == {}
    assert next(iter(past(asha)["moves"].values()))[-1][1]["state"] == "ended"
    text = json.dumps(past(ravi))
    assert job not in text and "import" not in text.replace('"imports": {}', "") and "handoff" not in text and asha_id in text


def test_nobody_sees_the_time_before_they_came(team):
    team.asha.card("Database", "Postgres")
    team.clock.forward(hours=2)
    came = team.asha.state()["now"]
    late = team.join(team.asha, "Late")
    data = past(late, 168)
    assert data["from"] > came and all(e["at"] >= data["from"] for e in data["events"])
    assert all(step[0] >= data["from"] for kind in ("cards", "agents", "people") for steps in data[kind].values() for step in steps)


def test_only_people_have_a_replay(team):
    a = team.asha.agent("Claude")
    assert a.http.get("/api/replay", headers=a.headers).status_code in (401, 403)
    assert team.asha.get("/api/replay?hours=9999").status_code == 422
    assert "seq" not in json.dumps(past(team.asha))


def test_a_deleted_card_is_not_in_the_past_either(team):
    card = team.asha.card("Launch day", "Friday")
    team.asha.act("delete", card)
    assert past(team.asha)["cards"] == {} and "Friday" not in json.dumps(past(team.ravi))


def test_words_that_changed_later_are_marked(team):
    card = team.asha.card("Launch day", "Friday")
    team.asha.act("edit", card, {"value": "Monday"})
    steps = past(team.ravi)["cards"][card["id"]]
    assert team.ravi.see(card["id"]).json()["card"]["value"] == "Monday"
    assert steps[0][1]["reworded"] is True and any(what.get("reworded") is False and what["value"] == "Monday" for _, what in steps[1:]) and "Monday" not in str(steps[0])
