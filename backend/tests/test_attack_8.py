"""A fresh tester against the crew and a visitor's own AI. It found 15 bugs on 31 December 2026, and each has its test here."""

import secrets
import threading
import time

import pytest
from sqlalchemy import inspect, select, text
from test_crew import FILES, OK, Worker, change, crew_of, flows, object_to, ready, rest, ripple_of, run_of  # noqa: F401
from test_crew_work import read, swap
from test_demo import find, stage, visitor  # noqa: F401
from test_demo_own import own

from atoll import crew, crew_work as w, db, demo, keys
from atoll.access import Refused

PY, GUIDE, HELP = "booking_api.py", "backup_guide.md", "desk_help.md"


def edit(lines, *before):
    return {"out_of_date": [], "plan": ["Do it"], "new_file": lines, "calls": [*before, {"tool": "edit_file", "why": "x", "to": "", "text": ""}, {"tool": "confirm_change", "why": "x", "to": "", "text": ""}]}


def settle(world, seconds=40):
    end = time.monotonic() + seconds
    while world.store.crew.busy:
        assert time.monotonic() < end, "an agent never comes to rest"
        time.sleep(.01)


def tell(person):
    plan = next(r for r in person.get("/api/ripples").json()["ripples"] if r["state"] == "planned")
    person.ok(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    return plan["id"]


def refund(person, value="30 days"):
    assert person.agree(person.card("Refund time", value, replaces=find(person, "14 days")["id"])).status_code == 200
    return tell(person)


def passes(name, new, now):
    return not w.check_with_code(name, read(name), new, "MongoDB", now) and not w.cannot_check(name, read(name), new, "MongoDB", now)


MYSQL = '''"""The booking API of Tideline. One record for each booking: guest, room and night."""

import pymysql
import stripe

# The table needs UNIQUE (room, night).
db = pymysql.connect(host="bookings-db", database="tideline", cursorclass=pymysql.cursors.DictCursor)
REFUND_DAYS = 14


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
    with db.cursor() as cur:
        cur.execute("INSERT IGNORE INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
        return cur.rowcount == 1


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
    with db.cursor() as cur:
        cur.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,))
        return cur.fetchall()


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
    with db.cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
'''
LOAD = "pg_restore --clean --if-exists -h bookings-db -d tideline /backups/DATE"
WRONG = {
    "nothing is ever saved: no commit (Postgres)": (PY, swap(PY, ("autocommit=True, ", ""), after=True), "Postgres"),
    "nothing is ever saved: no commit (MySQL)": (PY, MYSQL, "MySQL"),
    "nothing is ever saved: no commit (MariaDB)": (PY, MYSQL, "MariaDB"),
    "says booked although the room was taken": (PY, swap(PY, ("    made = db", "    db"), ("return made.rowcount == 1", "return True"), after=True), "Postgres"),
    "the refund is gone": (PY, swap(PY, ("    stripe.Refund.create(payment_intent=payment)\n", ""), after=True), "Postgres"),
    "not the earliest night first": (PY, swap(PY, (" ORDER BY night", ""), after=True), "Postgres"),
    "rows instead of dicts": (PY, swap(PY, (", row_factory=dict_row", ""), ("from psycopg.rows import dict_row\n", ""), after=True), "Postgres"),
    "a guest's name becomes SQL": (PY, swap(PY, ('"SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)', 'f"SELECT * FROM bookings WHERE guest = \'{guest}\' ORDER BY night"'), after=True), "Postgres"),
    "a connection without execute": (PY, swap(PY, ("import psycopg\n", "import psycopg2\n"), ("from psycopg.rows import dict_row\n", ""), ("psycopg.connect(\"host=bookings-db dbname=tideline\", autocommit=True, row_factory=dict_row)", "psycopg2.connect(\"host=bookings-db dbname=tideline\")"), after=True), "Postgres"),
    "loads the copy on top of what is there": (GUIDE, swap(GUIDE, (LOAD, LOAD.replace("--clean --if-exists ", "")), after=True), "Postgres"),
    "pg_dump cannot write a folder to >": (GUIDE, swap(GUIDE, ("-Fd -f /backups/today", "-Fd > /backups/today"), after=True), "Postgres"),
    "only the name was swapped": (HELP, read(HELP).replace("MongoDB", "Postgres"), "Postgres"),
}


@pytest.mark.parametrize("what", WRONG)
def test_wrong_files_that_both_code_checks_let_through(what):
    name, new, now = WRONG[what]
    assert not passes(name, new, now)


def test_two_changes_of_the_same_file_do_not_undo_each_other(ready):
    """Both agents do their own part right. The one that finishes last writes over the other one's confirmed work."""
    both = threading.Barrier(2)

    def work(words, n):
        name, refunds = Worker.file(words), '"30 days"' in words.split("<file>")[0].split('"decision_before"')[0]
        shown = "\n".join(x[4:] for x in words.split("<file>\n")[1].split("\n</file>")[0].replace("<\\/", "</").split("\n"))
        if name == HELP:
            try:
                both.wait(4)  # at the same moment, if Atoll lets them
            except threading.BrokenBarrierError:
                pass
        if refunds:
            return edit(shown.replace("14", "30").split("\n"))
        return edit((read(name, True).replace("14", "30") if "30 days after" in shown or "REFUND_DAYS = 30" in shown else read(name, True)).split("\n"))
    ready.use(Worker(work=work))
    ready.store.helper.crew_calls = 500
    asha = visitor(ready)
    assert asha.agree(find(asha, "Postgres")).status_code == 200
    tell(asha)
    refund(asha)
    rest(ready, asha)
    runs = [r["state"] for r in crew_of(asha)["runs"] if r["file"] == HELP]
    file = next(f["text"] for f in crew_of(asha)["files"] if f["name"] == HELP)
    assert runs == ["done", "done"]
    assert "Within 30 days" in file and "MongoDB" not in file, file


def test_a_wrong_program_is_not_confirmed_when_the_critics_model_misses_it(ready):
    """The code never commits, so every booking is lost. The Critic's model says "pass", as it did in the first drill."""
    ready.use(Worker(work=lambda words, n: edit(WRONG["nothing is ever saved: no commit (Postgres)"][1].split("\n")) if Worker.file(words) == PY else Worker().work(words, n)))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    assert run_of(asha, PY)["state"] == "person"


def test_an_agent_that_ran_out_of_turns_can_really_try_again(ready):
    ready.use(Worker(work={"out_of_date": [], "plan": [], "new_file": [], "calls": [{"tool": "find_decision", "why": "x", "to": "", "text": "Which database?"}]}))
    ready.store.helper.crew_calls = 500
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    run = next(r for r in crew_of(asha)["runs"] if r["file"] == HELP)
    assert run["state"] == "person"
    model = ready.use(Worker())
    ready.store.helper.crew_calls = 500
    asha.ok(f"/api/crew/{run['id']}/again")
    rest(ready, asha)
    assert model.asked and run_of(asha, HELP)["state"] == "done"


def test_the_label_follows_who_did_the_work(ready):
    ready.use(Worker(work="{", holds="{"))
    asha = visitor(ready)
    i = refund(asha)
    rest(ready, asha)
    run = next(r for r in crew_of(asha)["runs"] if r["file"] == PY)
    assert (run["state"], run["by"]) == ("person", "script")
    ready.use(Worker(work=lambda words, n: edit(read(PY).replace("= 14", "= 30").split("\n"))))
    asha.ok(f"/api/crew/{run['id']}/again")
    rest(ready, asha)
    run = next(r for r in crew_of(asha)["runs"] if r["id"] == run["id"])
    assert i and run["state"] == "done" and run["by"] == "agents"


@pytest.mark.parametrize("model", [False, True])
def test_a_script_does_not_confirm_a_card_that_still_names_the_old_choice(ready, model):
    from atoll import access, record
    ready.use(Worker(holds="{") if model else Worker())
    if not model:
        ready.store.helper.crew_calls = 0
    asha = visitor(ready)
    s = asha.state()
    who = next(a for a in s["agents"] if a["name"] == "Asha’s Claude")
    fact, _ = record.add_card(ready.store, access.Viewer(s["team"]["id"], asha.id, who["id"]), {
        "type": "fact", "subject": "Reading speed", "value": "2 ms", "text": "MongoDB reads one booking in 2 ms.", "reason": "", "proof": "", "relies_on": [find(asha, "MongoDB")["id"]], "replaces": None}, True, "k" * 20)
    i = change(asha)
    rest(ready, asha)
    part = next(x for x in ripple_of(asha, i)["items"] if x["id"] == fact["id"])
    assert part["status"] != "confirmed"


def test_nobody_answers_the_quiz_for_a_visitors_own_ai(ready):
    import re
    ready.use(Worker())
    asha = visitor(ready)
    claude = own(ready, asha)
    cards = [c["id"] for c in asha.state()["cards"] if c["in_force"]][:5]
    made = asha.ok("/api/handoffs", {"goal": "g", "next_step": "n", "cards": cards})
    code = made.get("code") or re.search(r'"code": ?"([^"]+)"', str(made).replace("'", '"'))[1]
    claude.ok("start_handoff", code=code)
    team = asha.state()["team"]["id"]
    for _ in range(4):
        demo.tick(ready.store, team)
    row = asha.get("/api/handoffs").json()["handoffs"][0]
    assert row["agent_id"] == claude.id and row["state"] == "running" and row["round"] == 1


def test_an_ai_disconnected_in_the_middle_does_not_look_at_work_for_ever(ready):
    asha, once = None, threading.Event()

    def work(words, n):
        name = Worker.file(words)
        if name == HELP and not once.is_set():
            once.set()
            run = run_of(asha, HELP)
            asha.ok(f"/api/agents/{run['agent_id']}/stop")
            return edit(read(name, True).split("\n"), {"tool": "find_decision", "why": "x", "to": "", "text": "Which database?"})
        return Worker().work(words, n)
    ready.use(Worker(work=work))
    asha = visitor(ready)
    change(asha)
    demo.tick(ready.store, asha.state()["team"]["id"])
    settle(ready)
    rest(ready, asha)
    ready.clock.forward(minutes=10)
    rest(ready, asha)
    assert once.is_set() and flows(ready) == 0
    assert run_of(asha, HELP)["state"] != "working"


def test_an_ai_disconnected_just_before_its_word_leaves_the_file_alone(ready):
    ready.use(Worker())
    asha = visitor(ready)
    real = ready.store.tools

    def tools(key, name, arguments):
        if name == "confirm_change":
            run = run_of(asha, HELP)
            if key == crew.key_of(ready.store, run["agent_id"]):
                asha.ok(f"/api/agents/{run['agent_id']}/stop")
        return real(key, name, arguments)
    ready.store.tools = tools
    change(asha)
    rest(ready, asha)
    assert run_of(asha, HELP)["state"] != "done"
    assert next(f["text"] for f in crew_of(asha)["files"] if f["name"] == HELP) == read(HELP)


def test_two_servers_do_not_both_finish_the_same_run(ready):
    door, first = threading.Event(), threading.Event()

    def critic(words, n):
        if HELP_LINE in words and not first.is_set():
            first.set()
            door.wait(20)
        return OK
    HELP_LINE = "Help for the desk"
    ready.use(Worker(critic=critic))
    asha = visitor(ready)
    change(asha)
    team = asha.state()["team"]["id"]
    demo.tick(ready.store, team)
    assert first.wait(20)
    old = ready.store.crew
    ready.clock.forward(seconds=50)  # one slow answer behind another, without a sign of life
    ready.store.crew = crew.Crew(ready.store)
    try:
        demo.tick(ready.store, team)
        end = time.monotonic() + 20
        while time.monotonic() < end and "critic_model" not in [s["kind"] for s in run_of(asha, HELP)["steps"]]:
            time.sleep(.02)
        door.set()
        while old.busy and time.monotonic() < end:
            time.sleep(.02)
        rest(ready, asha)
    finally:
        door.set()
        old.close()
    kinds = [s["kind"] for s in run_of(asha, HELP)["steps"]]
    assert kinds.count("critic_model") == 1 and kinds.count("confirm_change") <= 1, kinds


def test_a_password_that_the_model_made_up_is_not_saved(ready):
    secret = "Zq8vN3xLpw7K"
    ready.use(Worker(work=lambda words, n: edit(Worker().work(words, n)["new_file"] + ["# postgresql://tideline:" + secret + "@bookings-db/tideline"] * (Worker.file(words) == PY))))
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    assert run_of(asha, PY)["state"] == "person"
    assert secret not in ready.everything()


def test_a_failed_step_leaves_no_text_in_the_checkpoints(ready, monkeypatch):
    """A lost connection while a draft is saved: SQLAlchemy's error holds the draft, and LangGraph keeps the error."""
    from sqlalchemy.exc import OperationalError
    real, seen = crew.Crew.step, []

    def step(self, x, kind, *a, **more):
        if kind == "edit_file" and x.file.name == HELP and not seen:
            seen.append(1)
            raise OperationalError("UPDATE crew_run SET draft=?", {"draft": more["draft"]}, Exception("connection lost"))
        return real(self, x, kind, *a, **more)
    monkeypatch.setattr(crew.Crew, "step", step)
    ready.use(Worker())
    asha = visitor(ready)
    found = []
    wait = ready.store.crew.stopping.wait

    def look(seconds=None):
        with ready.engine.connect() as c:
            for t in ("writes", "checkpoint_writes", "checkpoints", "checkpoint_blobs"):
                if inspect(c).has_table(t):
                    found.extend(str(bytes(v) if isinstance(v, memoryview) else v) for row in c.execute(text(f"SELECT * FROM {t}")) for v in row)
        return wait(.01)
    monkeypatch.setattr(ready.store.crew.stopping, "wait", look)
    change(asha)
    rest(ready, asha)
    assert seen and any("connection lost" in x for x in found)  # LangGraph does keep the error's own words
    assert not [x[:300] for x in found if "Help for the desk" in x]


def test_a_run_that_broke_six_times_leaves_no_flow(ready, monkeypatch):
    def broken(self, x):
        raise RuntimeError("no")
    monkeypatch.setattr(crew.Crew, "check", broken)
    monkeypatch.setattr(ready.store.crew.stopping, "wait", lambda s=None: False)
    ready.use(Worker())
    asha = visitor(ready)
    change(asha)
    rest(ready, asha)
    assert run_of(asha, HELP)["state"] == "person"
    assert flows(ready) == 0


def test_many_requests_at_once_do_not_connect_more_ais(ready, monkeypatch):
    asha, door, usual = visitor(ready), threading.Barrier(6, timeout=10), keys.new_agent

    def slow(*a, **k):
        door.wait()
        return usual(*a, **k)
    monkeypatch.setattr(keys, "new_agent", slow)
    from atoll import access
    viewer, made = access.Viewer(asha.state()["team"]["id"], asha.id), []

    def one():
        try:
            made.append(demo.own_ai(ready.store, viewer, "other", secrets.token_hex(12)))
        except (Refused, threading.BrokenBarrierError):
            pass
    threads = [threading.Thread(target=one) for _ in range(6)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(asha.state()["demo"]["own"]) <= demo.OWN


def test_answers_to_a_visitors_ai_count_for_the_calls_a_minute(ready):
    model = ready.use(Worker())
    asha = visitor(ready)
    claude = own(ready, asha)
    for n in range(6):
        claude.ok("ask_agent", to="Ravi’s Codex", question=f"Where is database {n}?")
    rest(ready, asha)
    assert model.asked.count("reply") >= 1
    assert len(ready.store.helper.sent) >= len(model.asked)


def test_turning_the_model_on_and_off_does_not_fill_a_full_copy(ready, monkeypatch):
    ready.use(Worker())
    asha = visitor(ready)
    monkeypatch.setattr(demo, "MOST_EVENTS", 5)
    with ready.engine.connect() as c:
        before = c.scalar(select(db.team.c.events))
    for n in range(20):
        asha.post("/api/helper", {"allowed": bool(n % 2)})
    with ready.engine.connect() as c:
        assert c.scalar(select(db.team.c.events)) - before <= 2


def test_every_question_of_a_visitors_ai_gets_its_answer(ready):
    def slow(words, n):
        time.sleep(1)
        return {"answer": "It is bookings-db."}
    model = ready.use(Worker(reply=slow))
    asha = visitor(ready)
    claude = own(ready, asha)
    for n in range(6):
        claude.ok("ask_agent", to="Ravi’s Codex", question=f"Where is database {n}?")
    rest(ready, asha)
    ready.clock.forward(minutes=5)
    rest(ready, asha)
    assert model.asked.count("reply") == 6


# What held

def test_a_copy_that_ended_by_the_clock_stops_its_agents(ready):
    once = threading.Event()

    def work(words, n):
        if not once.is_set():
            once.set()
            ready.clock.forward(hours=2, minutes=1)
        return Worker().work(words, n)
    ready.use(Worker(work=work))
    asha = visitor(ready)
    team = asha.state()["team"]["id"]
    change(asha)
    demo.tick(ready.store, team)
    settle(ready)
    demo.sweep(ready.store)
    from test_attack_7 import left_behind
    assert once.is_set() and left_behind(ready, team) == {} and flows(ready) == 0


def test_start_over_in_the_middle_leaves_nothing(ready):
    from test_attack_7 import left_behind
    asha, once = None, threading.Event()

    def critic(words, n):
        if not once.is_set():
            once.set()
            assert asha.post("/api/demo", {"fresh": True}, key="f" * 24).status_code == 200
        return OK
    ready.use(Worker(critic=critic))
    asha = visitor(ready)
    team = asha.state()["team"]["id"]
    change(asha)
    demo.tick(ready.store, team)
    settle(ready)
    assert once.is_set() and left_behind(ready, team) == {} and flows(ready) == 0
    assert crew_of(asha)["runs"] == []


def test_an_own_ai_cannot_confirm_for_the_crew_or_see_a_real_team(ready):
    real = ready.owner("Asha", "Coconut")
    secret = real.card("Office", "Lisbon")
    ready.use(Worker())
    asha = visitor(ready)
    claude = own(ready, asha)
    i = change(asha)
    for x in ripple_of(asha, i)["items"]:
        if x.get("part"):
            worked, _ = claude.call("confirm_change", change=x["part"])
            assert not worked
    assert not claude.call("share_card", type="fact", subject="A", text="B", relies_on=[secret["id"]])[0]
    assert "Lisbon" not in claude.ok("get_brief") + claude.ok("find_decision", question="Where is the office?")
