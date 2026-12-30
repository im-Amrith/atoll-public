"""A fresh tester's attack on step 4: replay, harbour, history. Failing tests here are findings, not style."""

import json
import re

import pytest

from conftest import PIN, Clock
from test_handoff import answer, make, start
from test_imports import send, settle
from test_replay import Camera, at_moment, live, past, pick
from test_ripple import agreed, change, notes, object_, ripples, see, tell
from test_ripple import settle as decide


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr("atoll.keys.PIN_COST", 2)


# ---------------------------------------------------------------- twins: the same team with and without a private thing

HEX = re.compile(r"^([0-9a-f]{16}|[0-9a-f]{32})$")


def plain(x, names):
    """Labels known IDs, blanks the random ones, forgets order. What is left must be equal."""
    if isinstance(x, dict):
        if x and all(HEX.match(k) for k in x):
            return sorted(([names.get(k, "?"), plain(v, names)] for k, v in x.items()), key=json.dumps)
        out = {k: plain(v, names) for k, v in x.items()}
        if {"card_id", "other_id"} <= out.keys() and "kind" not in out:  # a pair has no order of its own
            out["card_id"], out["other_id"] = sorted((out["card_id"], out["other_id"]))
        return out
    if isinstance(x, list):
        out = [plain(v, names) for v in x]
        return out if x and isinstance(x[0], int) else sorted(out, key=lambda v: json.dumps(v, sort_keys=True))
    return names.get(x, "?") if isinstance(x, str) and HEX.match(x) else x


class Frozen(Clock):
    """Stands still between ticks, so that more requests do not move the times."""
    def __call__(self):
        return self.now


class Twin:
    def __init__(self, world, hidden):
        world.clock.__class__ = Frozen
        self.w, self.hidden, self.names = world, hidden, {}
        self.asha = world.owner("Asha")
        self.ravi = world.join(self.asha, "Ravi")
        self.call(asha=self.asha.id, ravi=self.ravi.id)
        self.a = self.asha.agent("Asha’s Claude", may_share=True)
        self.b = self.ravi.agent("Ravi’s Codex", may_share=True)
        self.call(a=self.a.id, b=self.b.id)
        self.k = {}

    def call(self, **ids):
        self.names |= {v: k for k, v in ids.items()}

    def tick(self, s=20):
        self.w.clock.now = (self.w.clock.now // 1000 + s) * 1000

    def at(self, slot):
        self.tick()
        self.hidden(self, slot)
        self.tick()

    def view(self):
        r, out = self.ravi, {}
        for name, path in [("state", "/api/state"), ("ripples", "/api/ripples"), ("harbour", "/api/harbour"), ("day", "/api/replay?hours=24"), ("week", "/api/replay?hours=168"),
                           *((f"history {n}", f"/api/history/{'agent' if n in 'ab' else 'person'}/{i}") for i, n in self.names.items() if n in ("a", "b", "asha", "ravi")),
                           *((f"history {n}", f"/api/history/card/{i}") for i, n in self.names.items() if n.startswith("card"))]:
            got = r.get(path)
            assert got.status_code == 200, (path, got.text)
            out[name] = plain(got.json(), self.names)
        out["state"]["team"] = "?"
        return out


def story(world, hidden, begin):
    """A busy public day. `hidden(t, slot)` may do private things in between."""
    world.clock.now = begin
    t = Twin(world, hidden)
    a, b, asha, ravi = t.a, t.b, t.asha, t.ravi
    t.tick(); a.ok("get_brief"); b.ok("get_brief")
    t.at(0)
    base = agreed(asha); t.call(card1=base["id"]); t.k["base"] = base
    t.at(1)
    a.ok("update_status", task="Build the shop", state="working", relies_on=[base["id"]])
    t.tick()  # made at the same moment, a random ID would decide their order
    b.ok("update_status", task="Write the app", state="working", relies_on=[base["id"]])
    t.at(2)
    logo = agreed(ravi, subject="Logo colour", value="Teal"); t.call(card2=logo["id"]); t.k["logo"] = logo
    t.at(3)
    new = change(asha); t.call(card3=new["id"]); t.k["new"] = new
    t.at(4)
    assert tell(asha).status_code == 200
    t.at(5)
    a.ok("get_brief"); b.ok("get_brief")
    t.at(6)
    object_(ravi, see(asha, new["id"]))
    t.at(7)
    decide(asha, see(asha, new["id"]), keep=True)
    t.tick(); a.ok("get_brief")
    t.at(8)
    a.ok("confirm_change", change=next(i for i, n in notes(a).items() if n["your_part"] == "Build the shop"), result="changed")
    t.at(9)
    t.tick(100)
    return t


def gap(x, y, path=""):
    """The places where two answers differ, short enough to read."""
    if type(x) is type(y) and isinstance(x, dict) and x.keys() == y.keys():
        return [d for k in x for d in gap(x[k], y[k], f"{path}/{k}")]
    if type(x) is type(y) and isinstance(x, list) and len(x) == len(y):
        return [d for i, (a, b) in enumerate(zip(x, y)) for d in gap(a, b, f"{path}/{i}")]
    if type(x) is type(y) and isinstance(x, list):
        a, b = ([json.dumps(v, sort_keys=True, ensure_ascii=False) for v in z] for z in (x, y))
        return [(path, "only without", [v for v in a if v not in b], "only with", [v for v in b if v not in a], len(a), len(b))]
    return [] if x == y else [(path, x, y)]


def compare(world, private, public=lambda t, s: None):
    begin = 1_798_600_000_000
    one = story(world, public, begin).view()
    t = story(world, private, begin)
    two = t.view()
    found = gap(one, two); print("\n".join(str(x)[:900] for x in found)); assert found == []
    assert "Zanzibar" not in json.dumps(two) and "Kumquat" not in json.dumps(two)
    return t


def priv(t, **more):
    return t.asha.card(**({"subject": "Zanzibar", "value": "Kumquat", "text": "Zanzibar is Kumquat", "shared": False} | more))


def test_private_card_made_edited_dropped_deleted(world):
    def hidden(t, s):
        if s == 0: t.c = priv(t)
        if s == 2: t.c = t.asha.act("edit", t.c, {"value": "Kumquat 2"}).json()["card"]
        if s == 5: t.c = t.asha.act("drop", t.c).json()["card"]
        if s == 7: assert t.asha.act("delete", t.c).status_code == 200
    compare(world, hidden)


def test_private_clash_link_join_and_answer(world):
    def hidden(t, s):
        if s == 1:
            t.c = priv(t, subject="Database", value="Zanzibar DB", text="Use Zanzibar DB", relies_on=[t.k["base"]["id"]])
        if s == 2:
            t.d = priv(t, subject="Datastore", value="Kumquat store", text="Kumquat store")
            t.asha.ok("/api/subjects", {"a": t.d["id"], "b": t.k["base"]["id"], "same": True})
        if s == 4: t.asha.ok("/api/disagree", {"a": t.c["id"], "b": t.k["new"]["id"], "disagree": True})
        if s == 4: t.a.ok("share_card", type="fact", subject="Zanzibar tables", value="Three", text="Zanzibar has three", keep_private=True, relies_on=[t.k["base"]["id"], t.c["id"]])
    compare(world, hidden)


def test_task_that_relies_on_a_private_card_that_must_change(world):
    def hidden(t, s):
        if s == 1:
            t.c = priv(t, relies_on=[t.k["base"]["id"]])
        if s == 2:
            t.a.ok("update_status", task="Build the shop", state="working", relies_on=[t.c["id"]])
        if s in (5, 8):  # Asha confirms her own private part
            for r in ripples(t.asha):
                for x in r["items"]:
                    if x["only_you"] and x["can_confirm"]:
                        t.asha.ok(f"/api/changes/{x['part']}/confirm", {"result": "changed"})
    t = compare(world, hidden)
    assert any(x["only_you"] for r in ripples(t.asha) for x in r["items"]), "the private part never existed, so this proved nothing"


def test_imports_moves_and_switches(world):
    def hidden(t, s):
        if s == 1:
            t.job = t.asha.ok("/api/imports/text", {"text": "[2026-12-01 10:00] Asha: Let's go with Zanzibar for hosting\n", "name": "Zanzibar"})["id"]; settle(world)
        if s == 2:
            t.c = priv(t); t.m = make(t.asha, [t.c], goal="Kumquat")
        if s == 5: t.said = start(t.a, t.m["code"])
        if s == 5: answer(t.a, t.said, goal="Kumquat")
        if s == 7: t.asha.ok(f"/api/handoffs/{t.m['id']}/end"); t.asha.ok(f"/api/imports/{t.job}/finish", {"keep_text": False})
        if s == 8: t.asha.ok(f"/api/agents/{t.a.id}/sharing", {"allowed": False}); t.asha.ok("/api/invites", {"name": "Zanzibar"})
    # Starting a moved chat shows as "reading", which is meant to be public. So the twin reads something, too.
    compare(world, hidden, lambda t, s: t.a.ok("find_decision", question="Which logo?") if s == 5 else None)


# ------------------------------------------------------------------ a card shared later, against one made at that moment

def late(world, before, begin=1_798_600_000_000):
    """before(t): what happens while the card is private. None: it is made and shared at once."""
    world.clock.now = begin
    t = Twin(world, None)
    t.a.ok("get_brief"); t.b.ok("get_brief"); t.tick()
    base = agreed(t.asha); t.call(card1=base["id"]); t.k["base"] = base; t.tick()
    t.a.ok("update_status", task="Plan the launch", state="working"); t.tick()
    words = {"subject": "Database", "value": "Firebase", "text": "Use Firebase"}
    card = t.asha.card(**words, shared=False) if before else None
    t.tick()
    if before: card = before(t, card) or card
    world.clock.now = begin + 3_600_000
    if before:
        assert t.asha.act("share", see(t.asha, card["id"])).status_code == 200
    else:
        card = t.asha.card(**words)
    t.call(card2=card["id"]); t.tick()
    return t.view()


def differ(world, before):
    one, two = late(world, None), late(world, before)
    found = gap(one, two); print("\n".join(str(x)[:1500] for x in found)); return found


def test_shared_later_looks_the_same_as_made_then(world):
    assert differ(world, lambda t, c: None) == []


def test_shared_later_after_edits_looks_the_same(world):
    def before(t, c):
        c = t.asha.act("edit", c, {"value": "Kumquat"}).json()["card"]
        t.tick()
        return t.asha.act("edit", c, {"value": "Firebase"}).json()["card"]
    assert differ(world, before) == []


def test_a_link_to_a_card_that_was_private_begins_when_it_is_shared(team):
    """The team can see the link from then on, so it is told then, and nothing says that it is older."""
    ai = team.asha.agent("Claude")
    card = team.asha.card(shared=False)
    ai.ok("update_status", task="Plan the launch", relies_on=[card["id"]])
    team.clock.forward(minutes=9)
    team.asha.act("share", card)
    added, = [e for e in team.ravi.state()["events"] if e["kind"] == "link_added"]
    link, = past(team.ravi)["links"].values()
    assert added["agent"] == "Claude" and link[0][0] == added["at"] == team.ravi.see(card["id"]).json()["card"]["shared_at"]


def test_doubt_an_answer_about_it_shows_that_it_was_there(world):
    def before(t, c):
        t.asha.ok("/api/disagree", {"a": c["id"], "b": t.k["base"]["id"], "disagree": True})
    assert differ(world, before) == []


# ------------------------------------------------------------------ before one came, and while one was away

def test_removed_and_back_replay(team):
    asha = team.asha
    early = asha.card("Early", "One"); team.clock.forward(minutes=30)
    asha.ok("/api/pin/check", {"pin": PIN}); asha.ok(f"/api/people/{team.ravi.id}/remove"); team.clock.forward(minutes=30)
    away = asha.card("Away", "Two"); team.clock.forward(minutes=30)
    asha.act("drop", see(asha, away["id"])); team.clock.forward(minutes=30)
    asha.ok("/api/pin/check", {"pin": PIN})
    # A removed person cannot be invited back as themselves, so "came back" is only possible as a new person.
    assert asha.post(f"/api/people/{team.ravi.id}/invite").status_code == 409
    again = team.join(asha, "Ravi")
    data = past(again)
    assert data["events"][-1]["kind"] == "person_joined" and data["from"] == data["events"][-1]["at"]


def test_a_new_key_does_not_hide_ones_own_day(team):
    """The owner sends a new invite to somebody who lost a key and was never away."""
    team.asha.card("Database", "Postgres")
    team.clock.forward(hours=2)
    before = past(team.ravi)["from"]
    team.asha.ok("/api/pin/check", {"pin": PIN})
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    team.ravi.enter(team.ravi.ok("/api/join", {"invite": invite}))
    assert past(team.ravi)["from"] == before


def test_another_team_sees_nothing(team, world):
    asha = team.asha
    card = asha.card("Zanzibar", "Kumquat"); ai = asha.agent("Kumquat AI"); ai.ok("get_brief")
    zoe = world.owner("Zoe", "Other")
    text = "".join(zoe.get(p).text for p in ("/api/state", "/api/replay?hours=168", "/api/harbour", "/api/ripples"))
    assert "Zanzibar" not in text and "Kumquat" not in text and card["id"] not in text and ai.id not in text
    for kind, i in (("card", card["id"]), ("agent", ai.id), ("person", asha.id)):
        a, b = zoe.get(f"/api/history/{kind}/{i}"), zoe.get(f"/api/history/{kind}/0000000000000000")
        assert (a.status_code, a.text) == (b.status_code, b.text) == (404, a.text)


def test_hidden_card_and_missing_card_answer_alike(team):
    c = team.asha.card(shared=False)
    a, b = team.ravi.get(f"/api/history/card/{c['id']}"), team.ravi.get("/api/history/card/0000000000000000")
    assert (a.status_code, a.text) == (b.status_code, b.text)


# ------------------------------------------------------------------ honesty of clashes over time

def only_clashes(look):
    """The words of an edited card are known to be the newest ones, so compare the disagreements alone."""
    for who, at, was in look.shots:
        assert at_moment(past(who), at)["clashes"] == was["clashes"], (who.name, at)


def pair(team, b="MongoDB", subject="Database"):
    return team.asha.card("Database", "Postgres"), team.ravi.card(subject, b)


def test_clash_edit_that_ends_it_after_a_person_said_they_disagree(team):
    look = Camera(team); a, b = pair(team); look.click()
    team.asha.ok("/api/disagree", {"a": a["id"], "b": b["id"], "disagree": True}); look.click()
    team.ravi.act("edit", see(team.ravi, b["id"]), {"value": "Postgres"}); look.click()
    only_clashes(look)


def test_clash_between_other_names_survives_an_edit_of_the_reason(team):
    look = Camera(team); a, b = pair(team, subject="Storage engine"); look.click()
    team.asha.ok("/api/disagree", {"a": a["id"], "b": b["id"], "disagree": True}); look.click()
    team.ravi.act("edit", see(team.ravi, b["id"]), {"reason": "It is quick"}); look.click()
    look.compare()


def test_clash_is_still_there_between_two_edits(team):
    look = Camera(team); a, b = pair(team); look.click()
    team.ravi.act("edit", see(team.ravi, b["id"]), {"reason": "It is quick"}); look.click()
    data = [s[2]["clashes"] for s in look.shots]
    assert data[-1], "the live page still shows the clash here"
    team.ravi.act("edit", see(team.ravi, b["id"]), {"value": "Postgres"})
    then = [at_moment(past(who), at)["clashes"] for who, at, _ in look.shots]
    assert then == data


def test_clash_that_comes_back_with_a_restored_decision(team):
    look = Camera(team); agreed(team.asha); new = change(team.asha); look.click()
    team.ravi.card("Database", "Firebase"); look.click()
    object_(team.ravi, see(team.asha, new["id"])); look.click()
    decide(team.asha, see(team.asha, new["id"]), keep=False); look.click()
    look.compare()


def test_words_of_the_past_on_two_cards_that_no_longer_disagree(team):
    a, b = pair(team); at = team.ravi.state()["now"]; team.clock.forward(seconds=30)
    team.ravi.act("edit", see(team.ravi, b["id"]), {"value": "Postgres"})
    data = past(team.ravi); cards = pick(data["cards"], at); clash = list(pick(data["clashes"], at).values())
    assert clash and sorted(cards[clash[0][k]]["value"] for k in ("card_id", "other_id")) == ["", "Postgres"]  # not the later words
    assert pick(data["cards"], data["to"])[b["id"]]["value"] == "Postgres"


# ------------------------------------------------------------------ honesty of changes

def test_who_was_told_stays_in_the_past_after_the_ai_was_stopped(team):
    a = team.asha.agent("Asha’s Claude"); base = agreed(team.asha); a.ok("get_brief")
    a.ok("update_status", task="Build the shop", state="working", relies_on=[base["id"]])
    change(team.asha); tell(team.asha)
    was = next(i["agent_id"] for i in ripples(team.asha)[0]["items"] if i["group"] == "must"); at = team.asha.state()["now"]
    assert was == a.id
    team.clock.forward(minutes=5); team.asha.ok(f"/api/agents/{a.id}/stop")
    parts = pick(past(team.asha)["parts"], at)
    assert [p["agent_id"] for p in parts.values()] == [a.id]


def test_a_plan_that_opened_waited_was_taken_and_opened_again(team):
    look = Camera(team); base = agreed(team.asha); a = team.asha.agent("Claude")
    a.ok("update_status", task="Build the shop", state="working", relies_on=[base["id"]]); look.click(); change(team.asha, "MongoDB"); look.click()
    c = change(team.asha, "Firebase"); look.click()
    object_(team.ravi, see(team.asha, c["id"])); look.click()
    decide(team.asha, see(team.asha, c["id"]), keep=False); look.click()
    look.compare()


def test_an_import_of_somebody_who_was_removed_and_came_back(team):
    job = team.ravi.ok("/api/imports/text", {"text": "[2026-12-01 10:00] Ravi: Let's go with Postgres\n", "name": "Chat"})["id"]; settle(team)
    first = past(team.ravi)["imports"][job]
    assert first
    invite = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    team.ravi.enter(team.ravi.ok("/api/join", {"invite": invite}))
    assert bool(pick(past(team.ravi)["imports"], team.ravi.state()["now"])) == bool(team.ravi.get("/api/harbour").json()["imports"])


def test_two_changes_at_once_and_an_ai_in_both(team):
    look = Camera(team); a, b = team.asha.agent("A"), team.ravi.agent("B")
    x, y = agreed(team.asha), agreed(team.asha, subject="Hosting", value="Render")
    for ai in (a, b):
        ai.ok("get_brief"); ai.ok("update_status", task=f"T{ai.id}", state="working", relies_on=[x["id"], y["id"]])
    look.click(); change(team.asha); change(team.asha, "Fly", "Hosting"); look.click()
    tell(team.asha, 0); look.click(); tell(team.asha, 0); look.click(); look.click(a.ok("get_brief"))
    for i in list(notes(a)): look.click(a.ok("confirm_change", change=i))
    look.compare()


# ------------------------------------------------------------------ the history that the panel shows in a replay

def test_the_panel_of_a_busy_ai_in_the_past_is_not_empty(team):
    """Panel.tsx asks /api/history and keeps what is not after the slider. The history has 60 events."""
    a = team.asha.agent("Claude"); a.ok("get_brief"); a.ok("update_status", task="Build the shop", state="working")
    at = team.asha.state()["now"]
    for _ in range(70):
        team.clock.forward(minutes=2); a.hook("PostToolUse")
    data = past(team.asha)
    assert pick(data["agents"], at)[a.id]["task"] == "Build the shop"
    got = team.asha.get(f"/api/history/agent/{a.id}?until={at}").json()["events"]
    assert [e for e in got if e["at"] <= at], "the page says “Nothing today.” about an AI that connected and began a task"


# ------------------------------------------------------------------ bad input

@pytest.mark.parametrize("q", ["hours=0", "hours=-1", "hours=24.0", "hours=abc", "hours=", "hours=24&hours=9", "hours=%00", "hours=1e9"])
def test_bad_hours(team, q):
    assert team.asha.get("/api/replay?" + q).status_code == 422


@pytest.mark.parametrize("path", ["/api/history/event/x", "/api/history/card/" + "a" * 5000, "/api/history/card/%00", "/api/history/agent/' or 1=1", "/api/history/person/😀"])
def test_bad_history(team, path):
    assert team.asha.get(path).status_code in (404, 422)


@pytest.mark.parametrize("path", ["/api/replay", "/api/harbour", "/api/ripples", "/api/state", "/api/history/agent/x"])
def test_ai_key_and_nobody(team, path):
    a = team.asha.agent()
    assert team.client().get(path, headers={"Authorization": f"Bearer {a.key}"}).status_code == 401
    assert team.client().get(path).status_code == 401


def test_look_twice_and_from_another_site(team):
    a = team.asha.agent()
    for _ in range(2): team.asha.ok(f"/api/agents/{a.id}/look", {"look": "fox"}, key="same")
    assert sum(e["kind"] == "look_changed" for e in team.asha.state()["events"]) == 1
    r = team.asha.http.post("/api/me/look", json={"look": "male-a"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    for bad in ([], {}, {"look": ["fox"]}, "x"):
        assert team.asha.post(f"/api/agents/{a.id}/look", bad).status_code == 422 or bad in ([], {})


def test_empty_team(world):
    p = world.owner("Solo")
    d = past(p, 168)
    assert d["from"] <= d["to"] and d["cards"] == {} and p.get("/api/harbour").json() == {"imports": [], "moves": []}
