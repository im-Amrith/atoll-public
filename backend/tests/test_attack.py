"""Attacks by someone who did not write the code. Tests named test_bug_* show a real bug until it is fixed."""

import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as on

from atoll import db, record, views
from atoll.live import Live
from atoll.redact import redact
from conftest import PIN, SITE, Person

FAKE_KEY = "sk-" + "proj-" + "Zq8vN3xLr7TbW2mKd9HsPf4Y"
BASE = {"type": "decision", "subject": "Database", "value": "MySQL", "text": "We use MySQL"}


def seen(person, card):
    reply = person.see(card["id"])
    assert reply.status_code == 200, reply.text
    return reply.json()["card"]


def intact(person):
    return person.get("/api/log/check").json()["intact"]


def rows(world, table):
    with world.engine.connect() as c:
        return c.execute(table.select()).all()


def quiet(person):
    """The same signed-in browser, but a crash is a 500 as in real life and not a Python error in the test."""
    http = TestClient(person.world.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False)
    http.cookies.set("atoll_session", person.http.cookies["atoll_session"])
    return http


def quiet_agent(agent):
    http = TestClient(agent.http.app, base_url=SITE, raise_server_exceptions=False)
    http.headers.update(agent.headers)
    return http


# Random valid and invalid actions against a simple model

@pytest.mark.parametrize("seed", [1, 2])
def test_random_actions_match_a_simple_model(team, seed):
    rng = random.Random(seed)
    people = [team.asha, team.ravi, team.meera]
    ais = {p.name: p.agent(f"AI of {p.name}", may_share=i == 0) for i, p in enumerate(people)}
    for ai in ais.values():
        ai.ok("get_brief")
    model = {}  # id -> owner, shared, status, force, subject
    told = {p.name: 0 for p in people}
    team_id = team.asha.state()["team"]["id"]

    def hear(name):
        def add(_):
            told[name] += 1
        return add
    for p in people:
        team.store.live.listen(team_id, p.id, hear(p.name))

    def look():
        out = {}
        for p in people:
            state = p.state()
            state.pop("now")
            out[p.name] = state
        return out

    views_before = look()
    worked = 0
    for step in range(60):
        told.update(dict.fromkeys(told, 0))
        who = rng.choice(people)
        visible = [i for i, m in model.items() if m["shared"] or m["owner"] == who.name]
        action = rng.choice(["add", "add", "ai", "share", "share", "edit", "agree", "agree", "agree", "object",
                             "keep", "settle_drop", "drop", "delete", "hidden"])
        subject, value = rng.choice(["Database", "Hosting", "Logo"]), rng.choice("ABCD")
        if action in ("add", "ai"):
            link = {"relies_on": rng.sample(visible, min(len(visible), rng.randint(0, 2)))}
            if visible and rng.random() < .3:
                link["replaces"] = rng.choice(visible)
            if action == "add":
                shared = rng.random() < .5
                card = who.card(subject, value, shared=shared, **link)
            else:
                card = ais[who.name].share(subject, value, **link)["card"]
            if card["id"] not in model:
                model[card["id"]] = {"owner": who.name, "shared": card["shared"], "status": "proposed",
                                     "force": False, "subject": subject}
                worked += 1
        elif action == "hidden":
            hidden = [i for i in model if i not in visible]
            if hidden:
                reply = who.post(f"/api/cards/{rng.choice(hidden)}/share", {"version": "x"})
                assert reply.status_code == 404
        elif visible:
            wanted = {"share": lambda m: not m["shared"], "agree": lambda m: m["shared"] and m["status"] == "proposed",
                      "object": lambda m: m["shared"] and m["status"] in ("proposed", "agreed"),
                      "keep": lambda m: m["status"] == "disputed", "settle_drop": lambda m: m["status"] == "disputed",
                      "edit": lambda m: m["status"] == "proposed", "drop": lambda m: m["force"],
                      "delete": lambda m: not m["force"]}[action]
            fitting = [x for x in visible if wanted(model[x])]
            i = rng.choice(fitting if fitting and rng.random() < .8 else visible)
            m, card = model[i], seen(who, {"id": i})
            path = {"keep": "settle", "settle_drop": "settle"}.get(action, action)
            body = {"edit": {"value": value, "text": f"Text {step}"}, "object": {"reason": "No"},
                    "keep": {"keep": True}, "settle_drop": {"keep": False}}.get(action, {})
            reply = who.agree(card) if action == "agree" else who.act(path, card, body)
            mine, status = m["owner"] == who.name, m["status"]
            live = status in ("proposed", "agreed", "disputed")
            old = [x["id"] for x in card["would_replace"]]
            expected = {
                "share": mine and not m["shared"] and status != "deleted",
                "edit": mine and status == "proposed",
                "object": m["shared"] and live,
                "keep": mine and status == "disputed", "settle_drop": mine and status == "disputed",
                "drop": live and (mine or m["force"] and status == "agreed"),
                "delete": mine and not m["force"] and status != "deleted",
                "agree": m["shared"] and status == "proposed" and all(
                    model[x]["status"] != "disputed" or model[x]["owner"] == who.name for x in old),
            }[action]
            assert (reply.status_code == 200) == bool(expected), (step, action, m, reply.text)
            assert reply.status_code in (200, 403, 409)
            if expected:
                worked += 1
                if action == "share":
                    m["shared"] = True
                elif action == "object":
                    m["status"] = "disputed"
                elif action == "keep":
                    m["status"] = "agreed" if m["force"] else "proposed"
                elif action in ("settle_drop", "drop"):
                    m.update(status="dropped", force=False)
                elif action == "delete":
                    m["status"] = "deleted"
                elif action == "agree":
                    same = [x for x, y in model.items() if y["force"] and y["subject"] == m["subject"]]
                    assert set(same) <= set(old)
                    m.update(status="agreed", force=True)
                    for x in old:
                        model[x].update(status="replaced", force=False)
        views_after = look()
        for p in people:
            state = views_after[p.name]
            may = {i for i, m in model.items() if m["shared"] or m["owner"] == p.name}
            assert {c["id"] for c in state["cards"]} == may
            assert state["cards_total"] == len(may)
            for c in state["cards"]:
                assert (c["status"], c["in_force"]) == (model[c["id"]]["status"], model[c["id"]]["force"])
                for name in ("relies_on", "relied_on_by", "would_replace"):
                    assert {x["id"] for x in c[name]} <= may
                assert {x["other"]["id"] for x in c["clashes"]} <= may
            assert {e["card_id"] for e in state["events"] if e["card_id"]} <= may
            # Told once if and only if something this person can see is different.
            assert told[p.name] == (state != views_before[p.name]), (step, action, p.name)
        views_before = views_after
        if step % 10 == 9:
            assert intact(team.asha), step
    assert worked > 20
    assert intact(team.ravi)


# Agreeing

def test_bug_a_decision_without_a_value_stays_in_force_beside_the_next_one(team):
    """An AI may leave the value empty, because share_card and /api/cards both allow it."""
    made = team.ravi.agent(may_share=True).share(value="", text="We use Postgres")
    team.asha.agree(seen(team.asha, made["card"])).raise_for_status()
    new = team.ravi.card(value="MySQL")
    team.meera.agree(new)
    in_force = [c["text"] for c in team.asha.state()["cards"] if c["in_force"]]
    assert len(in_force) == 1, in_force


def test_bug_a_disputed_decision_without_a_value_is_bypassed(team):
    old = team.asha.agree(team.asha.card(value="", text="We use Postgres")).json()["card"]
    team.ravi.act("object", old, {"reason": "No"}).raise_for_status()
    assert team.ravi.agree(team.ravi.card(value="MySQL")).status_code == 403


def test_a_disputed_decision_is_not_replaced_through_another_subject(team):
    old = team.asha.agree(team.asha.card()).json()["card"]
    team.ravi.act("object", old, {"reason": "No"})
    new = team.ravi.card("Something else", "X", replaces=old["id"])
    assert team.ravi.agree(new).status_code == 403
    assert team.asha.agree(seen(team.asha, new)).status_code == 200
    assert seen(team.ravi, old)["status"] == "replaced" and intact(team.asha)


def test_two_people_act_on_the_same_cards_at_once(team):
    for i in range(4):
        a, b = team.asha.card(f"S{i}", "A"), team.ravi.card(f"S{i}", "B")
        a, b = seen(team.asha, a), seen(team.ravi, b)
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(team.asha.agree, a), pool.submit(team.ravi.agree, b),
                    pool.submit(team.meera.agree, a), pool.submit(team.meera.act, "object", b, {"reason": "No"})]
            codes = [j.result().status_code for j in jobs]
        assert set(codes) <= {200, 409}, codes
        force = [c for c in team.asha.state()["cards"] if c["in_force"] and c["subject"] == f"S{i}"]
        assert len(force) <= 1
    assert intact(team.asha)


def test_agreeing_twice_records_one_agreement(team):
    card = team.asha.card()
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda i: team.ravi.agree(card, key="same" if i % 2 else None).status_code, range(6)))
    assert set(codes) <= {200, 409}
    assert [e["kind"] for e in team.asha.state()["events"]].count("card_agreed") == 1


@pytest.mark.parametrize("kind", ["fact", "limit", "decision"])
def test_bug_the_team_owner_cannot_look_after_cards_of_someone_who_left(team, kind):
    """PLAN, Leaving: 'their shared cards stay and the team owner looks after them'."""
    card = team.ravi.card("Users", "1200", type=kind)
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    assert team.asha.act("drop", seen(team.asha, card)).status_code == 200


# Requests that arrive while access is taken away

def test_bug_a_removed_persons_request_on_its_way_still_agrees(team, monkeypatch):
    card, real = team.asha.card(), record.agree

    def slow(*args):
        team.asha.ok(f"/api/people/{team.ravi.id}/remove")
        return real(*args)
    monkeypatch.setattr(record, "agree", slow)
    team.ravi.agree(card)
    assert seen(team.asha, card)["status"] == "proposed"


def test_bug_a_stopped_ais_call_on_its_way_still_writes(team, monkeypatch):
    agent, real = team.ravi.agent(may_share=True), record.add_card

    def slow(*args, **more):
        team.asha.ok(f"/api/agents/{agent.id}/stop")
        return real(*args, **more)
    monkeypatch.setattr(record, "add_card", slow)
    agent.call("share_card", **BASE)
    assert team.asha.state()["cards"] == []


def test_an_invite_for_someone_removed_or_used_up_stays_dead(team):
    first = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    second = team.asha.ok(f"/api/people/{team.ravi.id}/invite")["invite"]
    assert Person(team, "x").post("/api/join", {"invite": first}).status_code == 404
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    assert Person(team, "x").post("/api/join", {"invite": second}).status_code == 404
    assert team.asha.post(f"/api/people/{team.ravi.id}/invite").status_code == 409


def test_a_locked_pin_cannot_be_reset_by_signing_in_again(team):
    for _ in range(5):
        team.ravi.post("/api/pin/check", {"pin": "111222"})
    again = Person(team, "Ravi")
    again.ok("/api/signin", {"key": team.ravi.key})
    assert again.post("/api/pin", {"pin": "864209"}).status_code == 409
    team.clock.forward(minutes=14)
    assert again.post("/api/pin/check", {"pin": PIN}).status_code == 429
    team.clock.forward(minutes=2)
    codes = [again.post("/api/pin/check", {"pin": "111222"}).status_code for _ in range(6)]
    assert codes == [403] * 5 + [429]


# Request keys

def test_the_same_new_card_sent_many_times_at_once_is_one_card(team):
    body = {**BASE, "shared": True}
    with ThreadPoolExecutor(8) as pool:
        ids = set(pool.map(lambda _: team.asha.ok("/api/cards", body, key="k")["card"]["id"], range(8)))
    assert len(ids) == 1 and len(team.asha.state()["cards"]) == 1


def test_bug_one_key_with_a_different_card_silently_loses_the_second(team):
    team.asha.ok("/api/cards", BASE, key="k")
    second = team.asha.post("/api/cards", {**BASE, "subject": "Logo", "value": "Blue", "text": "Blue logo"}, key="k")
    assert second.status_code == 409, second.json()["card"]["subject"]


def test_bug_one_key_with_a_different_edit_silently_loses_the_second(team):
    card = team.asha.card()
    team.asha.act("edit", card, {"text": "First"}, key="k")
    second = team.asha.act("edit", seen(team.asha, card), {"text": "Second"}, key="k")
    assert second.status_code == 409 or second.json()["card"]["text"] == "Second"


def test_bug_long_request_keys_are_cut_so_two_become_one(team):
    agent = team.asha.agent()
    agent.share(request_key="session-" + "x" * 80 + "-1")
    second = agent.share("Logo", "Blue", request_key="session-" + "x" * 80 + "-2")
    assert second["card"]["subject"] == "Logo"


# Secrets and text that stays

def test_bug_a_secret_in_a_request_key_is_stored(team):
    team.asha.agent().share(request_key=FAKE_KEY)
    assert FAKE_KEY not in team.everything()


def test_bug_a_request_key_keeps_card_text_after_the_card_is_deleted(team):
    made = team.asha.agent().share("Zanzibar", "Kumquat", request_key="Zanzibar-Kumquat")
    team.asha.act("delete", seen(team.asha, made["card"])).raise_for_status()
    assert "Zanzibar" not in team.everything()


@pytest.mark.parametrize("subject,value", [("Staging password", "Tr0ub4dor&3x"), ("Database password", "sunshine9"),
                                           ("Door PIN", "483920")])
def test_bug_a_password_split_over_subject_and_value_is_stored(team, subject, value):
    assert value not in redact(f"{subject}: {value}")  # the rules do know this shape
    team.asha.agent().share(subject, value, text="Use this one")
    assert value not in team.everything()


def test_bug_spaces_before_a_key_leave_half_of_it_in_the_task(team):
    agent = team.ravi.agent()
    agent.ok("update_status", task="Fix" + " " * 4985 + FAKE_KEY)
    task = team.asha.state()["agents"][0]["task"]
    assert FAKE_KEY[:12] not in task, task


# The log

@pytest.mark.parametrize("table,change", [
    ("objection", {"reason": "I love it"}), ("objection", {"person_id": "f" * 16}), ("card", {"agreed_at": 5}),
    ("card", {"agent_id": "f" * 16}), ("link", {"kind": "supports"}), ("link", None)])
def test_bug_changes_the_log_check_does_not_notice(team, table, change):
    first = team.asha.agree(team.asha.card()).json()["card"]
    team.asha.card("Hosting", "Render", relies_on=[first["id"]])
    team.ravi.act("object", first, {"reason": "Costs too much"})
    assert intact(team.asha)
    t = db.metadata.tables[table]
    with team.engine.begin() as c:
        c.execute(t.delete() if change is None else t.update().values(**change))
    assert not intact(team.asha)


def test_bug_new_links_on_the_same_task_add_no_event(team):
    agent, card = team.ravi.agent(), team.asha.card()
    agent.ok("update_status", task="Billing")
    before = len(rows(team, db.event))
    agent.ok("update_status", task="Billing", relies_on=[card["id"]])
    assert len(rows(team, db.link)) == 1
    assert len(rows(team, db.event)) == before + 1


def test_bug_links_are_dropped_when_an_ai_repeats_a_card(team):
    agent, base = team.asha.agent(may_share=True), team.asha.card("Hosting", "Render")
    agent.share()
    made = agent.share(relies_on=[base["id"]])
    assert [x["id"] for x in seen(team.asha, made["card"])["relies_on"]] == [base["id"]]


def test_bug_links_after_the_50th_are_dropped_without_a_word(team):
    ids = [team.asha.card(f"S{i}x", str(i))["id"] for i in range(51)]
    worked, said = team.asha.agent(may_share=True).call("share_card", **BASE, relies_on=ids)
    assert not worked or len(rows(team, db.link)) == 51, said


def test_bug_a_card_saved_during_the_log_check_looks_like_damage(team):
    """A write that lands between the check's last count and its reading of the cards."""
    if team.engine.dialect.name == "sqlite":
        pytest.skip("SQLite reads one snapshot, so this cannot happen there")
    card, fired, team_id = team.asha.card(), [], rows(team, db.team)[0].id

    def before(conn, cursor, statement, parameters, context, executemany):
        if not fired and statement.startswith("SELECT card.") and "card.team_id =" in statement:
            fired.append(1)
            with ThreadPoolExecutor(1) as pool:
                pool.submit(team.asha.act, "edit", card, {"text": "New"}).result()
    on.listen(team.engine, "before_cursor_execute", before)
    try:
        result = record.intact(team.store, team_id)
    finally:
        on.remove(team.engine, "before_cursor_execute", before)
    assert fired and intact(team.asha)
    assert result, "an untouched log was reported as damaged"


# Live updates

def test_bug_a_page_that_closes_while_others_are_told_breaks_the_teller():
    live, stops = Live(), []

    class Team(str):
        """Stands in for another thread closing its page in the middle of the loop."""
        __hash__ = str.__hash__

        def __eq__(self, other):
            if stops:
                stops.pop()()
            return str.__eq__(self, other)
    live.listen(Team("t"), "a", lambda _: None)
    stop = live.listen("t", "b", lambda _: None)
    live.listen("t", "c", lambda _: None)
    stops.append(stop)
    live.tell("t", [None])


# Odd input. Nothing may give a 500

@pytest.mark.parametrize("where", ["path", "relies_on", "replaces", "version", "replacing", "agent"])
def test_bug_null_bytes_in_ids(team, where):
    http, card = quiet(team.asha), team.asha.card()
    h = {"Idempotency-Key": "k"}
    reply = {
        "path": lambda: http.get("/api/cards/%00"),
        "relies_on": lambda: http.post("/api/cards", json={**BASE, "relies_on": ["\0"]}, headers=h),
        "replaces": lambda: http.post("/api/cards", json={**BASE, "replaces": "\0"}, headers=h),
        "version": lambda: http.post(f"/api/cards/{card['id']}/share", json={"version": "\0"}, headers=h),
        "replacing": lambda: http.post(f"/api/cards/{card['id']}/agree", headers=h, json={
            "version": card["version"], "replacing": [{"id": "\0", "version": "\0"}]}),
        "agent": lambda: http.post("/api/agents/%00/stop"),
    }[where]()
    assert reply.status_code < 500, reply.text


@pytest.mark.parametrize("arguments", [{"request_key": "a\0b"}, {"relies_on": ["\0"]}, {"replaces": "\0"}])
def test_null_bytes_from_an_ai_show_no_database_text(team, arguments):
    said = team.asha.agent().call("share_card", **{**BASE, **arguments})[1]
    assert "SELECT" not in said and "INSERT" not in said and "psycopg" not in said, said


def test_bug_deeply_nested_json_at_the_hook(team):
    http = quiet_agent(team.asha.agent())
    for body in (b"[" * 200_000, b'{"a":' * 200_000):
        assert http.post("/hook", content=body).status_code < 500


def test_bug_a_broken_origin(team):
    http = quiet(team.asha)
    reply = http.post("/api/signout", headers={"Origin": "http://[::1"})
    assert reply.status_code == 403


ODD = ["\ud800", "a\0b", "👩‍👩‍👧‍👦", "‮evil", "", " ", "\u200b", "x" * 100_000, 5, None, [], {}, True, 1e400]


def test_odd_values_from_a_person(team):
    http, card = quiet(team.asha), team.asha.card()
    paths = {"/api/cards": BASE | {"reason": "", "proof": "", "source": "", "relies_on": [], "replaces": None},
             f"/api/cards/{card['id']}/object": {"version": card["version"], "reason": "x"},
             f"/api/cards/{card['id']}/edit": {"version": card["version"], "text": "x"},
             "/api/invites": {"name": "x"}, "/api/agents": {"name": "x", "tool": "codex"},
             "/api/pin/check": {"pin": "x"}, "/api/pin": {"pin": "x"}, "/api/team/delete": {"name": "x"},
             "/api/signin": {"key": "x"}, "/api/join": {"invite": "x"}, "/api/teams": {"team": "x", "name": "x"}}
    bad = []
    for path, body in paths.items():
        for field in body:
            for value in ODD:
                if where_null_is_known(field, value):
                    continue
                raw = json.dumps({**body, field: value}).encode()
                reply = http.post(path, content=raw, headers={
                    "Idempotency-Key": str(random.random()), "Content-Type": "application/json"})
                if reply.status_code >= 500:
                    bad.append((path, field, repr(value)[:20]))
        for raw in (b"", b"[]", b"null", b"{", b"\xff\xfe", b"[" * 100_000):
            reply = http.post(path, content=raw, headers={"Idempotency-Key": "z", "Content-Type": "application/json"})
            if reply.status_code >= 500:
                bad.append((path, raw[:10]))
    assert not bad
    me = Person(team, "Asha")
    me.ok("/api/signin", {"key": team.asha.key})
    assert me.state() and intact(me)


def where_null_is_known(field, value):
    """test_bug_null_bytes_in_ids covers these."""
    return value == "a\0b" and field in ("replaces", "version")


def test_odd_values_from_an_ai(team):
    agent = team.asha.agent(may_share=True)
    http = quiet_agent(agent)
    tools = {"share_card": {**BASE, "reason": "", "source": "", "relies_on": [], "request_key": "k", "keep_private": False},
             "update_status": {"task": "x", "state": "working", "relies_on": []}, "find_decision": {"question": "x"}}
    bad = []
    for tool, arguments in tools.items():
        for field in arguments:
            for value in ODD:
                if value == "a\0b" and field == "request_key":
                    continue  # test_null_bytes_from_an_ai_show_no_database_text
                team.clock.forward(minutes=2)
                reply = http.post("/mcp", headers={"Content-Type": "application/json"}, content=json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": tool, "arguments": {**arguments, field: value}}}))
                if reply.status_code >= 500 or "Traceback" in reply.text or "SELECT" in reply.text:
                    bad.append((tool, field, repr(value)[:20], reply.status_code, reply.text[:200]))
    assert not bad
    assert agent.rpc("tools/list").status_code == 200 and intact(team.asha)


def test_odd_mcp_requests(team):
    agent = team.asha.agent()
    http = quiet_agent(agent)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_brief", "arguments": {}}}
    bodies = [b"", b"null", b"[]", b"5", b"{", b"\xff", b"[" * 100_000, json.dumps([call, call]).encode(),
              json.dumps({**call, "params": None}).encode(), json.dumps({**call, "params": {"name": "nope"}}).encode(),
              json.dumps({**call, "method": "nope"}).encode(), json.dumps({**call, "id": None}).encode(),
              json.dumps({**call, "id": {"a": 1}}).encode()]
    codes = [http.post("/mcp", content=b, headers={"Content-Type": "application/json"}).status_code for b in bodies]
    assert max(codes) < 500, codes
    assert http.delete("/mcp").status_code < 500
    assert agent.rpc("tools/list").status_code == 200


def test_an_odd_hook_name_is_harmless(team):
    http = quiet_agent(team.asha.agent())
    for name in (None, 5, [], {}, "\ud800", "\0", "x" * 100_000):
        assert http.post("/hook", content=json.dumps({"hook_event_name": name})).status_code == 200


@pytest.mark.alone
def test_removing_secrets_is_never_slow():
    slow = []
    for piece in ("password ", "a", "-", "a-", "mysql ", "://", "token ", "a.b", "pin 1", "key='", "A1-", "Bearer ",
                  "-----BEGIN PRIVATE KEY-----", "eyJ", " -u a", "session", "'", "\n", "password is ", "aA1", "code A1B2-"):
        text = (piece * 5000)[:5000]
        start = time.perf_counter()
        redact(text)
        took = time.perf_counter() - start
        if took > 1:
            slow.append((piece, round(took, 1)))
    assert not slow


# Finding and showing

@pytest.mark.parametrize("subject,question", [("Übersetzung", "Übersetzung"), ("Straße", "Straße"), ("सेवा", "सेवा")])
def test_bug_find_misses_words_outside_english(team, subject, question):
    team.asha.card(subject, "DeepL", text="Chosen")
    found = json.loads(team.ravi.agent().ok("find_decision", question=question))
    assert found["found"], found["message"]


def test_bug_many_open_cards_push_the_decisions_off_the_page(team, monkeypatch):
    monkeypatch.setattr(views, "PAGE_CARDS", 5)  # 300 in real life
    decision = team.asha.agree(team.asha.card()).json()["card"]
    for i in range(5):
        team.ravi.card(f"Fact {i}", str(i), type="fact")
    assert decision["id"] in [c["id"] for c in team.meera.state()["cards"]]


def test_bug_hooks_have_no_limit_and_bury_what_happened(team):
    team.asha.agree(team.asha.card())
    agent = team.ravi.agent()
    for i in range(61):
        agent.hook("PostToolUse" if i % 2 else "Stop")
    assert "card_agreed" in [e["kind"] for e in team.meera.state()["events"]]


def test_state_never_names_a_hidden_link_or_work_link(team):
    private, public = team.asha.card(shared=False), team.asha.card("Hosting", "Render")
    relying = team.asha.card("Plan", "X", relies_on=[private["id"], public["id"]])
    agent = team.asha.agent()
    agent.ok("update_status", task="Billing", relies_on=[private["id"]])
    assert [x["id"] for x in seen(team.ravi, relying)["relies_on"]] == [public["id"]]
    assert private["id"] not in team.ravi.get("/api/state").text


def test_deleting_a_team_leaves_no_row_anywhere(world):
    owner = world.owner()
    agent = owner.agent(may_share=True)
    card = owner.card()
    agent.share("Logo", "Blue", relies_on=[card["id"]], request_key="k")
    agent.ok("update_status", task="Billing", relies_on=[card["id"]])
    owner.act("object", card, {"reason": "No"})
    owner.ok("/api/invites", {"name": "Dev"})
    owner.ok("/api/team/delete", {"name": "Coconut"})
    assert world.everything().strip() == ""
