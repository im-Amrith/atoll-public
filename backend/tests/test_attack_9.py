"""Mistakes that agents really made in the third failure drill, and a check that runs their programs."""

import sys
from pathlib import Path

import pytest
from test_attack_8 import HELP, MYSQL, PY, WRONG, passes
from test_crew import ready, visitor  # noqa: F401
from test_crew_work import read, swap
from test_demo import stage  # noqa: F401

sys.path.append(str(Path(__file__).resolve().parents[2] / "eval"))
import try_api  # noqa: E402

GOOD = {
    "psycopg2": '''"""The booking API of Tideline. One record for each booking: guest, room and night."""

import psycopg2
import psycopg2.extras
import stripe

# The table needs UNIQUE (room, night).
db = psycopg2.connect(host="bookings-db", dbname="tideline")
db.autocommit = True
REFUND_DAYS = 14


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
    with db.cursor() as cur:
        cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) ON CONFLICT (room, night) DO NOTHING", (room, night, guest))
        return cur.rowcount == 1


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
    with db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,))
        return [dict(row) for row in cur.fetchall()]


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
    with db.cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
''', "pymysql": MYSQL.replace("cursorclass=", "autocommit=True, cursorclass="),
    "mysql.connector": MYSQL.replace("import pymysql", "import mysql.connector").replace("pymysql.connect(", "mysql.connector.connect(").replace("cursorclass=pymysql.cursors.DictCursor", "autocommit=True").replace("with db.cursor() as cur:", "with db.cursor(dictionary=True) as cur:"),
}


@pytest.mark.parametrize("library", GOOD)
def test_a_right_program_passes_and_really_works(library):
    assert try_api.problems(GOOD[library], "") == []
    assert passes(PY, GOOD[library], "Postgres" if library == "psycopg2" else "MySQL")


@pytest.mark.parametrize("line", ["return db.cursor().rowcount == 1", "return cur.rowcount == 0", "return cur.rowcount >= 0", "return True"])
def test_a_wrong_answer_about_the_room_is_refused(line):
    """The first of these was confirmed by an agent, passed by the Critic's model and missed by the answer key."""
    wrong = GOOD["psycopg2"].replace("return cur.rowcount == 1", line)
    assert try_api.problems(wrong, "")
    assert not passes(PY, wrong, "Postgres")


def test_a_psycopg_connection_has_no_rowcount():
    new = swap(PY, ("    made = db", "    db"), ("return made.rowcount", "return db.rowcount"), after=True)
    assert not passes(PY, new, "Postgres")
    assert not passes(PY, new.replace("db.rowcount", "db.cursor().rowcount"), "Postgres")


@pytest.mark.parametrize("what", [k for k, v in WRONG.items() if v[0] == PY and ("MySQL" in k or "MariaDB" in k)])
def test_the_run_finds_what_a_tester_found(what):
    assert try_api.problems(WRONG[what][1], "")


def test_a_help_text_keeps_what_people_do():
    line = "This should not happen as MySQL 8.4 ensures that only one booking is made per room. If it happens, write to Ravi."
    old = next(x for x in read(HELP).split("\n") if "cannot lock" in x)
    new = read(HELP).replace(old, line).replace("MongoDB", "MySQL 8.4")
    assert not passes(HELP, new, "MySQL 8.4")
    assert passes(HELP, new.replace("write to Ravi", "move one of them, and write to Ravi"), "MySQL 8.4")


@pytest.mark.parametrize("before, after", [(".fetchall()", ".all()"), (").fetchall()", ")\n    return db.fetchall()"), ("made.rowcount", "made.row_count"), ("db.execute(\"DELETE", "db.run(\"DELETE")])
def test_a_method_that_does_not_exist_is_refused(before, after):
    """A real agent wrote .all() for the demo's own change, and both checks let it through."""
    assert not passes(PY, swap(PY, (before, after), after=True), "Postgres")


def test_the_quick_keeper_says_the_same_as_the_slow_one(ready):
    """The page asks for all parts at once, because one question for each part was too slow on the free server."""
    from types import SimpleNamespace as Part

    from atoll import db, ripple
    from sqlalchemy import select, update
    asha = visitor(ready)
    team = asha.state()["team"]["id"]
    with ready.engine.begin() as c:
        people = list(c.scalars(select(db.person.c.id).where(db.person.c.team_id == team)))
        agents = list(c.scalars(select(db.agent.c.id).where(db.agent.c.team_id == team)))
        c.execute(update(db.person).where(db.person.c.id == people[-1]).values(left_at=1))
        c.execute(update(db.agent).where(db.agent.c.id == agents[0]).values(stopped_at=1))
        quick = ripple._keepers(c, team)
        for person in people:
            for agent in (None, "gone", *agents):
                for only in (None, person):
                    p = Part(team_id=team, person_id=person, agent_id=agent, only_for=only)
                    assert quick(p) == ripple._keeper(c, p)
