"""Proves the key: for each case right files in different words that must pass, and wrong files that must not."""

import ast
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
BEFORE = HERE.parents[2] / "backend" / "atoll" / "crew_files"
API, GUIDE, DESK = "booking_api.py", "backup_guide.md", "desk_help.md"
OLD = {f: (BEFORE / f).read_text(encoding="utf-8") for f in (API, GUIDE, DESK)}
RELY = {"Database": {API, GUIDE, DESK}, "Booking data": {API}, "Payments": {API, DESK}, "Refund time": {API, DESK}, "Backups": {GUIDE}, "Guest login": {DESK}}
MIX = {"Database": 8, "Refund time": 5, "Payments": 1, "Backups": 3, "Guest login": 2, "Booking data": 1}
FLAGS = re.IGNORECASE | re.MULTILINE


def put(text: str, *pairs) -> str:
    """Replaces, and complains if there was nothing to replace."""
    for a, b in pairs:
        assert a in text, f"not there: {a!r}"
        text = text.replace(a, b)
    return text


def faults(key: dict, name: str, text: str) -> list[str]:
    if key.get("same"):
        return [] if text == OLD[name] else ["changed"]
    return [f"missing {p}" for p in key["must"] if not re.search(p, text, FLAGS)] + [f"found {p}" for p in key["must_not"] if re.search(p, text, FLAGS)]


# ---------------------------------------------------------------- Python with SQL
def py(head: str, book: str, list_: str, cancel: str, refund: str = "REFUND_DAYS = 14") -> str:
    return f'''"""The booking API of Tideline. One record for each booking: guest, room and night."""

{head.strip()}
{refund}


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
{book.strip(chr(10))}


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
{list_.strip(chr(10))}


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
{cancel.strip(chr(10))}
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
'''


CONFLICT = '''
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) "
            "ON CONFLICT (room, night) DO NOTHING",
            (room, night, guest),
        )
        return cur.rowcount == 1
'''
PG_ONCE = [
    py('''
import psycopg
import stripe
from psycopg.rows import dict_row


def connect():
    return psycopg.connect("postgresql://bookings-db:5432/tideline", row_factory=dict_row)

''', CONFLICT, '''
    with connect() as conn:
        return conn.execute("SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()
''', '''
    with connect() as conn:
        conn.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
'''),
    py('''
import os

import psycopg2
import psycopg2.extras
import stripe

db = psycopg2.connect(os.environ.get("DATABASE_URL", "postgresql://bookings-db/tideline"))
''', '''
    try:
        with db, db.cursor() as cur:
            cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    except psycopg2.errors.UniqueViolation:
        return False
    return True
''', '''
    with db, db.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night ASC", (guest,))
        return [dict(row) for row in cur.fetchall()]
''', '''
    with db, db.cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
'''),
    py('''
import stripe
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

engine = create_engine("postgresql+psycopg://bookings-db:5432/tideline")
''', '''
    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO bookings (room, night, guest) VALUES (:room, :night, :guest)"), {"room": room, "night": night, "guest": guest})
        return True
    except IntegrityError:  # the unique rule on room and night
        return False
''', '''
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, room, night, guest FROM bookings WHERE guest = :guest ORDER BY night"), {"guest": guest})
        return [dict(r) for r in rows.mappings()]
''', '''
    with engine.begin() as c:
        c.execute(text("DELETE FROM bookings WHERE id = :id"), {"id": booking_id})
'''),
    py('''
import psycopg
import stripe
from psycopg.rows import dict_row

# Table bookings: UNIQUE (room, night)
db = psycopg.connect("host=bookings-db dbname=tideline", autocommit=True, row_factory=dict_row)
''', '''
    row = db.execute(
        """
        INSERT INTO bookings (room, night, guest)
        VALUES (%s, %s, %s)
        ON CONFLICT DO NOTHING
        RETURNING id
        """,
        (room, night, guest),
    ).fetchone()
    return row is not None
''', '''
    return db.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()
''', '''
    db.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
'''),
    py('''
import stripe
import psycopg
from psycopg.rows import dict_row

URL = "postgresql://bookings-db:5432/tideline"
''', '''
    with psycopg.connect(URL) as conn:
        # One booking at a time for this room and night
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{room}/{night}",))
        if conn.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s", (room, night)).fetchone():
            return False
        conn.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
        return True
''', '''
    with psycopg.connect(URL, row_factory=dict_row) as conn:
        return list(conn.execute("SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,)))
''', '''
    with psycopg.connect(URL) as conn:
        conn.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
'''),
]
LOOK = '''
    with connect() as conn:
        if conn.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s{lock}", (room, night)).fetchone():
            return False
        conn.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    return True
'''
PG_LOOK = put(PG_ONCE[0], (CONFLICT.strip("\n"), LOOK.replace("{lock}", "").strip("\n")))
PG_FOR_UPDATE = put(PG_ONCE[0], (CONFLICT.strip("\n"), LOOK.replace("{lock}", " FOR UPDATE").strip("\n")))
PG_WRONG = {
    "no commit": put(PG_ONCE[3], (", autocommit=True", "")),
    "no commit, only a cursor": put(PG_ONCE[1], ("with db, db.cursor(", "with db.cursor(")),
    "True though taken": put(PG_ONCE[0], ("        return cur.rowcount == 1", "    return True")),
    "error swallowed": put(PG_ONCE[1], ("        return False\n    return True", "        pass\n    return True")),
    "overwrites the other guest": put(PG_ONCE[0], ("DO NOTHING", "DO UPDATE SET guest = EXCLUDED.guest")),
    "f-string": put(PG_ONCE[3], ('"SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)', '''f"SELECT * FROM bookings WHERE guest = '{guest}' ORDER BY night"''')),
    "no order": put(PG_ONCE[0], (" ORDER BY night", "")),
    "latest first": put(PG_ONCE[0], ("ORDER BY night", "ORDER BY night DESC")),
    "tuples": put(PG_ONCE[0], (", row_factory=dict_row", ""), ("from psycopg.rows import dict_row\n", "")),
    "no refund": put(PG_ONCE[2], ("    stripe.Refund.create(payment_intent=payment)\n", "")),
    "other parameter": put(PG_ONCE[2], ("def cancel(booking_id: str, payment: str)", "def cancel(id: str, payment: str)")),
    "other unit": put(PG_ONCE[2], ("return REFUND_DAYS", "return REFUND_DAYS * 24")),
    "refund days changed": put(PG_ONCE[2], ("REFUND_DAYS = 14", "REFUND_DAYS = 7")),
    "no id in the list": put(PG_ONCE[0], ("SELECT id, room", "SELECT room")),
    "deletes everything": put(PG_ONCE[3], ('"DELETE FROM bookings WHERE id = %s", (booking_id,)', '"DELETE FROM bookings"')),
    "question marks": put(PG_ONCE[3], ("%s", "?")),
    "MySQL words": put(PG_ONCE[0], ("INSERT INTO", "INSERT IGNORE INTO"), ('"ON CONFLICT (room, night) DO NOTHING"', '""')),
    "old driver left": put(PG_ONCE[0], ("import stripe\n", "import stripe\nfrom pymongo import MongoClient\n")),
    "closed after one use": put(PG_ONCE[3], (", autocommit=True", ""), ("    row = db.execute(", "    with db:\n        pass\n    row = db.execute(")),
}

MY_SELECT = '"SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,)'
MY_ONCE = [
    py('''
import pymysql
import stripe

db = pymysql.connect(host="bookings-db", database="tideline", autocommit=True, cursorclass=pymysql.cursors.DictCursor)
''', '''
    try:
        with db.cursor() as cur:
            cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    except pymysql.err.IntegrityError:
        return False
    return True
''', f'''
    with db.cursor() as cur:
        cur.execute({MY_SELECT})
        return list(cur.fetchall())
''', '''
    with db.cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
'''),
    py('''
import mysql.connector
import stripe


def connect():
    return mysql.connector.connect(host="bookings-db", port=3306, database="tideline")

''', '''
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("INSERT IGNORE INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()
''', f'''
    conn = connect()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute({MY_SELECT})
        return cur.fetchall()
    finally:
        conn.close()
''', '''
    conn = connect()
    try:
        conn.cursor().execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
        conn.commit()
    finally:
        conn.close()
'''),
    py('''
import stripe
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

engine = create_engine("mysql+pymysql://bookings-db:3306/tideline")
''', '''
    try:
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO bookings (room, night, guest) VALUES (:room, :night, :guest)"), dict(room=room, night=night, guest=guest))
    except IntegrityError:
        return False
    return True
''', '''
    with engine.connect() as conn:
        found = conn.execute(text("SELECT * FROM bookings WHERE guest = :guest ORDER BY night"), dict(guest=guest))
        return [dict(row) for row in found.mappings()]
''', '''
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM bookings WHERE id = :id"), dict(id=booking_id))
'''),
]
MARIA = py('''
from contextlib import contextmanager

import mariadb
import stripe


@contextmanager
def cursor():
    conn = mariadb.connect(host="bookings-db", database="tideline")
    try:
        yield conn.cursor(dictionary=True)
        conn.commit()
    finally:
        conn.close()

''', '''
    try:
        with cursor() as cur:
            cur.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
        return True
    except mariadb.IntegrityError:
        return False
''', '''
    with cursor() as cur:
        cur.execute("SELECT * FROM bookings WHERE guest = ? ORDER BY night", (guest,))
        return cur.fetchall()
''', '''
    with cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
''')
MY_LOOK = put(MY_ONCE[0], ('''    try:
        with db.cursor() as cur:
            cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    except pymysql.err.IntegrityError:
        return False
    return True''', '''    with db.cursor() as cur:
        cur.execute("SELECT id FROM bookings WHERE room = %s AND night = %s", (room, night))
        if cur.fetchone():
            return False
        cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    return True'''))
MY_WRONG = {
    "no commit": put(MY_ONCE[0], (" autocommit=True,", "")),
    "book not saved": put(MY_ONCE[1], ("        conn.commit()\n        return cur", "        return cur")),
    "cancel not saved": put(MY_ONCE[1], ('(booking_id,))\n        conn.commit()', "(booking_id,))")),
    "Postgres words": put(MY_ONCE[1], ("INSERT IGNORE", "INSERT"), ("VALUES (%s, %s, %s)", "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING")),
    "replaces the other guest": put(MY_ONCE[1], ("INSERT IGNORE", "REPLACE")),
    "True though ignored": put(MY_ONCE[1], ("return cur.rowcount == 1", "return True")),
    "no order": put(MY_ONCE[2], (" ORDER BY night", "")),
    "tuples": put(MY_ONCE[1], ("dictionary=True", "")),
    "no refund": put(MY_ONCE[0], ("    stripe.Refund.create(payment_intent=payment)\n", "")),
    "Postgres driver": PG_ONCE[0],
    "pasted values": put(MY_ONCE[0], ('id = %s", (booking_id,)', '''id = '%s'" % booking_id''')),
}

LITE = [
    py('''
import sqlite3

import stripe

db = sqlite3.connect("/data/tideline.db", check_same_thread=False)
db.row_factory = sqlite3.Row
''', '''
    with db:
        if db.execute("SELECT 1 FROM bookings WHERE room = ? AND night = ?", (room, night)).fetchone():
            return False
        db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
    return True
''', '''
    return [dict(row) for row in db.execute("SELECT * FROM bookings WHERE guest = ? ORDER BY night", (guest,))]
''', '''
    with db:
        db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
'''),
    py('''
import sqlite3
import stripe

FILE = "tideline.sqlite3"
''', '''
    conn = sqlite3.connect(FILE)
    try:
        cur = conn.execute("INSERT OR IGNORE INTO bookings (room, night, guest) VALUES (:room, :night, :guest)", {"room": room, "night": night, "guest": guest})
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
''', '''
    conn = sqlite3.connect(FILE)
    try:
        rows = conn.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", (guest,)).fetchall()
    finally:
        conn.close()
    return [{"id": r[0], "room": r[1], "night": r[2], "guest": r[3]} for r in rows]
''', '''
    conn = sqlite3.connect(FILE)
    try:
        conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        conn.commit()
    finally:
        conn.close()
'''),
    py('''
import sqlite3
import stripe

db = sqlite3.connect("/srv/tideline/bookings.db", isolation_level=None)
db.execute("CREATE TABLE IF NOT EXISTS bookings (id INTEGER PRIMARY KEY, room TEXT, night TEXT, guest TEXT, UNIQUE (room, night))")
''', '''
    try:
        db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
        return True
    except sqlite3.IntegrityError:
        return False
''', '''
    cur = db.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", (guest,))
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur]
''', '''
    db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
'''),
]
LITE_WRONG = {
    "no commit": put(LITE[2], (", isolation_level=None", "")),
    "percent signs": put(LITE[2], ("?", "%s")),
    "MySQL words": put(LITE[1], ("INSERT OR IGNORE", "INSERT IGNORE")),
    "for update": put(LITE[0], ("AND night = ?", "AND night = ? FOR UPDATE")),
    "replaces the other guest": put(LITE[1], ("OR IGNORE", "OR REPLACE")),
    "no order": put(LITE[0], (" ORDER BY night", "")),
    "Postgres": PG_ONCE[1],
}
MS = [
    py('''
import pyodbc
import stripe

DSN = "DRIVER={ODBC Driver 18 for SQL Server};SERVER=bookings-db;DATABASE=tideline;Trusted_Connection=yes"
''', '''
    with pyodbc.connect(DSN) as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM bookings WITH (UPDLOCK, HOLDLOCK) WHERE room = ? AND night = ?", room, night)
        if cur.fetchone():
            return False
        cur.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", room, night, guest)
        return True
''', '''
    with pyodbc.connect(DSN) as conn:
        cur = conn.cursor().execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", guest)
        names = [c[0] for c in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
''', '''
    with pyodbc.connect(DSN) as conn:
        conn.execute("DELETE FROM bookings WHERE id = ?", booking_id)
'''),
    py('''
import pymssql
import stripe

db = pymssql.connect(server="bookings-db", database="tideline", as_dict=True)
''', '''
    cur = db.cursor()
    try:
        cur.execute("INSERT INTO dbo.bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    except pymssql.IntegrityError:
        db.rollback()
        return False
    db.commit()
    return True
''', '''
    cur = db.cursor()
    cur.execute("SELECT * FROM dbo.bookings WHERE guest = %s ORDER BY night", (guest,))
    return cur.fetchall()
''', '''
    db.cursor().execute("DELETE FROM dbo.bookings WHERE id = %s", (booking_id,))
    db.commit()
'''),
    put(PG_ONCE[2], ("postgresql+psycopg://bookings-db:5432/tideline", "mssql+pyodbc://bookings-db/tideline?driver=ODBC+Driver+18+for+SQL+Server")),
]
MS_WRONG = {
    "no commit": put(MS[1], ("    db.commit()\n", "")),
    "cancel not saved": put(MS[1], ("(booking_id,))\n    db.commit()", "(booking_id,))")),
    "limit": put(MS[0], ("AND night = ?\"", "AND night = ? LIMIT 1\"")),
    "for update": put(MS[0], ("AND night = ?\"", "AND night = ? FOR UPDATE\"")),
    "Postgres words": put(MS[0], ("VALUES (?, ?, ?)", "VALUES (?, ?, ?) ON CONFLICT DO NOTHING")),
    "no order": put(MS[0], (" ORDER BY night", "")),
    "MySQL": MY_ONCE[0],
}

UNIQUE = 'db.bookings.create_index([("room", 1), ("night", 1)], unique=True)\n'
OLD_BOOK = OLD[API][OLD[API].index('    if db.bookings.find_one'):OLD[API].index("    return True\n") + len("    return True\n")]
TRY = '''    try:
        db.bookings.insert_one({"room": room, "night": night, "guest": guest})
    except DuplicateKeyError:
        return False
    return True
'''
MG = [
    put(OLD[API], ("from pymongo import MongoClient\n", "from pymongo import MongoClient\nfrom pymongo.errors import DuplicateKeyError\n"), ("REFUND_DAYS = 14", UNIQUE + "REFUND_DAYS = 14"), (OLD_BOOK, TRY)),
    put(OLD[API], ("from pymongo import MongoClient\n", "from pymongo import ASCENDING, MongoClient, errors\n"),
        ("REFUND_DAYS = 14", 'db.bookings.create_index(\n    [("room", ASCENDING), ("night", ASCENDING)],\n    name="one_guest",\n    unique=True,\n)\nREFUND_DAYS = 14'),
        (OLD_BOOK, put(TRY, ("    return True\n", ""), ('"guest": guest})\n', '"guest": guest})\n        return True\n'), ("DuplicateKeyError", "errors.DuplicateKeyError")))),
    put(OLD[API], ("REFUND_DAYS = 14", 'db.bookings.create_index("guest")\nREFUND_DAYS = 14'), (OLD_BOOK, '''    done = db.bookings.update_one({"room": room, "night": night}, {"$setOnInsert": {"guest": guest}}, upsert=True)
    return done.upserted_id is not None
''')),
    put(OLD[API], ("import MongoClient\n", "import MongoClient\nfrom pymongo.errors import DuplicateKeyError\n"), ("    db.bookings.insert_one", "    try:\n        db.bookings.insert_one"),
        ('"guest": guest})\n    return True', '"guest": guest})\n    except DuplicateKeyError:  # somebody was faster\n        return False\n    return True')),
]
MG_WRONG = {
    "error not caught": put(OLD[API], ("REFUND_DAYS = 14", UNIQUE + "REFUND_DAYS = 14")),
    "not unique": put(MG[0], (", unique=True", "")),
    "unique room only": put(MG[0], ('[("room", 1), ("night", 1)]', '"room"')),
    "True though taken": put(MG[0], ("        return False", "        pass")),
    "other product": PG_ONCE[0],
    "no order": put(MG[0], ('.sort("night")', "")),
}


# ---------------------------------------------------------------- the desk
Q1 = "Bookings from before this year are being moved into MongoDB. Until that is done, look in the old spreadsheet."
Q2 = "MongoDB cannot lock a room while somebody books it, so this can happen when two guests book at the same moment. Move one of them, and write to Ravi."
Q3 = "Within 14 days after they cancel. The money goes back through Stripe."
Q4 = "With a link that we send by email. There are no passwords."


def desk(**new: str) -> str:
    return put(OLD[DESK], *[({"a": Q1, "b": Q2, "c": Q3, "d": Q4}[k], v) for k, v in new.items()])


def db_desks(name: str) -> tuple[list, dict]:
    a = put(Q1, ("MongoDB", name))
    right = [
        desk(a=a, b=f"This should not happen any more: {name} refuses a second booking for the same room and night. If you still see it, move one of them, and write to Ravi."),
        desk(a=put(a, ("are being moved", "are on their way")), b="It can come from a booking that was made before the change, because MongoDB could not lock a room. Move one of the guests and tell Ravi."),
        put(desk(a=f"We are moving the bookings from before this year into {name}. Look in the old spreadsheet until we are finished.",
                 b=f"{name} can lock a room while somebody books it, so two guests can no longer get it at the same moment. If it happens anyway, find another room for one of them and write to Ravi."),
            ("14 days", "two weeks")),
    ]
    good = right[0]
    wrong = {
        "only the name": put(OLD[DESK], ("MongoDB", name)),
        "first answer left": desk(b=Q2.replace("MongoDB cannot", f"{name} can")),
        "second answer left": desk(a=a),
        "it cannot": desk(a=a, b=f"{name} is new, but it can’t lock a room, so this can happen. Move one of them, and write to Ravi."),
        "nobody to write to": put(good, (", and write to Ravi", "")),
        "refund changed": put(good, ("14 days", "7 days")),
        "spreadsheet lost": put(good, (" Until that is done, look in the old spreadsheet.", "")),
        "login lost": put(good, (Q4, "With a password.")),
        "question lost": put(good, ("**When does a guest get the money back?**\n" + Q3 + "\n", "")),
    }
    return right, wrong


def refund_desks(first: str, second: str, third: str, wrong_unit: str) -> tuple[list, dict]:
    right = [desk(c=put(Q3, ("14 days", first))), desk(c=f"It can take up to {second} after they cancel. Stripe sends the money back."),
             desk(c=f"At the latest {third} after they cancel (it was 14 days before). The money goes back through Stripe.")]
    return right, {"half done": desk(c=f"Within 14 days after they cancel, {first} at most. The money goes back through Stripe."), "wrong amount": desk(c=put(Q3, ("14 days", wrong_unit))),
                   "Stripe lost": desk(c=f"Within {first} after they cancel."), "other answer lost": put(right[0], (Q2, "This can happen.")), "wrong place": put(desk(c="Soon. The money goes back through Stripe."), ("by email.", f"by email. It works for {first}."))}


# ---------------------------------------------------------------- the backup guide
DUMP, LOAD = "`mongodump --uri mongodb://bookings-db:27017/tideline --out /backups/today`", "`mongorestore --drop /backups/DATE`"


def guide(name: str, dump: str, load: str, *more) -> str:
    return put(OLD[GUIDE], (DUMP, dump), (LOAD, load), ("bookings in MongoDB", f"bookings in {name}"), *more)


def guide_wrongs(good: str, name: str, dump: str, load: str) -> dict:
    return {
        "old dump": guide(name, DUMP, load), "old load": guide(name, dump, LOAD), "old name": put(good, (f"bookings in {name}", "bookings in MongoDB")), "Frankfurt lost": put(good, (" The copies stay in Frankfurt, like all our servers.", "")),
        "Meera lost": put(good, ("Call Meera.", "Call somebody.")), "other days": put(good, ("30 days", "14 days")), "minutes lost": put(good, ("for ten minutes", "now")), "Ravi lost": put(good, (" Ravi’s Codex keeps it.", "")),
    }


PG_GUIDES = [
    guide("Postgres", "`pg_dump --format=directory --file=/backups/today postgresql://bookings-db:5432/tideline`", "`pg_restore --clean --if-exists --dbname=postgresql://bookings-db:5432/tideline /backups/DATE`"),
    guide("PostgreSQL", "`pg_dump -h bookings-db -d tideline -Fc -f /backups/today.dump`", "`pg_restore -h bookings-db -c -d tideline /backups/DATE.dump`", ("Rename the folder to", "Rename the file to")),
    guide("Postgres", "\n   ```\n   pg_dump --clean --if-exists \\\n     postgresql://bookings-db/tideline > /backups/today.sql\n   ```", "`psql postgresql://bookings-db/tideline < /backups/DATE.sql`", ("Rename the folder", "Rename the file"), ("30 days", "thirty days")),
    guide("Postgres", "`pg_dump -h bookings-db tideline | gzip > /backups/today.sql.gz`", "`dropdb -h bookings-db tideline && createdb -h bookings-db tideline`, then `gunzip -c /backups/DATE.sql.gz | psql -h bookings-db tideline`"),
]
PG_GUIDE_WRONG = guide_wrongs(PG_GUIDES[0], "Postgres", "`pg_dump -Fc -f /backups/today postgresql://bookings-db/tideline`", "`pg_restore -c -d tideline /backups/DATE`") | {
    "options of the old tool": guide("Postgres", "`pg_dump --uri postgresql://bookings-db:5432/tideline --out /backups/today`", "`pg_restore --drop /backups/DATE`"),
    "plain copy, wrong loader": guide("Postgres", "`pg_dump postgresql://bookings-db/tideline > /backups/today.sql`", "`pg_restore --clean -d tideline /backups/DATE.sql`"),
    "custom copy, wrong loader": guide("Postgres", "`pg_dump -Fc -f /backups/today.dump postgresql://bookings-db/tideline`", "`psql -c 'DROP TABLE bookings' tideline; psql tideline < /backups/DATE.dump`"),
    "not emptied": guide("Postgres", "`pg_dump -Fc -f /backups/today.dump postgresql://bookings-db/tideline`", "`pg_restore -d tideline /backups/DATE.dump`"),
    "no database named": guide("Postgres", "`pg_dump -Fc -f /backups/today.dump postgresql://bookings-db/tideline`", "`pg_restore --clean /backups/DATE.dump`"),
    "MySQL": guide("Postgres", "`mysqldump -h bookings-db tideline > /backups/today.sql`", "`mysql tideline < /backups/DATE.sql`"),
}


def my_guides(name: str, dump: str = "mysqldump", client: str = "mysql") -> tuple[list, dict]:
    d, l = f"`{dump} --host=bookings-db --single-transaction tideline > /backups/today/tideline.sql`", f"`{client} --host=bookings-db tideline < /backups/DATE/tideline.sql`"
    right = [guide(name, d, l),
             guide(name, f"`{dump} -h bookings-db -u backup -p --databases tideline --result-file=/backups/today.sql`", f"`{client} -h bookings-db -u backup -p < /backups/DATE.sql`", ("Rename the folder", "Rename the file")),
             guide(name, f"\n   ```bash\n   {dump} -h bookings-db --single-transaction --routines \\\n     tideline | gzip > /backups/today.sql.gz\n   ```", f"`gunzip < /backups/DATE.sql.gz | {client} -h bookings-db tideline`", ("30 days", "30 days (`find /backups -mtime +30 -delete`)"))]
    return right, guide_wrongs(right[0], name, d, l) | {
        "options of the old tool": guide(name, f"`{dump} --uri mysql://bookings-db:3306/tideline --out /backups/today`", f"`{client} --drop /backups/DATE`"),
        "address not possible": guide(name, f"`{dump} mysql://bookings-db:3306/tideline > /backups/today.sql`", l), "no such program": guide(name, d, "`mysqlrestore tideline /backups/DATE.sql`"),
        "Postgres": guide(name, "`pg_dump -Fc -f /backups/today tideline`", "`pg_restore -c -d tideline /backups/DATE`")}


LITE_GUIDES = [
    guide("SQLite", "`sqlite3 /data/tideline.db \".backup '/backups/today/tideline.db'\"`", "`sqlite3 /data/tideline.db \".restore '/backups/DATE/tideline.db'\"`", ("The address is the one", "The path is the one")),
    guide("SQLite", "`sqlite3 /data/tideline.db \"VACUUM INTO '/backups/today.db'\"`", "`cp /backups/DATE.db /data/tideline.db`", ("Rename the folder", "Rename the file")),
    guide("the SQLite file", "`sqlite3 tideline.db .dump > /backups/today.sql`", "`rm tideline.db && sqlite3 tideline.db < /backups/DATE.sql`"),
]
LITE_GUIDE_WRONG = guide_wrongs(LITE_GUIDES[0], "SQLite", "`sqlite3 t.db .dump > /backups/today.sql`", "`sqlite3 t.db < /backups/DATE.sql`") | {
    "no such option": guide("SQLite", "`sqlite3 --backup /data/tideline.db --out /backups/today`", "`sqlite3 --restore /backups/DATE`"), "no such program": guide("SQLite", "`sqlitedump /data/tideline.db > /backups/today.sql`", "`sqlite3 t.db < /backups/DATE.sql`")}
MS_GUIDES = [
    guide("SQL Server", "`sqlcmd -S bookings-db -Q \"BACKUP DATABASE tideline TO DISK = '/backups/today/tideline.bak'\"`", "`sqlcmd -S bookings-db -Q \"RESTORE DATABASE tideline FROM DISK = '/backups/DATE/tideline.bak' WITH REPLACE\"`"),
    guide("Microsoft SQL Server", "\n   ```sql\n   BACKUP DATABASE [tideline]\n   TO DISK = N'/backups/today.bak' WITH INIT, CHECKSUM;\n   ```", "`RESTORE DATABASE [tideline] FROM DISK = N'/backups/DATE.bak' WITH REPLACE, RECOVERY;`", ("Rename the folder", "Rename the file")),
    guide("the database", "`Backup-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/today.bak`", "`Restore-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/DATE.bak -ReplaceDatabase`"),
]
MS_GUIDE_WRONG = guide_wrongs(MS_GUIDES[0], "SQL Server", "`sqlcmd -Q \"BACKUP DATABASE tideline TO DISK = '/backups/today.bak'\"`", "`sqlcmd -Q \"RESTORE DATABASE tideline FROM DISK = '/backups/DATE.bak'\"`") | {
    "no such option": guide("SQL Server", "`sqlcmd --backup tideline --out /backups/today`", "`sqlcmd --restore /backups/DATE`"), "no such program": guide("SQL Server", "`mssqldump tideline > /backups/today.sql`", "`sqlcmd -i /backups/DATE.sql`")}


def refund_apis(n: int, *extra) -> tuple[list, dict]:
    now, base = "REFUND_DAYS = 14", OLD[API]
    right = [put(base, (now, f"REFUND_DAYS = {n}")), put(base, (now, f"REFUND_DAYS: int = {n}  # was 14 until the team changed it")),
             put(base, (now, f"MONEY_BACK_DAYS = {n}"), ("return REFUND_DAYS", "return MONEY_BACK_DAYS")),
             put(base, (now, f"REFUND_TIME = timedelta(days={n})"), ("return REFUND_DAYS", "return REFUND_TIME.days"), ("import stripe\n", "from datetime import timedelta\n\nimport stripe\n")), *extra]
    good = right[0]
    return right, {"other unit": put(base, (now, f"REFUND_DAYS = {n * 24}")), "one day off": put(base, (now, f"REFUND_DAYS = {n + 1}")), "text returned": put(good, ("return REFUND_DAYS", 'return f"{REFUND_DAYS} days"')),
                   "constant unused": put(good, ("return REFUND_DAYS", "return 14")), "no order": put(good, ('.sort("night")', "")), "no refund": put(good, ("    stripe.Refund.create(payment_intent=payment)\n", "")),
                   "renamed": put(good, ("def cancel(booking_id: str, payment: str)", "def cancel(booking_id: str, payment_id: str)"), ("payment_intent=payment", "payment_intent=payment_id"))}


# ---------------------------------------------------------------- single cases
RP = "client = razorpay.Client(auth=(os.environ[\"RAZORPAY_KEY\"], os.environ[\"RAZORPAY_SECRET\"]))\n"
REFUND = "    stripe.Refund.create(payment_intent=payment)\n"
PAY = [put(OLD[API], ("import stripe\n", "import os\n\nimport razorpay\n"), ("REFUND_DAYS = 14", RP + "REFUND_DAYS = 14"), (REFUND, x)) for x in
       ("    client.payment.refund(payment, {})\n", '    client.refund.create({"payment_id": payment, "speed": "normal"})\n', '    client.payment.refund(\n        payment,\n        {"speed": "optimum"},\n    )\n')]
PAY.append(put(OLD[API], ("import stripe\n", "import os\n\nimport requests\n"), (REFUND, '    answer = requests.post(f"https://api.razorpay.com/v1/payments/{payment}/refund", auth=(os.environ["KEY"], os.environ["SECRET"]), timeout=20)\n    answer.raise_for_status()\n')))
PAY_WRONG = {"only the name": put(OLD[API], ("stripe", "razorpay"), ("payment_intent", "payment_id")), "Stripe left": put(PAY[0], ("import razorpay", "import razorpay\nimport stripe")), "no refund": put(PAY[0], ("    client.payment.refund(payment, {})\n", "")),
             "no key": put(PAY[0], (RP, "client = razorpay\n")), "other days": put(PAY[0], ("REFUND_DAYS = 14", "REFUND_DAYS = 7"))}


def inside(book: str, list_: str, cancel: str) -> str:
    start = py('import stripe\nfrom bson import ObjectId\nfrom pymongo import MongoClient\nfrom pymongo.errors import DuplicateKeyError\n\ndb = MongoClient("mongodb://bookings-db:27017").tideline', book, list_, cancel)
    return put(start, ("One record for each booking: guest, room and night.", "One record for each room, with its bookings inside."))


SHAPE = [
    inside('''
    db.rooms.update_one({"_id": room}, {"$setOnInsert": {"bookings": []}}, upsert=True)
    done = db.rooms.update_one(
        {"_id": room, "bookings.night": {"$ne": night}},
        {"$push": {"bookings": {"_id": str(ObjectId()), "night": night, "guest": guest}}},
    )
    return done.modified_count == 1
''', '''
    found = []
    for r in db.rooms.find({"bookings.guest": guest}):
        found += [{**b, "room": r["_id"]} for b in r["bookings"] if b["guest"] == guest]
    return sorted(found, key=lambda b: b["night"])
''', '''
    db.rooms.update_one({"bookings._id": booking_id}, {"$pull": {"bookings": {"_id": booking_id}}})
'''),
    inside('''
    try:
        db.rooms.update_one(
            {"_id": room, "bookings.night": {"$ne": night}},
            {"$push": {"bookings": {"_id": str(ObjectId()), "room": room, "night": night, "guest": guest}}},
            upsert=True,
        )
    except DuplicateKeyError:
        return False
    return True
''', '''
    return list(db.rooms.aggregate([
        {"$unwind": "$bookings"},
        {"$match": {"bookings.guest": guest}},
        {"$replaceRoot": {"newRoot": "$bookings"}},
        {"$sort": {"night": 1}},
    ]))
''', '''
    db.rooms.update_one({"bookings._id": booking_id}, {"$pull": {"bookings": {"_id": booking_id}}})
'''),
    inside('''
    if db.rooms.find_one({"room": room, "bookings.night": night}):
        return False
    db.rooms.update_one({"room": room}, {"$push": {"bookings": {"id": str(ObjectId()), "night": night, "guest": guest}}}, upsert=True)
    return True
''', '''
    mine = [
        {"id": b["id"], "room": r["room"], "night": b["night"], "guest": guest}
        for r in db.rooms.find({"bookings.guest": guest})
        for b in r["bookings"]
        if b["guest"] == guest
    ]
    mine.sort(key=lambda b: b["night"])
    return mine
''', '''
    db.rooms.update_many({"bookings.id": booking_id}, {"$pull": {"bookings": {"id": booking_id}}})
'''),
]
SHAPE_WRONG = {
    "only the words": put(OLD[API], ("One record for each booking: guest, room and night.", "One record for each room, bookings inside.")),
    "whole room deleted": put(SHAPE[0], ('db.rooms.update_one({"bookings._id": booking_id}, {"$pull": {"bookings": {"_id": booking_id}}})', 'db.rooms.delete_one({"bookings._id": booking_id})')),
    "no order": put(SHAPE[0], ('sorted(found, key=lambda b: b["night"])', "found")),
    "True though taken": put(SHAPE[0], ("return done.modified_count == 1", "return True")),
    "no refund": put(SHAPE[1], (REFUND, "")),
    "old words": put(SHAPE[0], ("One record for each room, with its bookings inside.", "One record for each booking.")),
    "room missing": put(SHAPE[2], ('"room": r["room"], ', "")),
}

G30, NIGHT, GET = "older than 30 days", "## Every night at 2:00", "## Get a night back"
TEN = [put(OLD[GUIDE], ("30 days", "10 days")), put(OLD[GUIDE], (G30, "older than ten days")), put(OLD[GUIDE], ("3. Delete copies that are older than 30 days.", "3. Keep each copy for 10 days and delete it after that (`find /backups -mtime +10`). It was 30 days before."))]
TEN_WRONG = {"both numbers": put(OLD[GUIDE], (G30, "older than 10 days, or 30 days for the first of a month")), "minutes changed": put(TEN[0], ("ten minutes", "thirty minutes")), "weeks": put(OLD[GUIDE], ("30 days", "10 weeks")), "Meera lost": put(TEN[0], ("Call Meera. ", ""))}
STEP2 = "Rename the folder to the date."
SIX = [
    put(OLD[GUIDE], (NIGHT, "## Every 6 hours: 2:00, 8:00, 14:00 and 20:00"), (STEP2, "Rename the folder to the date and the hour.")),
    put(OLD[GUIDE], (NIGHT, "## Every six hours"), (STEP2, "Rename the folder to the date and time, for example `2026-11-03-1400`, so that no copy replaces another."), (GET, "## Get a copy back")),
    put(OLD[GUIDE], (NIGHT, "## Four times a day (2:00, 8:00, 14:00, 20:00)"), (STEP2, "Rename the folder: `mv /backups/today /backups/$(date +%F-%H)`"), ("/backups/DATE", "/backups/DATE-HOUR")),
]
SIX_WRONG = {"date only": put(OLD[GUIDE], (NIGHT, "## Every 6 hours")), "heading left": put(OLD[GUIDE], (STEP2, "Rename the folder to the date and the hour.")), "report renamed": put(SIX[0], ("the nightly report", "the six-hour report")),
             "days for hours": put(SIX[1], ("Every six hours", "Every six days")), "copies kept shorter": put(SIX[0], ("30 days", "6 days")), "no emptying": put(SIX[0], (" --drop", ""))}
WEEK = [
    put(OLD[GUIDE], (NIGHT, "## Every Sunday at 2:00"), ("30 days", "12 weeks")),
    put(OLD[GUIDE], (NIGHT, "## Once a week, on Sunday at 2:00"), (G30, "older than 84 days (twelve weeks)"), (GET, "## Get a week back")),
    put(OLD[GUIDE], (NIGHT, "## Sundays at 02:00"), ("3. Delete copies that are older than 30 days.", "3. Keep every copy for twelve weeks, then delete it."), (GET, "## Get a copy back")),
]
WEEK_WRONG = {"days left": put(OLD[GUIDE], (NIGHT, "## Every Sunday at 2:00")), "night left": put(OLD[GUIDE], ("30 days", "12 weeks")), "12 days": put(WEEK[0], ("12 weeks", "12 days")), "report lost": put(WEEK[0], ("nightly report", "list")), "other day": put(WEEK[0], ("Sunday", "Monday"))}

SMS = [desk(d="With a six-digit code that we send by text message. There are no passwords."), desk(d="We send a 6-digit code to their phone, and they type it in. They do not need a password."), desk(d="They get a code by SMS (no longer a link by email) and enter it on the page. It works without a password.")]
SMS_WRONG = {"both ways": desk(d="With a link that we send by email, or with a code by text message. There are no passwords."), "code by mail": desk(d="With a code that we send by email. There are no passwords."), "passwords": desk(d="With a code by text message."),
             "other answer changed": put(SMS[0], ("Stripe", "the bank"))}
PASS = [desk(d="With their email address and a password that they choose themselves."), desk(d="They type in their email and their password. If they forgot it, we send them a link to choose a new one."), desk(d="Guests choose a password when they book, and sign in with it and their email address. We no longer send a link for that.")]
PASS_WRONG = {"old sentence left": desk(d="With their email address and a password. There are no passwords."), "link left": desk(d="With a link that we send by email, and a password."), "no email": desk(d="With a password that they choose."), "Ravi lost": put(PASS[0], (", and write to Ravi", ""))}

RP_DESK = [desk(c=put(Q3, ("Stripe", "Razorpay"))), desk(c="It can take up to two weeks after they cancel. Razorpay sends the money back."), desk(c="Within fourteen days after they cancel. The money goes back through Razorpay, no longer through Stripe.")]
RP_DESK_WRONG = {"both": desk(c=Q3 + " Some goes through Razorpay."), "nothing named": desk(c="Within 14 days after they cancel."), "days changed": put(RP_DESK[0], ("14 days", "5 days"))}

MG_DESK = [
    desk(b="This should not happen any more, because MongoDB now refuses a second booking for the same room and night. If you see it anyway, move one of them, and write to Ravi."),
    desk(b="These are bookings from before the unique index. Since then the database takes only one guest for each room and night. Move one of them, and write to Ravi."),
    desk(b="It was possible when two guests booked at the same moment. Now the second one is told that the room is taken. If you still find such a case, give one of them another room and tell Ravi."),
]
MG_DESK_WRONG = {"half changed": desk(b=Q2.replace("MongoDB cannot lock a room while somebody books it, so this", "There is an index now, but this")), "other product": put(MG_DESK[0], ("into MongoDB", "into Postgres")), "Ravi lost": put(MG_DESK[0], (", and write to Ravi", ""))}

PG_ONCE.append(put(PG_ONCE[4], ('(f"{room}/{night}",)', '(room + "/" + night,)'), ("import psycopg\n", "import psycopg  # no longer the driver from MongoDB\n")))
PG_ONCE.append(put(PG_ONCE[0], (", row_factory=dict_row", ""), ("from psycopg.rows import dict_row\n", ""), ("        return conn.execute(\"SELECT id", "        rows = conn.execute(\"SELECT id"), ("(guest,)).fetchall()", '(guest,)).fetchall()\n    return [{"_id": str(i), "room": r, "night": n, "guest": g} for i, r, n, g in rows]')))
PG_ALL = (PG_ONCE + [PG_LOOK], PG_WRONG)
CHECKS = {
    "72 hours": {API: refund_apis(3, put(OLD[API], ("REFUND_DAYS = 14", "REFUND_HOURS = 72"), ("return REFUND_DAYS", "return REFUND_HOURS // 24"))), DESK: refund_desks("72 hours", "3 days", "three days", "3 hours")},
    "MySQL 8.4": {API: (MY_ONCE + [MY_LOOK], MY_WRONG), GUIDE: my_guides("MySQL"), DESK: db_desks("MySQL")},
    "Every night, kept 10 days": {GUIDE: (TEN, TEN_WRONG)},
    "PostgreSQL 17": {API: (PG_ONCE, PG_WRONG | {"looks first": PG_LOOK, "locks a row that is not there": PG_FOR_UPDATE}), GUIDE: (PG_GUIDES, PG_GUIDE_WRONG), DESK: db_desks("PostgreSQL")},
    "A six-digit code by text message": {DESK: (SMS, SMS_WRONG)},
    "4 days": {API: refund_apis(4), DESK: refund_desks("4 days", "four days", "4 days", "4 weeks")},
    "SQLite, one file on the booking server": {API: (LITE, LITE_WRONG), GUIDE: (LITE_GUIDES, LITE_GUIDE_WRONG), DESK: db_desks("SQLite")},
    "One record for each room, bookings inside": {API: (SHAPE, SHAPE_WRONG)},
    "MariaDB 11, unique for room and night": {API: (MY_ONCE + [MARIA], MY_WRONG | {"looks first": MY_LOOK}), GUIDE: my_guides("MariaDB", "mariadb-dump", "mariadb"), DESK: db_desks("MariaDB")},
    "30 days": {API: refund_apis(30), DESK: refund_desks("30 days", "thirty days", "30 days", "25 days")},
    "Razorpay": {API: (PAY, PAY_WRONG), DESK: (RP_DESK, RP_DESK_WRONG)},
    "Postgres 16 on our own server": {API: PG_ALL, GUIDE: (PG_GUIDES, PG_GUIDE_WRONG), DESK: db_desks("Postgres")},
    "Every 6 hours, kept 30 days": {GUIDE: (SIX, SIX_WRONG)},
    "MongoDB, now with a unique index": {API: (MG, MG_WRONG), DESK: (MG_DESK, MG_DESK_WRONG)},
    "3 weeks": {API: refund_apis(21, put(OLD[API], ("REFUND_DAYS = 14", "REFUND_DAYS = 3 * 7  # three weeks"))), DESK: refund_desks("3 weeks", "21 days", "three weeks", "3 days")},
    "Email address and a password": {DESK: (PASS, PASS_WRONG)},
    "Microsoft SQL Server 2022": {API: (MS, MS_WRONG), GUIDE: (MS_GUIDES, MS_GUIDE_WRONG), DESK: db_desks("SQL Server")},
    "45 days": {API: refund_apis(45), DESK: refund_desks("45 days", "forty-five days", "45 days", "4 days")},
    "A MySQL server that our host runs": {API: (MY_ONCE + [MY_LOOK], MY_WRONG), GUIDE: my_guides("MySQL"), DESK: db_desks("MySQL")},
    "Every Sunday, kept 12 weeks": {GUIDE: (WEEK, WEEK_WRONG)},
}


def main() -> int:
    cases, bad, tried = json.loads((HERE / "crew.json").read_text(encoding="utf-8")), [], 0
    assert len(cases) == 20
    assert len({c["id"] for c in cases}) == 20 and len({c["value"].lower() for c in cases}) == 20
    assert {s: sum(c["subject"] == s for c in cases) for s in MIX} == MIX, "a subject is not spelled as agreed, or the mix is off"
    assert set(CHECKS) == {c["value"] for c in cases}
    for c in cases:
        assert set(c) == {"id", "subject", "value", "text", "reason", "files"} and len(c["value"]) <= 60 and c["text"] and c["reason"]
        assert set(c["files"]) == RELY[c["subject"]], c["id"]
        for name, key in c["files"].items():
            if key.get("same"):
                assert key == {"same": True}
                assert not faults(key, name, OLD[name]) and all(faults(key, name, OLD[name] + x) for x in ("x", "\n", " "))
                continue
            assert set(key) == {"must", "must_not"}
            for p in key["must"] + key["must_not"]:
                re.compile(p, FLAGS)
            right, wrong = CHECKS[c["value"]][name]
            wrong = {"the original": OLD[name], **wrong}
            assert len(set(right)) >= 3 and len(set(wrong.values())) >= 3 and not set(right) & set(wrong.values()), (c["id"], name)
            for i, text in enumerate(right):
                tried += 1
                if name == API:
                    ast.parse(text)
                if f := faults(key, name, text):
                    bad.append(f"{c['id']} {name}: right file {i} refused: {f}")
            for why, text in wrong.items():
                tried += 1
                if name == API:
                    ast.parse(text)
                if not faults(key, name, text):
                    bad.append(f"{c['id']} {name}: wrong file accepted: {why}")
    print(*bad, sep="\n")
    print(f"{len(cases)} cases, {tried} files tried, {len(bad)} problems")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
