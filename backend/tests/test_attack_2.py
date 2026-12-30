"""Attacks on step 2: asking, joined subjects and imports. Written by a tester who did not write the code."""

import io
import json
import random
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as on
from sqlalchemy import insert, text

from atoll import clerk, db, imports, when
from atoll.api import create_app
from conftest import PIN, SITE, serving
from test_imports import CHAT, body, every_table, long_chat, look, send, settle, slack, upload

BACKEND = Path(__file__).resolve().parents[1]
INDIA = when.zone("Asia/Kolkata")


@pytest.fixture(autouse=True)
def quick_pin(monkeypatch):
    monkeypatch.setattr("atoll.keys.PIN_COST", 2)


def join(person, a, b, same=True, **more):
    return person.post("/api/subjects", {"a": a["id"], "b": b["id"], "same": same}, **more)


def fresh(person, item):
    return person.see(item["id"]).json()["card"]


def made(person):
    return person.get("/api/subjects").json()["made"]


def again(*people):
    for p in people:
        p.http.cookies.clear()
        p.ok("/api/signin", {"key": p.key})
        p.ok("/api/pin/check", {"pin": PIN})


def restart(world):
    """The same database with a new server, as after a crash. Returns when it has nothing left to do."""
    app = create_app(engine=world.engine, secret="test-only-server-secret", clock=world.clock)
    with TestClient(app):
        reader = getattr(app.state.store, "reader", None)
        assert reader is None or reader.idle.wait(60)


def limited(code, seconds):
    """Runs code in another process, because a slow regular expression cannot be stopped from inside."""
    began = time.perf_counter()
    try:
        done = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(BACKEND)!r})\n{code}"],
                              timeout=seconds + 5, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        pytest.fail(f"still running after {seconds + 5} s")
    assert done.returncode == 0, done.stderr[-800:]
    return float(done.stdout.split()[-1]) if done.stdout.split() else time.perf_counter() - began


# Privacy of joins

def test_a_join_does_not_show_when_a_private_card_already_existed(team):
    shared, private = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "Quokka", shared=False)
    join(team.ravi, shared, private)
    team.clock.forward(hours=5)
    team.ravi.act("share", fresh(team.ravi, private))
    at = made(team.asha)[0]["at"]
    assert at >= fresh(team.asha, private)["shared_at"], "others learn that the card existed hours before it was shared"


def seen_by(person, ai, cards):
    """Everything that this person and their AI can read, without the clock."""
    state = person.state()
    state.pop("now")
    state["agents"] = [{k: v for k, v in a.items() if k != "last_at"} for a in state["agents"]]
    return json.dumps([state, person.get("/api/subjects").json(), person.get("/api/week?back=0").json(),
                       [person.get(f"/api/people/{p['id']}/leaving").json() for p in state["people"]],
                       [person.ok("/api/ask", {"question": q}) for q in ("data store", "database", "quokka", "what changed?", "what is still open?", "what did Ravi decide?")],
                       [person.see(c["id"]).json() for c in cards],
                       ai.ok("find_decision", question="data store"), ai.ok("find_decision", question="quokka"), ai.ok("get_brief")])


def test_nobody_learns_of_private_cards_joins_or_imports(team):
    a, b = team.asha.card("Database", "Postgres"), team.meera.card("Hosting", "Render")
    team.asha.agree(a)
    ai = team.asha.agent()
    ai.ok("get_brief")
    before, heard = seen_by(team.asha, ai, (a, b)), []
    stop = team.store.live.listen(team.asha.state()["team"]["id"], team.asha.id, heard.append)
    p1, p2 = team.ravi.card("Data store", "Quokka", shared=False), team.ravi.card("Cloud", "Fly", shared=False)
    for x, y in ((a, p1), (b, p2), (p1, p2)):
        assert join(team.ravi, x, y).status_code == 200
    match = made(team.ravi)[0]
    assert team.asha.post(f"/api/subjects/{match['id']}/undo").text == team.asha.post("/api/subjects/0000/undo").text
    team.ravi.ok(f"/api/subjects/{match['id']}/undo")
    p1 = team.ravi.act("edit", fresh(team.ravi, p1), {"value": "Numbat"}).json()["card"]
    job = send(team.ravi, CHAT)
    team.ravi.ok(f"/api/imports/{job}/finds/{look(team.ravi, job)['finds'][0]['id']}/keep", body(look(team.ravi, job)["finds"][0]))
    team.ravi.ok(f"/api/imports/{job}/finish")
    settle(team)
    team.ravi.act("delete", fresh(team.ravi, p2))
    assert heard == []
    assert seen_by(team.asha, ai, (a, b)) == before
    # Acting on the shared card works as if nothing were there, for its owner and for the joined one.
    newer = team.asha.card("Database", "MySQL")
    assert [x["id"] for x in newer["would_replace"]] == [a["id"]]
    assert team.asha.agree(newer).status_code == 200
    mine = fresh(team.ravi, newer)
    assert [x["id"] for x in mine["would_replace"]] == []
    stop()
    assert "Numbat" not in seen_by(team.asha, ai, (a, b)) and team.asha.get("/api/log/check").json()["intact"]


def test_another_team_reaches_nothing(team):
    a, b = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "MySQL")
    join(team.asha, a, b)
    job = send(team.asha)
    find = look(team.asha, job)["finds"][0]["id"]
    zoya = team.owner("Zoya", team="Other")
    own = zoya.card("Database", "Oracle")
    missing = zoya.post("/api/subjects", {"a": own["id"], "b": "0" * 16, "same": True}).text
    for reply in (join(zoya, own, a), join(zoya, a, b), zoya.post(f"/api/subjects/{made(team.asha)[0]['id']}/undo"),
                  zoya.get(f"/api/people/{team.asha.id}/leaving"), zoya.get(f"/api/imports/{job}"), zoya.get(f"/api/imports/{job}/text/0"),
                  zoya.post(f"/api/imports/{job}/finish"), zoya.post(f"/api/imports/{job}/finds/{find}/keep", {"subject": "a", "text": "b"}),
                  zoya.post(f"/api/imports/{job}/finds/{find}/skip")):
        assert (reply.status_code, reply.text) == (404, missing)
    assert zoya.ok("/api/ask", {"question": "data store"})["cards"][0]["id"] == own["id"]
    assert made(zoya) == [] and fresh(zoya, own)["clashes"] == [] and fresh(zoya, own)["also"] == []


# Joins

def test_renaming_a_joined_card_announces_no_false_clash(team):
    a, b = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "MySQL")
    join(team.asha, a, b)
    clashes = lambda: sum(e["kind"] == "clash" for e in team.meera.state()["events"])
    before = clashes()
    team.ravi.act("edit", fresh(team.ravi, b), {"subject": "Coffee brand", "value": "Blue Tokai", "text": "We buy Blue Tokai"})
    assert fresh(team.meera, a)["clashes"] == []
    assert clashes() == before, "the log says that Postgres and Blue Tokai disagree"


def test_a_chain_does_not_silently_overrule_different(team):
    a, b, c = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "MySQL"), team.meera.card("Records", "Mongo")
    assert join(team.asha, a, c, same=False).status_code == 200
    assert join(team.asha, a, b).status_code == 200
    reply = join(team.ravi, b, c)
    both = [x["other"]["id"] for x in fresh(team.asha, a)["clashes"]]
    assert reply.status_code == 409 or c["id"] not in both, "Asha said that a and c are different, and still they count as one"


def test_joining_while_someone_agrees_never_replaces_unseen(team):
    a, b = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "MySQL")
    team.asha.agree(a)
    old = fresh(team.meera, b)
    assert old["would_replace"] == []
    join(team.ravi, a, b)
    reply = team.meera.agree(old)
    assert reply.status_code == 409 and [x["id"] for x in reply.json()["card"]["would_replace"]] == [a["id"]]
    assert team.meera.agree(reply.json()["card"]).status_code == 200
    assert fresh(team.asha, a)["status"] == "replaced" and team.asha.get("/api/log/check").json()["intact"]


def test_the_same_join_many_times_at_once_counts_once(team):
    a, b = team.asha.card("Database", "Postgres"), team.ravi.card("Data store", "MySQL")
    with ThreadPoolExecutor(6) as pool:
        replies = list(pool.map(lambda n: join((team.asha, team.ravi, team.meera)[n % 3], a, b, key=f"k{n % 2}"), range(6)))
    assert {r.status_code for r in replies} == {200} and len(made(team.meera)) == 1
    assert sum(e["kind"] == "subjects_joined" for e in team.meera.state()["events"]) == 1
    match = made(team.meera)[0]["id"]
    with ThreadPoolExecutor(3) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda p: p.post(f"/api/subjects/{match}/undo"), (team.asha, team.ravi, team.meera)))
    assert codes == [200, 404, 404]
    join(team.asha, a, b, key="again")
    team.ravi.ok(f"/api/subjects/{made(team.ravi)[0]['id']}/undo")
    assert join(team.asha, a, b, key="again").status_code == 200 and made(team.asha) == []  # an old request does not join again
    assert team.asha.get("/api/log/check").json()["intact"]


def test_a_removed_persons_decisions_can_still_be_found(team):
    card = team.ravi.agree(team.ravi.card("Database", "Postgres")).json()["card"]
    hidden = team.ravi.card("Zanzibar", "Kumquat", shared=False)
    team.asha.ok(f"/api/people/{team.ravi.id}/remove")
    for question in ("which database do we use?", "what did Ravi decide?", "what did Ravi agree?"):
        assert [c["id"] for c in team.asha.ok("/api/ask", {"question": question})["cards"]] == [card["id"]], question
    leaving = team.asha.get(f"/api/people/{team.ravi.id}/leaving").json()
    assert [c["card"]["id"] for c in leaving["cards"]] == [card["id"]] and hidden["id"] not in json.dumps(leaving)


# Raw text and secrets

def raced(monkeypatch, name, real, act):
    """Lets act() run in another thread right after `real` answered, as a second request could on a busy server."""
    todo = [act]

    def slow(*args, **more):
        out = real(*args, **more)
        if threading.current_thread().name == "imports" and todo:
            other = threading.Thread(target=todo.pop())
            other.start()
            other.join(3)  # on SQLite it must wait for us, so do not wait for it for ever
        return out
    monkeypatch.setattr(imports, name, slow)


@pytest.mark.parametrize("how", ["stop", "remove"])
def test_text_does_not_stay_when_an_import_is_stopped_while_a_part_is_saved(team, monkeypatch, how):
    def act():
        if how == "remove":
            return team.asha.ok(f"/api/people/{team.ravi.id}/remove")
        job = team.ravi.get("/api/imports").json()["imports"][0]["id"]
        team.ravi.ok(f"/api/imports/{job}/finish")
    raced(monkeypatch, "_state", imports._state, act)
    send(team.ravi, CHAT)
    for _ in range(100):
        time.sleep(0.02)
        if not every_table(team)["import_part"]:
            break
    imports.sweep(team.store)
    assert "zanzibarmarker" not in "\n".join(every_table(team).values())


def test_a_stopped_import_stays_stopped(team, monkeypatch):
    todo = []

    def before(conn, cursor, statement, *_):
        if statement.startswith("UPDATE import_job SET state") and threading.current_thread().name == "imports" and todo:
            other = threading.Thread(target=todo.pop())
            other.start()
            other.join(3)

    def act():
        job = team.ravi.get("/api/imports").json()["imports"][0]["id"]
        team.ravi.ok(f"/api/imports/{job}/finish")
    real = imports._end
    monkeypatch.setattr(imports, "_end", lambda *a: (todo.append(act), real(*a), todo.clear()))
    on.listen(team.engine, "before_cursor_execute", before)
    job = send(team.ravi, CHAT)
    time.sleep(0.5)
    on.remove(team.engine, "before_cursor_execute", before)
    assert look(team.ravi, job)["import"]["state"] in ("stopped", "done")


def test_nothing_stays_in_the_sqlite_files_after_finishing(team):
    if team.engine.dialect.name != "sqlite":
        pytest.skip("only for SQLite files")
    secret = "ghp_" + "aB3dE6gH9k" * 4
    job = send(team.asha, CHAT + f"[2026-12-01 10:09] Ravi: the token is {secret}\n")
    files = lambda: b"".join(Path(team.engine.url.database + end).read_bytes() for end in ("", "-wal") if Path(team.engine.url.database + end).exists())
    assert secret.encode() not in files()
    team.asha.ok(f"/api/imports/{job}/finish")
    settle(team)
    assert b"zanzibarmarker" not in files(), "the raw text is still in the database files"


def test_a_failure_leaves_no_text_in_the_checkpoints(team, caplog):
    """The database refuses one insert. SQLAlchemy puts the values into its error, and LangGraph saves errors."""
    with team.engine.begin() as c:
        c.execute(text("alter table import_find rename column said_by to other_name"))
    try:
        job = send(team.asha, CHAT.replace("two of us know it", "quokkamarker"))
    finally:
        with team.engine.begin() as c:
            c.execute(text("alter table import_find rename column other_name to said_by"))
    assert look(team.asha, job)["import"]["state"] == "failed"
    assert "marker" not in caplog.text
    assert [name for name, rows in every_table(team).items() if "marker" in rows] == []


def test_a_failed_import_leaves_no_checkpoints(team, monkeypatch):
    monkeypatch.setattr(clerk, "read", lambda *_: 1 / 0)
    job = send(team.asha)
    assert look(team.asha, job)["import"]["state"] == "failed"
    assert [name for name, rows in every_table(team).items() if name.startswith(("checkpoint", "writes")) and job in rows] == []


def test_an_error_with_text_in_it_is_not_saved_by_langgraph(team, monkeypatch, caplog):
    def broken(*_):
        raise ValueError("could not parse zanzibarmarker")
    monkeypatch.setattr(clerk, "read", broken)
    send(team.asha)
    assert [name for name, rows in every_table(team).items() if "zanzibarmarker" in rows] == []
    assert "zanzibarmarker" not in caplog.text


@pytest.mark.parametrize("layout", ["one long line", "every line mentions a key"])
def test_a_secret_is_not_missed_because_the_text_was_cut_there(team, layout):
    """Read whole, the password is found. The part ends between "wifi password:" and the password, and then it is not."""
    secret, middle = "wR7tY2pL9q", {"one long line": "wifi password: ", "every line mentions a key": "wifi password:\n"}[layout]
    word, count = ("word ", 1190) if layout == "one long line" else ("my key point is this\n", 283)
    make = lambda shift, n, m: "x" * shift + word[-1] + word * n + middle + secret + word[-1] + "thanks" + word[-1] + word * m
    assert secret not in imports.hide(make(0, 5, 5))[0]
    found = []
    for shift in range(0, 60, 3):
        parts = imports.cut(make(shift, count, count))
        if any(secret in imports.hide(p)[0] for p in parts):
            found.append(shift)
    if found:  # show it in the real database, too
        send(team.asha, make(found[0], count, count))
        assert secret not in "\n".join(every_table(team).values()), f"the password is saved as plain text, for {len(found)} of 20 places"


def test_old_text_is_not_shown_before_it_is_swept(team):
    job = send(team.asha)
    team.clock.forward(days=8)
    again(team.asha)
    reply = team.asha.get(f"/api/imports/{job}/text/0")
    assert reply.status_code == 404, "text that is 8 days old is still shown"


def test_checkpoints_go_when_the_server_stopped_right_after_finishing(team):
    job = send(team.asha)
    imports._reader(team.store).stopping = True  # the server goes away between finishing and tidying up
    team.asha.ok(f"/api/imports/{job}/finish")
    restart(team)
    tables = every_table(team)
    assert "zanzibarmarker" not in "\n".join(tables.values())
    assert all(job not in rows for name, rows in tables.items() if name.startswith(("checkpoint", "writes")))


# Crashes and doubles

def test_a_kept_proposal_is_not_offered_again_after_a_crash(team, monkeypatch):
    """The person keeps a card from a part that was just read. The server stops before that step is saved."""
    first, there, go = [True], threading.Event(), threading.Event()
    real = imports.Reader.rest

    def rest(self, worked):
        with team.engine.connect() as c:
            read = c.execute(db.import_find.select()).first()
        if read and first:
            first.clear()
            there.set()
            go.wait(20)
            self.stopping = True
            raise SystemExit
        real(self, 0)
    monkeypatch.setattr(imports.Reader, "rest", rest)
    monkeypatch.setattr(threading, "excepthook", lambda _: None)
    job = team.asha.ok("/api/imports/text", {"text": long_chat(3)})["id"]
    assert there.wait(20)
    find = look(team.asha, job)["finds"][0]
    team.asha.ok(f"/api/imports/{job}/finds/{find['id']}/keep", body(find))
    go.set()
    imports._reader(team.store).thread and imports._reader(team.store).thread.join(20)
    restart(team)
    same = [f["state"] for f in look(team.asha, job)["finds"] if f["proof"] == find["proof"]]
    assert same == ["kept"], "the kept proposal came back, so keeping it again makes a second card"


@pytest.mark.parametrize("at", ["cleaning", "review"])
def test_nothing_is_lost_or_doubled_when_the_server_stops(team, monkeypatch, at):
    if at == "cleaning":
        real, count = imports.hide, []

        def dies(text):
            count.append(1)
            if len(count) == 2:
                imports._reader(team.store).stopping = True
                raise SystemExit
            return real(text)
        monkeypatch.setattr(imports, "hide", dies)
        monkeypatch.setattr(threading, "excepthook", lambda _: None)
        job = team.asha.ok("/api/imports/text", {"text": long_chat(3)})["id"]
        imports._reader(team.store).thread and imports._reader(team.store).thread.join(20)
        restart(team)
        assert look(team.asha, job)["import"]["state"] == "failed" and not every_table(team)["import_part"]
        return
    job = send(team.asha, long_chat(3))
    before = look(team.asha, job)["finds"]
    team.asha.ok(f"/api/imports/{job}/finds/{before[0]['id']}/keep", body(before[0]))
    restart(team)
    after = look(team.asha, job)
    assert [f["id"] for f in after["finds"]] == [f["id"] for f in before] and after["import"]["kept"] == 1


def test_keep_pressed_many_times_at_once_makes_one_card(team):
    job = send(team.asha)
    find = look(team.asha, job)["finds"][0]
    with ThreadPoolExecutor(5) as pool:
        codes = {r.status_code for r in pool.map(lambda _: team.asha.post(f"/api/imports/{job}/finds/{find['id']}/keep", body(find)), range(5))}
    assert codes <= {200, 409} and 200 in codes
    assert team.asha.state()["cards_total"] == 1 and look(team.asha, job)["import"]["kept"] == 1


def test_keep_while_finishing_is_whole_or_nothing(team):
    job = send(team.asha)
    find = look(team.asha, job)["finds"][0]
    with ThreadPoolExecutor(2) as pool:
        kept = pool.submit(team.asha.post, f"/api/imports/{job}/finds/{find['id']}/keep", body(find))
        team.asha.ok(f"/api/imports/{job}/finish")
    settle(team)
    assert team.asha.state()["cards_total"] == (kept.result().status_code == 200)
    assert not every_table(team)["import_part"] and not every_table(team)["import_find"]


def test_every_proposal_can_be_reached(team):
    words = "".join(f"[2026-12-01 10:00] Asha: Let's go with option{n} for area{n}\n" for n in range(620))
    job = send(team.asha, words)
    with db.writing(team.engine) as c:  # the person went through the first 500
        for f in look(team.asha, job)["finds"]:
            c.execute(db.import_find.update().where(db.import_find.c.id == f["id"]).values(state="skipped"))
    seen = look(team.asha, job)
    assert seen["import"]["waiting"] == 0 or any(f["state"] == "waiting" for f in seen["finds"]), \
        f"{seen['import']['waiting']} proposals wait, and none of them is ever shown"


def test_ten_may_wait_and_two_people_import_at_once(team):
    with ThreadPoolExecutor(2) as pool:
        jobs = [f.result().json() for f in [pool.submit(p.post, "/api/imports/text", {"text": CHAT}) for p in (team.asha, team.ravi)]]
    settle(team)
    assert [look(p, j["id"])["import"]["state"] for p, j in zip((team.asha, team.ravi), jobs)] == ["review"] * 2
    codes = [team.asha.post("/api/imports/text", {"text": f"{CHAT}{n}"}).status_code for n in range(10)]
    assert codes == [200] * 9 + [409]
    settle(team)
    assert team.ravi.post("/api/imports/text", {"text": "Ravi: other"}).status_code == 200


# Quotes

def test_the_person_cannot_put_words_into_a_quote(team, monkeypatch):
    monkeypatch.setattr(imports, "hide", lambda t: (t.replace("Falcon-77", "[hidden 1]"), {"[hidden 1]": "Falcon-77"}))
    job = send(team.asha, "[2026-12-01 10:00] Ravi: Let's go with Falcon-77\n[2026-12-01 10:01] Asha: ok\n")
    find = look(team.asha, job)["finds"][0]
    forged = find["proof"].replace("[hidden 1]", "whatever Asha wants, and I resign today")
    card = team.asha.ok(f"/api/imports/{job}/finds/{find['id']}/keep", body(find, proof=forged))["card"]
    assert "resign" not in card["proof"], f"a made-up quote is saved, with the source {card['source']!r}"


def test_a_hidden_word_can_be_put_back_into_a_long_quote(team, monkeypatch):
    word = "Falcon-77-and-a-long-tail"
    monkeypatch.setattr(imports, "hide", lambda t: (t.replace(word, "[hidden 1]"), {"[hidden 1]": word}))
    job = send(team.asha, f"[2026-12-01 10:00] Ravi: Let's go with {word} " + "because it is good " * 20 + "\n[2026-12-01 10:01] Asha: ok\n")
    find = look(team.asha, job)["finds"][0]
    reply = team.asha.post(f"/api/imports/{job}/finds/{find['id']}/keep", body(find, text="x", reason="", proof=find["proof"].replace("[hidden 1]", word)))
    assert reply.status_code == 200, reply.text


SAY = ["Which database should we use?", "Let's go with Postgres, two of us know it", "ok", "👍", "maybe later", "we have decided to use Render",
       "final hai, Razorpay hi lenge", "डेटाबेस Postgres फाइनल", "ഡാറ്റാബേസ് തീരുമാനിച്ചു Postgres", "\u200fLet's use \u202bעברית\u202c now", "a.b.c. Let's keep v1.5.",
       "We will use [hidden 1] for it.", "🙂" * 30 + " let's go with green", "Let's go with " + "very " * 90 + "long", "x\u2028Let's use line separators\x0bdaily", "- [ ] task", "", "> quoted"]
LAYOUTS = {
    "android": lambda w, t, n: f"24/12/26, 9:{n % 60:02}\u202fpm - {w}: {t}", "ios": lambda w, t, n: f"\u200e[24/12/2026, 9:{n % 60:02}:33 AM] {w}: {t}",
    "slack": lambda w, t, n: f"{w}\n  9:{n % 60:02} AM\n{t}", "teams": lambda w, t, n: f"{w}  9:{n % 60:02} AM\n{t}", "ours": lambda w, t, n: f"[2026-12-24 09:{n % 60:02}] {w}: {t}",
    "gpt": lambda w, t, n: f"{'You' if n % 2 else 'ChatGPT'} said:\n{t}", "names": lambda w, t, n: f"{w}: {t}", "notes": lambda w, t, n: f"## {w}\n- {t}\n\n1. {t}"}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_every_quote_is_in_the_text_word_for_word(layout):
    dice, total = random.Random(layout), 0
    for round_ in range(120):
        end = dice.choice(["\n", "\r\n", "\n\n"])
        words = end.join(LAYOUTS[layout](dice.choice(["Asha", "Ravi K", "अमित", "അനു"]), dice.choice(SAY), n) for n in range(dice.randint(1, 60)))
        words = imports.as_text(words.encode())
        parts = imports.cut(words)
        assert "".join(parts) == words
        for i, part in enumerate(parts):
            before = parts[i - 1] if i else ""
            for f in clerk.read(before + part, len(before))[0]:
                place = f.start - len(before)
                assert f.quote and len(f.quote) <= 300 and part[place:place + len(f.quote)] == f.quote
                total += 1
    assert total > 100


# Odd files

def zipped(files, how=zipfile.ZIP_DEFLATED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", how) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def test_a_damaged_zip_is_refused_and_not_a_server_error(team):
    good = zipped({"general/2026-12-01.json": json.dumps([{"type": "message", "ts": "1", "text": f"word {n}"} for n in range(99)])})
    broken, future = bytearray(good), bytearray(good)
    at = 30 + len("general/2026-12-01.json")
    broken[at:at + 40] = b"\xff" * 40  # inside the squeezed data
    future[good.rindex(b"PK\x01\x02") + 6] = 99  # says it needs a newer program
    team.asha.http = TestClient(team.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False, cookies=team.asha.http.cookies)
    assert {n: upload(team.asha, bytes(d)).status_code for n, d in (("broken", broken), ("future", future))} == {"broken": 422, "future": 422}


GOOD = {"type": "message", "user": "U1", "ts": "1796119200.1", "text": "Let's go with Render"}


@pytest.mark.parametrize("what", ["number", "true", "user is a list", "users is a number", "half an emoji", "a null character", "odd times"])
def test_one_strange_thing_in_a_slack_export_does_not_lose_the_rest(team, what):
    more = {"number": ("5", []), "true": ("true", []), "user is a list": (json.dumps([GOOD | {"user": ["U1"]}]), []), "users is a number": ("[]", 5),
            "half an emoji": (json.dumps([GOOD | {"text": "so \ud83d"}]), []), "a null character": (json.dumps([GOOD | {"text": "a\0b\0c\0"}]), []),
            "odd times": (json.dumps([GOOD | {"ts": x, "thread_ts": y} for x in ("nan", "inf", "-1e18", "", None, {}, []) for y in ("nan", None)]), [])}[what]
    data = zipped({"users.json": json.dumps(more[1]), "general/2026-12-01.json": json.dumps([GOOD]), "random/2026-12-02.json": more[0]})
    team.asha.http = TestClient(team.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False, cookies=team.asha.http.cookies)
    reply = upload(team.asha, data)
    assert reply.status_code == 200, reply.text
    settle(team)
    seen = look(team.asha, reply.json()["id"])
    assert seen["import"]["state"] == "review" and "Let's go with Render" in [f["proof"] for f in seen["finds"]]


def test_zip_names_and_layers_do_no_harm(team, tmp_path):
    data = zipped({"../../evil.txt": CHAT, "C:/evil.txt": "Asha: x", "/etc/passwd.txt": "Asha: y", "inner.zip": zipped({"a.txt": "z"})})
    reply = upload(team.asha, data, name="..%2F..%2Fevil%0d%0aSet-Cookie: a=b.zip")
    assert reply.status_code == 200 and "set-cookie" not in {k.lower() for k in reply.headers}
    settle(team)
    assert look(team.asha, reply.json()["id"])["import"]["state"] == "review"
    assert not [p for p in tmp_path.parent.rglob("*evil*")]


def test_a_tiny_zip_cannot_fill_the_memory(team):
    """The free server has 512 MB in all."""
    import tracemalloc
    data = zipped({"general/2026-12-01.json": "[" + "[]," * 6_600_000 + "[]]"})
    assert len(data) < 100_000
    tracemalloc.start()
    try:
        upload(team.asha, data)
        most = tracemalloc.get_traced_memory()[1] / 1e6
    finally:
        tracemalloc.stop()
    assert most < 200, f"a zip of {len(data):,} bytes took {most:.0f} MB"


def test_github_answers_that_are_not_as_expected(team, monkeypatch):
    real, now = httpx.Client, []
    monkeypatch.setattr(httpx, "Client", lambda **k: real(transport=httpx.MockTransport(lambda r: now[0]), **k))
    team.asha.http = TestClient(team.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False, cookies=team.asha.http.cookies)
    codes = []
    for reply in (httpx.Response(200, text="<html>sorry</html>"), httpx.Response(200, json=[{"number": 1, "body": "x"}]), httpx.Response(500), httpx.Response(200, json={"a": 1})):
        now[:] = [reply]
        codes.append(team.asha.post("/api/imports/github", {"repository": "a/b"}).status_code)
    assert all(c in (200, 422, 424) for c in codes), codes


def test_odd_requests_get_plain_refusals(team):
    team.asha.http = TestClient(team.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False, cookies=team.asha.http.cookies)
    a, http = team.asha, team.asha.http
    replies = [a.get("/api/imports/%00"), a.get("/api/imports/%00/text/0"), a.post("/api/imports/%00/finds/%00/keep", {"subject": "a", "text": "b"}),
               a.post("/api/subjects/%00/undo"), a.post("/api/subjects", {"a": "\0", "b": "\0", "same": True}), a.get("/api/people/%00/leaving"),
               a.post("/api/ask", {"question": "\0\0", "zone": "\0"}), a.get("/api/week?zone=%00"), a.get("/api/week?zone=../../x&back=520"), a.get("/api/week?back=-1"),
               a.post("/api/imports/text", {"text": "\0"}), a.post("/api/imports/text", {"text": "a", "name": "\0\0"}), upload(a, b"abc", name="%00%ff%F0%9F" * 9),
               http.post("/api/ask", content=b'{"question": "\\ud83d"}', headers={"Content-Type": "application/json"}),
               http.post("/api/imports/text", content=b'{"text": "so \\ud83d", "name": "\\ud83d"}', headers={"Content-Type": "application/json"}),
               http.post("/api/imports/file", content=b"x", headers={"X-File-Name": "a" * 2000})]
    assert [r.status_code for r in replies if r.status_code >= 500] == []
    settle(team)


# Time

def at(*parts, zone=INDIA):
    return int(datetime(*parts, tzinfo=zone).timestamp() * 1000)


def days(question, now, zone=INDIA):
    span = when.read(question, now, zone)
    show = lambda x: x and datetime.fromtimestamp(x / 1000, zone).strftime("%Y-%m-%d %H:%M")
    return show(span.start), show(span.end)


@pytest.mark.parametrize("question,now,start,end", [
    ("yesterday", (2028, 3, 1, 0, 0), "2028-02-29", "2028-03-01"), ("last month", (2027, 1, 1, 0, 0), "2026-12-01", "2027-01-01"),
    ("this week", (2027, 1, 3, 23, 59), "2026-12-28", "2027-01-04"), ("last week", (2027, 1, 4, 0, 0), "2026-12-28", "2027-01-04"),
    ("last quarter", (2027, 1, 1, 0, 0), "2026-10-01", "2027-01-01"), ("last 1 month", (2027, 3, 31, 9, 0), "2027-03-01", "2027-04-01"),
    ("in december", (2027, 1, 2, 9, 0), "2026-12-01", "2027-01-01"),
    # These are about spans that cross the end of a week or year.
    ("from november to january", (2027, 1, 20, 9, 0), "2026-11-01", "2027-02-01"), ("from november to january", (2026, 12, 30, 9, 0), "2025-11-01", "2026-02-01"),
    ("between monday and friday", (2026, 12, 30, 9, 0), "2026-12-21", "2026-12-26"),
    ("last weekend", (2026, 12, 27, 9, 0), "2026-12-19", "2026-12-21"),
    ("on 29 feb", (2029, 1, 10, 9, 0), "2028-02-29", "2028-03-01")])
def test_time_words_at_the_edges(question, now, start, end):
    assert days(question, at(*now)) == (f"{start} 00:00", f"{end} 00:00")


def test_weeks_with_a_clock_change_and_three_time_zones():
    for name, hours in (("America/New_York", 167), ("Asia/Kolkata", 168), ("Europe/London", 168)):
        zone = when.zone(name)
        span = when.read("last week", at(2026, 3, 9, 0, 1, zone=zone), zone)  # New York changed on Sunday 8 March
        assert (span.end - span.start) / 3_600_000 == hours
    moment = at(2027, 1, 3, 20, 0, zone=when.UTC)
    assert days("this week", moment, when.UTC)[0] == "2026-12-28 00:00" and days("this week", moment)[0] == "2027-01-04 00:00"


def test_the_last_day_there_is(team):
    team.asha.http = TestClient(team.app, base_url=SITE, headers={"Origin": SITE}, raise_server_exceptions=False, cookies=team.asha.http.cookies)
    assert team.asha.post("/api/ask", {"question": "what is valid until 31/12/9999?"}).status_code == 200


# Speed

@pytest.mark.alone
@pytest.mark.parametrize("name,words", [("a heading with spaces", "'# a' + ' ' * 400 + 'x'"), ("commas", "',' * 6000"), ("dots", "'.' * 6000 + 'x'"), ("ok", "'ok ' * 2000")])
def test_the_clerk_is_not_slow_on_hostile_text(name, words):
    """One part of 6,000 characters. 1 MB is 167 of them, and 2 s for 1 MB is the most, so 0.1 s here is already kind."""
    took = limited(f"import atoll.api; from atoll import clerk; import time; t = {words}; clerk.read('warm up'); b = time.perf_counter(); clerk.read(t); print(time.perf_counter() - b)", 5)
    assert took < 0.1, f"{took:.2f} s for one part, {took * 167:.0f} s for 1 MB"


@pytest.mark.alone
def test_checking_a_quote_with_many_marks_is_not_slow():
    """Anyone can write [hidden 1] into a chat many times, then send another quote. Nothing else runs meanwhile."""
    took = limited("import atoll.api; from atoll import imports; import time; b = time.perf_counter(); imports._same_but_marks('a ' * 400 + 'b', '[hidden 1] ' * 8); print(time.perf_counter() - b)", 5)
    assert took < 1


@pytest.mark.alone
def test_waiting_imports_do_not_stop_the_server(team):
    """One slow repository holds the only place. More requests must not take every thread the server has."""
    imports._preparing.acquire()
    try:
        with serving(team.app) as url, ThreadPoolExecutor(45) as pool:
            cookies = dict(team.ravi.http.cookies)
            ask = lambda n: httpx.post(url + "/api/imports/text", json={"text": f"x{n}"}, headers={"Origin": url}, cookies=cookies, timeout=40).status_code
            waiting = [pool.submit(ask, n) for n in range(45)]
            time.sleep(1.5)
            began = time.perf_counter()
            assert httpx.get(url + "/api/state", cookies=dict(team.asha.http.cookies), timeout=40).status_code == 200
            took = time.perf_counter() - began
            imports._preparing.release()
            [w.result() for w in waiting]
            imports._preparing.acquire()
    finally:
        imports._preparing.release()
    assert took < 3, f"everyone waited {took:.0f} s"


def many_cards(world, count):
    who, team_id, now = world.asha.id, world.asha.state()["team"]["id"], world.clock()
    from atoll.record import search_words
    from atoll.subjects import subject_key
    dice, words = random.Random(1), "kitchen payment menu rider invoice logo server price supplier team office travel sms refund stock kochi delhi launch app survey".split()
    rows = []
    for n in range(count):
        subject, value = f"{dice.choice(words)} {dice.choice(words)} {n}", f"option {n} {dice.choice(words)}"
        fields = {"subject": subject, "value": value, "text": f"We take {value} for {subject}", "reason": f"It is cheap and {dice.choice(words)} likes it", "proof": f"Asha: let us take {value}"}
        rows.append({"team_id": team_id, "id": f"c{n:015}", "owner_id": who, "type": "decision", "salt": "s", "version": "v", "status": "agreed" if n % 3 else "replaced",
                     "in_force": bool(n % 3), "agreed_by": who, "agreed_at": now - n * 60_000, "created_at": now, "shared_at": now - n * 60_000, "changed_at": now - n * 60_000,
                     "source": "", "subject_key": subject_key(subject), "value_key": value, "search": search_words(" ".join(fields.values())), **fields})
    with world.engine.begin() as c:
        c.execute(insert(db.card), rows)


def quickest(act, times=3):
    took = []
    for _ in range(times):
        began = time.perf_counter()
        act()
        took.append(time.perf_counter() - began)
    return round(min(took), 2)


@pytest.mark.alone
def test_speed_with_ten_thousand_cards(team):
    many_cards(team, 10_000)
    took = {"ask": quickest(lambda: team.asha.ok("/api/ask", {"question": "which payment supplier did we pick for kochi?"})),
            "subjects": quickest(lambda: team.asha.get("/api/subjects")), "state": quickest(team.asha.state),
            "week": quickest(lambda: team.asha.get("/api/week?back=1"))}
    print(took)
    assert max(took.values()) < 3, took


@pytest.mark.alone
@pytest.mark.parametrize("words", [" ".join(f"pr{n}ce" for n in range(100)), " ".join(f"{chr(97 + n % 26)}{chr(97 + n // 26)}x" for n in range(125))])
def test_a_question_of_many_odd_words_is_not_slow(team, words):
    many_cards(team, 1_000)
    took = quickest(lambda: team.asha.ok("/api/ask", {"question": words[:500]}))
    assert took < 0.3, f"{took} s with 1,000 cards"


@pytest.mark.parametrize("count", [100, 10_000])
def test_an_old_decision_in_force_is_found_among_many(team, count):
    many_cards(team, count)
    old = count - 2  # agreed first, and in force
    assert fresh(team.asha, {"id": f"c{old:015}"})["in_force"]
    found = team.asha.ok("/api/ask", {"question": f"option {old}"})
    assert f"c{old:015}" in [c["id"] for c in found["cards"]], found["say"]


@pytest.mark.alone
def test_several_megabytes_with_three_languages(team, monkeypatch):
    monkeypatch.setattr(imports.Reader, "rest", lambda *_: None)
    lines = ["[2026-12-01 10:00] Asha: Let's go with Render", "[2026-12-01 10:01] Ravi: डेटाबेस Postgres फाइनल", "[2026-12-01 10:02] Anu: ഡാറ്റാബേസ് തീരുമാനിച്ചു"]
    talk = [f"[2026-12-01 11:{n % 60:02}] Ravi: nothing much, only talk {n} about the weather and the rain in town" for n in range(24_000)]
    talk[5:5], talk[-5:-5] = lines, [x.replace("Render", "Fly") for x in lines]
    job = team.asha.ok("/api/imports/text", {"text": "\n".join(talk)})["id"]
    began = time.perf_counter()
    assert imports._reader(team.store).idle.wait(90)
    print("seconds", round(time.perf_counter() - began, 1))
    seen = look(team.asha, job)
    assert seen["import"]["state"] == "review" and [any(w in f["proof"] for f in seen["finds"]) for w in ("Render", "Fly", "फाइनल", "തീരുമാനിച്ചു")] == [True] * 4
