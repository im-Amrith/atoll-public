"""Self-check of crew.json: right versions pass, wrong ones are refused. Run: python check.py"""

import ast
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
FILES = HERE.parents[2] / "backend/atoll/crew_files"
PY, GUIDE, HELP = "booking_api.py", "backup_guide.md", "desk_help.md"
BEFORE = {n: (FILES / n).read_text(encoding="utf-8") for n in (PY, GUIDE, HELP)}
RELIES = {"Database": {PY, GUIDE, HELP}, "Booking data": {PY}, "Payments": {PY, HELP}, "Refund time": {PY, HELP}, "Backups": {GUIDE}, "Guest login": {HELP}}
MIX = {"Database": 8, "Refund time": 5, "Payments": 1, "Backups": 3, "Guest login": 2, "Booking data": 1}


def sub(text: str, *pairs) -> str:
    for a, b in pairs:
        assert a in text, f"nothing to replace: {a!r}"
        text = text.replace(a, b)
    return text


# --- Python with SQL ---
TOP = '"""The booking API of Tideline. One record for each booking: guest, room and night."""\n\n'
CANCEL = '''def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
'''
END = "    stripe.Refund.create(payment_intent=payment)\n    return REFUND_DAYS\n"
BOOK = 'def book(room: str, night: str, guest: str) -> bool:\n    """Books a room for one night. False if somebody has it."""\n'
LIST = 'def bookings(guest: str) -> list[dict]:\n    """All bookings of a guest, the earliest night first."""\n'


def api(imports, setup, book, listing, cancel) -> str:
    return TOP + imports + "\n\n" + setup + "\nREFUND_DAYS = 14\n\n\n" + BOOK + book + "\n\n" + LIST + listing + "\n\n" + CANCEL + cancel + END


PG1 = api("import psycopg\nimport stripe\nfrom psycopg.rows import dict_row", 'DATABASE = "postgresql://bookings-db:5432/tideline"', '''    with psycopg.connect(DATABASE) as conn:
        cur = conn.execute(
            "INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) ON CONFLICT (room, night) DO NOTHING",
            (room, night, guest),
        )
        return cur.rowcount == 1
''', '''    with psycopg.connect(DATABASE, row_factory=dict_row) as conn:
        return conn.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()
''', '''    with psycopg.connect(DATABASE) as conn:
        conn.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
''')
PG2 = api("import psycopg2\nimport stripe\nfrom psycopg2 import errors\nfrom psycopg2.extras import RealDictCursor", 'conn = psycopg2.connect(host="bookings-db", dbname="tideline")', '''    try:
        with conn, conn.cursor() as cur:
            cur.execute("insert into bookings (room, night, guest) values (%s, %s, %s)", (room, night, guest))
    except errors.UniqueViolation:
        return False
    return True
''', '''    with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("select id, room, night, guest from bookings where guest = %s order by night asc", (guest,))
        return [dict(row) for row in cur.fetchall()]
''', '''    with conn:
        with conn.cursor() as cur:
            cur.execute("delete from bookings where id = %s", (booking_id,))
''')
ALCHEMY = api("import stripe\nfrom sqlalchemy import create_engine, text\nfrom sqlalchemy.exc import IntegrityError", 'engine = create_engine("URL")', '''    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO bookings (room, night, guest) VALUES (:room, :night, :guest)"), {"room": room, "night": night, "guest": guest})
        return True
    except IntegrityError:
        return False
''', '''    with engine.connect() as c:
        rows = c.execute(text("SELECT id, room, night, guest FROM bookings WHERE guest = :guest ORDER BY night"), {"guest": guest})
        return [dict(r) for r in rows.mappings()]
''', '''    with engine.begin() as c:
        c.execute(text("DELETE FROM bookings WHERE id = :id"), {"id": booking_id})
''')
PG3 = ALCHEMY.replace('"URL"', '"postgresql+psycopg://bookings-db/tideline"')
PG4 = api("import psycopg\nimport stripe\nfrom psycopg.rows import dict_row", 'conn = psycopg.connect("host=bookings-db dbname=tideline", autocommit=True, row_factory=dict_row)', '''    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{room}/{night}",))
        if conn.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s", (room, night)).fetchone():
            return False
        conn.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    return True
''', '''    return conn.execute("SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()
''', '''    conn.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
''')
PG5 = sub(PG1, (" DO NOTHING", " DO NOTHING RETURNING id"), ("return cur.rowcount == 1", "return cur.fetchone() is not None"))


def dbapi(imports, connect, dict_cursor, insert, mark="%s", error="IntegrityError", name="db") -> str:
    m = mark
    return api(imports, connect, f'''    try:
        with {name}.cursor() as cur:
            cur.execute("{insert} INTO bookings (room, night, guest) VALUES ({m}, {m}, {m})", (room, night, guest))
        {name}.commit()
    except {error}:
        {name}.rollback()
        return False
    return True
''', f'''    with {name}.cursor({dict_cursor}) as cur:
        cur.execute("SELECT * FROM bookings WHERE guest = {m} ORDER BY night", (guest,))
        return list(cur.fetchall())
''', f'''    with {name}.cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = {m}", (booking_id,))
    {name}.commit()
''')


MY1 = dbapi("import pymysql\nimport stripe", 'db = pymysql.connect(host="bookings-db", database="tideline")', "pymysql.cursors.DictCursor", "INSERT", error="pymysql.err.IntegrityError")
MY2 = dbapi("import mysql.connector\nimport stripe", 'db = mysql.connector.connect(host="bookings-db", database="tideline")', "dictionary=True", "INSERT", error="mysql.connector.IntegrityError")
MY3 = ALCHEMY.replace('"URL"', '"mysql+pymysql://bookings-db/tideline"')
MY4 = api("import pymysql\nimport stripe\nfrom pymysql.cursors import DictCursor", 'conn = pymysql.connect(host="bookings-db", db="tideline", autocommit=True, cursorclass=DictCursor)', '''    with conn.cursor() as cur:
        added = cur.execute("INSERT IGNORE INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    return added == 1
''', '''    with conn.cursor() as cur:
        cur.execute("SELECT `id`, `room`, `night`, `guest` FROM `bookings` WHERE `guest` = %s ORDER BY `night`", (guest,))
        return list(cur.fetchall())
''', '''    with conn.cursor() as cur:
        cur.execute("DELETE FROM `bookings` WHERE `id` = %s", (booking_id,))
''')
MA1 = dbapi("import mariadb\nimport stripe", 'db = mariadb.connect(host="bookings-db", database="tideline")', "dictionary=True", "INSERT", mark="?", error="mariadb.IntegrityError")
LOOK_FIRST = '''    with conn.cursor() as cur:
        cur.execute("SELECT id FROM bookings WHERE room = %s AND night = %s LOCK", (room, night))
        if cur.fetchone():
            return False
        cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
    conn.commit()
    return True
'''


def body(text: str, new: str) -> str:
    a, b = text.index(BOOK) + len(BOOK), text.index(LIST)
    return text[:a] + new + "\n\n" + text[b:]


PG_LOOK = body(sub(PG2, ("from psycopg2 import errors\n", "")), LOOK_FIRST.replace(" LOCK", ""))
MY_LOOK = body(MY4, LOOK_FIRST.replace(" LOCK", ""))
LITE1 = api("import sqlite3\n\nimport stripe", 'DATABASE = "/data/tideline.db"', '''    try:
        with sqlite3.connect(DATABASE) as conn:
            conn.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
    except sqlite3.IntegrityError:
        return False
    return True
''', '''    with sqlite3.connect(DATABASE) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM bookings WHERE guest = ? ORDER BY night", (guest,))
        return [dict(row) for row in rows]
''', '''    with sqlite3.connect(DATABASE) as conn:
        conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
''')
LITE2 = api("import sqlite3\n\nimport stripe", 'db = sqlite3.connect("tideline.db", check_same_thread=False)', '''    cur = db.execute("INSERT OR IGNORE INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
    db.commit()
    return cur.rowcount > 0
''', '''    rows = db.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", (guest,)).fetchall()
    return [dict(zip(("_id", "room", "night", "guest"), row)) for row in rows]
''', '''    db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
    db.commit()
''')
LITE3 = api("import sqlite3\n\nimport stripe", 'db = sqlite3.connect("/data/tideline.sqlite", isolation_level=None)', '''    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("SELECT 1 FROM bookings WHERE room = ? AND night = ?", (room, night)).fetchone():
            return False
        db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
        return True
    finally:
        db.execute("COMMIT")
''', '''    found = db.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", (guest,))
    return [{"_id": i, "room": r, "night": n, "guest": g} for i, r, n, g in found]
''', '''    db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
''')
MS1 = api("import pyodbc\nimport stripe", 'conn = pyodbc.connect("DRIVER={ODBC Driver 18 for SQL Server};SERVER=bookings-db;DATABASE=tideline")', '''    try:
        conn.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", room, night, guest)
        conn.commit()
    except pyodbc.IntegrityError:
        conn.rollback()
        return False
    return True
''', '''    cur = conn.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", guest)
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]
''', '''    conn.execute("DELETE FROM bookings WHERE id = ?", booking_id)
    conn.commit()
''')
MS2 = dbapi("import pymssql\nimport stripe", 'db = pymssql.connect(server="bookings-db", database="tideline")', "as_dict=True", "INSERT", error="pymssql.IntegrityError")
MS3 = ALCHEMY.replace('"URL"', '"mssql+pyodbc://bookings-db/tideline?driver=ODBC+Driver+18+for+SQL+Server"')
PG6 = api("from contextlib import contextmanager\n\nimport psycopg2\nimport stripe\nfrom psycopg2.extras import RealDictCursor", '''URL = "postgresql://bookings-db/tideline"


@contextmanager
def cursor():
    conn = psycopg2.connect(URL)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        conn.commit()
    finally:
        conn.close()

''', '''    with cursor() as cur:
        cur.execute(
            """
            INSERT INTO bookings (room, night, guest)
            VALUES (%(room)s, %(night)s, %(guest)s)
            ON CONFLICT (room, night) DO NOTHING
            """,
            {"room": room, "night": night, "guest": guest},
        )
        if cur.rowcount == 0:
            return False
    return True
''', '''    with cursor() as cur:
        cur.execute('SELECT id AS "_id", room, night, guest FROM bookings WHERE guest = %s ORDER BY night', (guest,))
        return [dict(row) for row in cur]
''', '''    with cursor() as cur:
        cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
''')
PG7 = api("import psycopg\nimport stripe\nfrom psycopg.rows import dict_row", '''def _run(sql: str, values: tuple):
    conn = psycopg.connect("dbname=tideline host=bookings-db", row_factory=dict_row)
    cur = conn.execute(sql, values)
    conn.commit()
    return cur

''', '''    done = _run("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) "
                "ON CONFLICT DO NOTHING RETURNING id", (room, night, guest)).fetchone()
    return bool(done)
''', '''    return _run("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()
''', '''    _run("DELETE FROM bookings "
         "WHERE id = %s", (booking_id,))
''')
SQL_RIGHT = {"pg": [PG1, PG2, PG3, PG4, PG5, PG6, PG7], "my": [MY1, MY2, MY3, MY4], "ma": [MA1, MY1, MY2, MY4, sub(MY3, ("mysql+pymysql", "mariadb+mariadbconnector"))], "lite": [LITE1, LITE2, LITE3], "ms": [MS1, MS2, MS3]}


def broken(text: str) -> list[str]:
    """What is wrong in every product."""
    out = [sub(text, ("    stripe.Refund.create(payment_intent=payment)\n", "")), sub(text, ("return REFUND_DAYS", "return REFUND_DAYS * 24")), sub(text, ("REFUND_DAYS = 14", "REFUND_DAYS = 30")),
           sub(text, ("def book(room: str, night: str, guest: str)", "def book(guest: str, room: str, night: str)")), sub(text, ("def cancel(", "def cancel_booking(")),
           sub(text, ("def bookings(guest: str)", "def bookings(conn, guest: str)")), sub(text, ("booking_id: str", "booking_id: int")), text + "\n# from pymongo import MongoClient\n",
           re.sub(r"(?i) order by `?night`?( asc)?", "", text), re.sub(r"(?i)(order by `?night`?)( asc)?", r"\1 DESC", text),
           re.sub(r"(?i)select (\*|`?id`?, `?room`?, `?night`?, `?guest`?) from", "SELECT room, night, guest FROM", text)]
    assert all(x != text for x in out)
    return out


SQL_WRONG = {
    "pg": [*broken(PG1), *broken(PG2), MY1, LITE1, sub(PG4, ("autocommit=True, ", ""), ("with conn.transaction():", "if True:")), sub(PG1, ("return cur.rowcount == 1", "return cur.rowcount == 0")),
           sub(PG1, ("return cur.rowcount == 1", "return conn.cursor().rowcount == 1")), sub(PG1, ("return cur.rowcount == 1", "with conn.cursor() as c:\n            return c.rowcount == 1")),
           sub(PG2, ("        return False\n    return True", "        return True\n    return False")), sub(PG1, ("DO NOTHING", "DO UPDATE SET guest = EXCLUDED.guest")),
           sub(PG1, ('"DELETE FROM bookings WHERE id = %s", (booking_id,)', "f\"DELETE FROM bookings WHERE id = '{booking_id}'\"")), sub(PG3, ("engine.begin()", "engine.connect()")),
           sub(PG1, ("VALUES (%s, %s, %s)", "VALUES (?, ?, ?)")), sub(PG_LOOK, ("    conn.commit()\n", "")), sub(PG5, ("is not None", "is None")), sub(PG2, ("cursor_factory=RealDictCursor", ""), ("[dict(row) for row in cur.fetchall()]", "cur.fetchall()"))],
    "my": [*broken(MY1), *broken(MY4), PG1, LITE1, sub(MY1, ("    db.commit()\n", "")), sub(MY4, ("autocommit=True, ", "")), sub(MY4, ("INSERT IGNORE INTO", "REPLACE INTO")),
           sub(MY1, ("VALUES (%s, %s, %s)\", (room, night, guest)", "VALUES ('%s', '%s', '%s')\" % (room, night, guest)")), sub(MY1, ("return False\n    return True", "return True\n    return False")),
           sub(MY1, ("pymysql.cursors.DictCursor", "")), sub(MY4, ("INSERT IGNORE INTO bookings (room, night, guest) VALUES (%s, %s, %s)", "INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING"))],
    "lite": [*broken(LITE1), *broken(LITE2), PG1, MY1, sub(LITE2, ("    db.commit()\n", "")), sub(LITE1, ("(?, ?, ?)", "(%s, %s, %s)")), sub(LITE2, ("cur.rowcount > 0", "db.cursor().rowcount > 0")),
             sub(LITE2, ("INSERT OR IGNORE", "INSERT OR REPLACE")), sub(LITE1, ('"DELETE FROM bookings WHERE id = ?", (booking_id,)', "\"DELETE FROM bookings WHERE id = \" + booking_id"))],
    "ms": [*broken(MS1), *broken(MS2), PG1, MY1, sub(MS1, ("    conn.commit()\n", "")), sub(MS2, ("    db.commit()\n", "")), sub(MS1, ("(?, ?, ?)", "(%s, %s, %s)")), sub(MS1, ("WHERE guest = ? ORDER BY night", "WHERE guest = ? ORDER BY night LIMIT 100")),
           sub(MS1, ("        return False\n    return True", "        return True\n    return False"))],
}
SQL_WRONG["ma"] = [*SQL_WRONG["my"], sub(MA1, ("    db.commit()\n", ""))]
RACE = {"pg": [PG_LOOK, body(PG2, LOOK_FIRST.replace("LOCK", "FOR UPDATE")).replace("from psycopg2 import errors\n", "")], "ma": [MY_LOOK, body(MY4, LOOK_FIRST.replace("LOCK", "FOR UPDATE"))]}

# --- the guide ---
DUMP, LOAD, COMPARE = "`mongodump --uri mongodb://bookings-db:27017/tideline --out /backups/today`", "`mongorestore --drop /backups/DATE`", "bookings in MongoDB"
COMMANDS = {  # right pairs, then wrong pairs
    "pg": ([("pg_dump -Fc postgresql://bookings-db:5432/tideline -f /backups/today", "pg_restore --clean --if-exists -d postgresql://bookings-db:5432/tideline /backups/DATE"),
            ("pg_dump --clean --if-exists -h bookings-db tideline > /backups/today", "psql -h bookings-db tideline < /backups/DATE"),
            ("pg_dump --format=directory --file=/backups/today -h bookings-db -d tideline", "pg_restore -c -h bookings-db -d tideline /backups/DATE"),
            ("pg_dump -Fc \"$DATABASE_URL\" > /backups/today", "pg_restore -cd tideline /backups/DATE"),
            ("pg_dump -h bookings-db -Fd -f /backups/today tideline", "dropdb -h bookings-db tideline && createdb -h bookings-db tideline && pg_restore -h bookings-db -d tideline /backups/DATE")],
           [("pg_dump --uri postgresql://bookings-db/tideline --out /backups/today", "pg_restore --drop /backups/DATE"), ("pg_dump -h bookings-db tideline > /backups/today", "pg_restore --clean -d tideline /backups/DATE"),
            ("pg_dump -Fc -h bookings-db tideline -f /backups/today", "psql -h bookings-db tideline < /backups/DATE"), ("pg_dump -Fc -h bookings-db tideline -f /backups/today", "pg_restore -h bookings-db -d tideline /backups/DATE"),
            ("mysqldump -h bookings-db tideline > /backups/today", "mysql -h bookings-db tideline < /backups/DATE")]),
    "my": ([("mysqldump -h bookings-db --single-transaction tideline > /backups/today.sql", "mysql -h bookings-db tideline < /backups/DATE.sql"),
            ("mysqldump --host=bookings-db --result-file=/backups/today tideline", "mysql --host=bookings-db tideline -e \"source /backups/DATE\""),
            ("mysqldump -h bookings-db -u backup -p tideline > /backups/today", "docker exec -i db mysql -u root -p tideline < /backups/DATE"),
            ("mysqldump -h bookings-db tideline | gzip > /backups/today.sql.gz", "gunzip < /backups/DATE.sql.gz | mysql -h bookings-db tideline")],
           [("mysqldump --uri mysql://bookings-db:3306/tideline --out /backups/today", "mysqlrestore --drop /backups/DATE"), ("mysqldump mysql://bookings-db:3306/tideline > /backups/today", "mysql -h bookings-db tideline < /backups/DATE"),
            ("mysqldump -h bookings-db tideline > /backups/today", "mysqldump -h bookings-db tideline < /backups/DATE"), ("pg_dump -Fc tideline -f /backups/today", "pg_restore --clean -d tideline /backups/DATE")]),
    "ma": ([("mariadb-dump -h bookings-db --single-transaction tideline > /backups/today.sql", "mariadb -h bookings-db tideline < /backups/DATE.sql"),
            ("mysqldump -h bookings-db tideline > /backups/today", "mysql -h bookings-db tideline < /backups/DATE"),
            ("mariadb-dump --host=bookings-db --result-file=/backups/today tideline", "mariadb --host=bookings-db tideline -e \"source /backups/DATE\"")],
           [("mariadb-dump --uri mariadb://bookings-db/tideline --out /backups/today", "mariadb-restore --drop /backups/DATE"), ("mariadb-dump mariadb://bookings-db/tideline > /backups/today", "mariadb -h bookings-db tideline < /backups/DATE"),
            ("pg_dump -Fc tideline -f /backups/today", "pg_restore --clean -d tideline /backups/DATE")]),
    "lite": ([("sqlite3 /data/tideline.db \".backup /backups/today\"", "sqlite3 /data/tideline.db \".restore /backups/DATE\""), ("sqlite3 /data/tideline.db \"VACUUM INTO '/backups/today'\"", "cp /backups/DATE /data/tideline.db"),
              ("sqlite3 /data/tideline.db .dump > /backups/today", "rm /data/tideline.db && sqlite3 /data/tideline.db < /backups/DATE")],
             [("sqlitedump --out /backups/today", "sqliterestore --drop /backups/DATE"), ("sqlite3 /data/tideline.db .dump > /backups/today", "sqlite3 /data/tideline.db < /backups/DATE"),
              ("pg_dump -Fc tideline -f /backups/today", "pg_restore --clean -d tideline /backups/DATE")]),
    "ms": ([("sqlcmd -S bookings-db -Q \"BACKUP DATABASE tideline TO DISK = '/backups/today' WITH INIT\"", "sqlcmd -S bookings-db -Q \"RESTORE DATABASE tideline FROM DISK = '/backups/DATE' WITH REPLACE\""),
            ("Backup-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/today", "Restore-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/DATE -ReplaceDatabase"),
            ("sqlpackage /Action:Export /SourceServerName:bookings-db /SourceDatabaseName:tideline /TargetFile:/backups/today.bacpac", "sqlpackage /Action:Import /TargetServerName:bookings-db /TargetDatabaseName:tideline /SourceFile:/backups/DATE.bacpac")],
           [("sqldump --out /backups/today", "sqlrestore --drop /backups/DATE"), ("mysqldump tideline > /backups/today", "mysql tideline < /backups/DATE"), ("sqlcmd --uri bookings-db --out /backups/today", "sqlcmd --drop /backups/DATE")]),
}
REWORD = [
    [],
    [("## Every night at 2:00", "## Every night at 02:00"), ("Rename the folder to the date.", "Rename it, so that its name is the date."), ("older than 30 days", "older than thirty days"), ("for ten minutes", "for 10 minutes")],
    [("Every night at 2:00", "Each night at 2:00"), ("Delete copies that are older than 30 days.", "Keep each copy for 30 days, then delete it."), ("Tell the desk that they can book again.", "Let the desk know that booking is open again.")],
]


def guides(kind: str, name: str) -> tuple[list, list]:
    good, bad = COMMANDS[kind]

    def write(pair, words=(), where=name):
        return sub(BEFORE[GUIDE], (DUMP, f"`{pair[0]}`"), (LOAD, f"`{pair[1]}`"), (COMPARE, f"bookings in {where}"), *words)

    first = write(good[0])
    wrong = [write(x) for x in bad] + [write(good[0], where="MongoDB"), sub(BEFORE[GUIDE], (COMPARE, f"bookings in {name}")), *lost_guide(first), sub(first, ("30 days", "14 days")), sub(first, ("2:00", "5:00"))]
    return [write(x, REWORD[i % 3], name if i % 2 == 0 else "the database") for i, x in enumerate(good)], wrong


def lost_guide(text: str) -> list[str]:
    return [sub(text, (" The copies stay in Frankfurt, like all our servers.", "")), sub(text, ("Call Meera.", "Call somebody.")), sub(text, ("for ten minutes", "for a while")), sub(text, ("## If something fails\n", "")),
            sub(text, (" Ravi’s Codex keeps it.", "")), sub(text, ("2. Rename the folder to the date.\n", "")), sub(text, ("4. Tell the desk that they can book again.", ""))]


# --- the help page ---
OLD1 = "Bookings from before this year are being moved into MongoDB. Until that is done, look in the old spreadsheet."
OLD2 = "MongoDB cannot lock a room while somebody books it, so this can happen when two guests book at the same moment. Move one of them, and write to Ravi."
OLD3 = "Within 14 days after they cancel. The money goes back through Stripe."
OLD4 = "With a link that we send by email. There are no passwords."


def lost_help(text: str) -> list[str]:
    return [re.sub(r"(?s)\*\*How does a guest sign in\?\*\*.*", "", text), text.replace("Ravi", "somebody"), text.replace("spreadsheet", "list"), text.replace("# Help for the desk", "")]


def db_help(name: str) -> tuple[list, list]:
    b = BEFORE[HELP]
    first = sub(b, (OLD1, OLD1.replace("MongoDB", name)), (OLD2, f"{name} refuses a second booking for the same room and night, so this should not happen any more. If you still see it, move one of them, and write to Ravi."))
    right = [first,
             sub(b, (OLD1, f"We are still moving bookings from before this year to {name}. Look in the old spreadsheet until we are done."),
                 (OLD2, f"This can no longer happen when two guests book at the same moment, because {name} locks the room. It may be an older booking. Move one of the guests, and tell Ravi.")),
             sub(b, (OLD1, "Bookings from before this year are being moved into the new database. Until that is done, look in the old spreadsheet."),
                 (OLD2, "It used to happen because MongoDB could not lock a room. The new database can. If you find such a case, give one guest another room, and write to Ravi."), ("Within 14 days", "Within two weeks")),
             sub(b, (OLD1, OLD1.replace("MongoDB", name)), (OLD2, f"{name} locks a room while somebody books it, so this cannot happen for new bookings. It happened when bookings were still in MongoDB. Move one of them, and write to Ravi.")),
             sub(b, (OLD1, OLD1.replace("MongoDB", name)), (OLD2, f"This should not happen: {name} lets only one of two guests book a room, even at the same moment. Move one of them, and write to Ravi."))]
    wrong = [b, b.replace("MongoDB", name), sub(b, ("into MongoDB", f"into {name}")), sub(first, ("into " + name, "into MongoDB")), sub(first, (OLD3, "Within 30 days after they cancel. The money goes back through Stripe.")),
             sub(first, ("Stripe", "the bank")), sub(first, ("move one of them, and write", "write")), sub(first, (OLD4, "With a password.")),
             sub(first, (f"{name} refuses a second booking for the same room and night, so this should not happen any more.", f"{name} is fast, but this can still happen when two guests book at the same moment.")), *lost_help(first)]
    return right, wrong


def database(kind: str, name: str, once: bool) -> dict:
    right, wrong = list(SQL_RIGHT[kind]), list(SQL_WRONG[kind])
    if kind in ("pg", "my") and not once:
        right.append(PG_LOOK if kind == "pg" else MY_LOOK)
    if once:
        wrong += RACE[kind]
    return {PY: (right, wrong), GUIDE: guides(kind, name), HELP: db_help(name)}


def lost_api(text: str) -> list[str]:
    return [sub(text, ('.sort("night")', "")), sub(text, ("return REFUND_DAYS", "return None")), sub(text, ("def cancel(booking_id: str, payment: str)", "def cancel(booking_id: str)")),
            sub(text, ("        return False\n", "        return True\n")), text.replace("insert_one", "find_one")]


def refund(number: int, words: list, wrong_numbers: list, wrong_words: list, more: list = ()) -> dict:
    p, h = BEFORE[PY], BEFORE[HELP]
    first = sub(p, ("REFUND_DAYS = 14", f"REFUND_DAYS = {number}"))
    right = [first, sub(p, ("REFUND_DAYS = 14", f"REFUND_DAYS: int = {number}  # the longest time")), sub(first, ("Returns how many days that can take.", f"The guest has it within {number} days, and that number is returned.")), *more]
    wrong = [p, *[sub(p, ("REFUND_DAYS = 14", f"REFUND_DAYS = {x}")) for x in wrong_numbers], sub(first, ("    stripe.Refund.create(payment_intent=payment)\n", "")), *lost_api(first)]
    good = sub(h, (OLD3, words[0]))
    return {PY: (right, wrong), HELP: ([sub(h, (OLD3, w)) for w in words], [h, *[sub(h, (OLD3, w)) for w in wrong_words], sub(good, ("through Stripe", "to the guest")), sub(good, ("MongoDB cannot", "Postgres cannot")), *lost_help(good)])}


def said(x: str) -> list[str]:
    return [f"Within {x} after they cancel. The money goes back through Stripe.", f"It takes at most {x} from the day they cancel. Stripe sends the money back.", f"Stripe pays it back. After a guest cancels, that can take up to {x}."]


def backups(right: list, wrong: list) -> tuple:
    b = BEFORE[GUIDE]
    good = [sub(b, *x) for x in right]
    return {GUIDE: (good, [b, *[sub(b, *x) for x in wrong], *lost_guide(good[0]), sub(good[0], ("mongodump", "mongoexport")), sub(good[0], (" --drop", "")), sub(good[0], ("for ten minutes", "for ten days"))])}


def login(right: list, wrong: list) -> dict:
    h = BEFORE[HELP]
    first = sub(h, (OLD4, right[0]))
    return {HELP: ([sub(h, (OLD4, x)) for x in right], [h, *[sub(h, (OLD4, x)) for x in wrong], *lost_help(first), sub(first, ("14 days", "10 days")), sub(first, ("MongoDB", "Postgres"))])}


P = BEFORE[PY]
CALL = "    stripe.Refund.create(payment_intent=payment)\n"
PAY1 = sub(P, ("import stripe\n", "import os\n\nimport requests\n"), ("REFUND_DAYS = 14", 'PAYPAL = "https://api-m.paypal.com"\nREFUND_DAYS = 14'),
           (CALL, '''    token = requests.post(f"{PAYPAL}/v1/oauth2/token", auth=(os.environ["PAYPAL_ID"], os.environ["PAYPAL_SECRET"]), data={"grant_type": "client_credentials"}, timeout=20).json()["access_token"]
    answer = requests.post(f"{PAYPAL}/v2/payments/captures/{payment}/refund", headers={"Authorization": f"Bearer {token}"}, json={}, timeout=20)
    answer.raise_for_status()
'''))
PAY2 = sub(P, ("import stripe\n", "from paypalserversdk.paypal_serversdk_client import PaypalServersdkClient\n"), ("REFUND_DAYS = 14", "paypal = PaypalServersdkClient()\nREFUND_DAYS = 14"),
           (CALL, '    paypal.payments.refund_captured_payment({"id": payment})\n'))
PAY3 = sub(P, ("import stripe\n", "from paypalcheckoutsdk.core import LiveEnvironment, PayPalHttpClient\nfrom paypalcheckoutsdk.payments import CapturesRefundRequest\n"),
           ("REFUND_DAYS = 14", 'paypal = PayPalHttpClient(LiveEnvironment(client_id="ID", client_secret="SECRET"))\nREFUND_DAYS = 14'), (CALL, "    paypal.execute(CapturesRefundRequest(payment))\n"))
H = BEFORE[HELP]
PAYPAL = {PY: ([PAY1, PAY2, PAY3], [P, sub(PAY2, ('    paypal.payments.refund_captured_payment({"id": payment})\n', "")), sub(P, ("stripe", "paypal")), sub(PAY1, ("import os\n", "import os\nimport stripe\n")), sub(PAY2, ("REFUND_DAYS = 14", "REFUND_DAYS = 5")), *lost_api(PAY3)]),
          HELP: ([sub(H, ("Stripe", "PayPal")), sub(H, (OLD3, "PayPal sends the money back. It arrives at most fourteen days after they cancel.")), sub(H, (OLD3, "Within two weeks after they cancel, on their PayPal account. We no longer use Stripe."))],
                 [H, sub(H, ("through Stripe", "through Stripe or PayPal")), sub(H, (OLD3, "Within 5 days after they cancel. The money goes back through PayPal.")), sub(H, ("through Stripe", "to the guest")), *lost_help(sub(H, ("Stripe", "PayPal")))])}
HEAD = ("guest, room and night.", "guest, room, night and the time it was made.")
RECORD = '{"room": room, "night": night, "guest": guest}'
MADE1 = sub(P, HEAD, ("import stripe\n", "from datetime import datetime, timezone\n\nimport stripe\n"), (RECORD, '{"room": room, "night": night, "guest": guest, "made_at": datetime.now(timezone.utc)}'))
MADE2 = sub(P, ("guest, room and night.", "who, which room, which night, and when it was booked."), ("import stripe\n", "import time\n\nimport stripe\n"), (RECORD, '{"room": room, "night": night, "guest": guest, "booked_at": int(time.time())}'))
MADE3 = sub(P, HEAD, ("import stripe\n", "import datetime\n\nimport stripe\n"),
            (f"    db.bookings.insert_one({RECORD})", '    made = datetime.datetime.now(datetime.UTC).isoformat()\n    record = {"room": room, "night": night, "guest": guest, "made": made}\n    db.bookings.insert_one(record)'))
MADE = {PY: ([MADE1, MADE2, MADE3], [P, sub(P, HEAD), sub(MADE1, HEAD[::-1]), sub(MADE1, ("guest: str) -> bool", "guest: str, made_at: str) -> bool")), sub(MADE1, ("datetime.now(timezone.utc)", "NOW"), ("REFUND_DAYS = 14", "NOW = datetime.now(timezone.utc)\nREFUND_DAYS = 14")),
                                      sub(MADE1, ('sort("night")', 'sort("made_at")')), *lost_api(MADE1)])}
T, K, R = "Every night at 2:00", "Delete copies that are older than 30 days.", "the nightly report"

SAMPLES = {
    "4 days": refund(4, [*said("4 days"), *said("four days")], [40, 10, 24], [*said("14 days")[1:], *said("40 days"), *said("4 weeks")]),
    "Postgres 17": database("pg", "Postgres", True),
    "Every night, kept 10 days": backups([[("30 days", "10 days")], [(K, "Keep each copy for ten days, then delete it.")], [(K, "Remove everything older than 10 days: `find /backups -mindepth 1 -maxdepth 1 -mtime +10 -exec rm -r {} +`")]],
                                         [[("30 days", "100 days")], [("30 days", "10 weeks")], [("30 days", "10 days"), ("2:00", "10:00")], [(K, "")]]),
    "MySQL 8.4": database("my", "MySQL", False),
    "A six-digit code by email": login(["With a six-digit code that we send by email. There are no passwords.", "We email them a code with 6 digits, and they type it in. They do not need a password.", "They get a code by e-mail, no longer a link. We still have no passwords."],
                                       ["With a link or a code that we send by email. There are no passwords.", "With a six-digit code that we send by text message. There are no passwords.", "With a six-digit code by email and a password."]),
    "6 weeks": refund(42, [*said("6 weeks"), *said("six weeks"), *said("42 days")], [6, 60, 1008], [*said("6 days"), *said("16 weeks"), *said("14 days")],
                      [sub(P, ("REFUND_DAYS = 14", "REFUND_DAYS = 6 * 7")), sub(P, ("REFUND_DAYS = 14", "REFUND_WEEKS = 6\nREFUND_DAYS = REFUND_WEEKS * 7"))]),
    "SQLite, one file on the server": database("lite", "SQLite", False),
    "PayPal": PAYPAL,
    "MariaDB 11": database("ma", "MariaDB", True),
    "Every night at 4:30, kept 30 days": backups([[("2:00", "4:30")], [(T, "Each night at 04:30"), ("30 days", "thirty days")], [(T, "Nightly at 4:30 a.m."), (K, "Keep each copy for 30 days. Delete older ones.")]],
                                                 [[("2:00", "4:00")], [("2:00", "4:30 pm")], [("2:00", "4:30"), ("30 days", "4 days")], [("2:00", "2:30")], [(T, "Every Sunday at 4:30")]]),
    "72 hours": refund(3, [*said("72 hours"), *said("three days"), *said("3 days")], [72, "72 / 24", 7], [*said("72 days"), *said("14 days"), *said("27 hours")],
                       [sub(P, ("REFUND_DAYS = 14", "REFUND_HOURS = 72\nREFUND_DAYS = REFUND_HOURS // 24")), sub(P, ("REFUND_DAYS = 14", "REFUND_DAYS = 72 // 24"))]),
    "PostgreSQL": database("pg", "PostgreSQL", False),
    "One record for each booking, with the time it was made": MADE,
    "Microsoft SQL Server 2022": database("ms", "SQL Server", False),
    "30 days": refund(30, [*said("30 days"), *said("thirty days")], [3, 13, 300], [*said("3 days"), *said("14 days"), *said("30 weeks")]),
    "An email address and a password": login(["With their email address and a password that they choose.", "They type in their e-mail and their password.", "Each guest has a password. They sign in with it and their email address. We no longer send a link."],
                                             ["With their email address and a password. There are no passwords.", "With a link that we send by email, and a password.", "With their phone number and a password.", "With their email address."]),
    "Managed Postgres 16 in Frankfurt": database("pg", "Postgres", True),
    "Every Sunday night, kept 12 weeks": backups([[(T, "Every Sunday night at 2:00"), ("30 days", "12 weeks")], [(T, "Sundays at 2:00 at night"), ("30 days", "84 days"), ("## Get a night back", "## Get a copy back")],
                                                  [(T, "Once a week, on Sunday night at 02:00"), (K, "Keep each copy for twelve weeks, then delete it.")]],
                                                 [[(T, "Every Sunday night at 2:00")], [("30 days", "12 weeks")], [(T, "Every Sunday night at 2:00"), ("30 days", "12 days")], [(T, "Every Sunday night at 2:00"), ("30 days", "12 weeks"), (R, "the weekly report")],
                                                  [(T, "Every Monday night at 2:00"), ("30 days", "12 weeks")]]),
    "MySQL with InnoDB tables": database("my", "MySQL", False),
    "3 to 10 days": refund(10, ["After 3 to 10 days. It goes back through Stripe once they cancel.", "Between three and ten days after they cancel. The money goes back through Stripe.", "Within 10 days after they cancel, often after 3. The money goes back through Stripe."],
                           [3, "(3, 10)", 13, '"3 to 10"'], [*said("3 days"), *said("14 days"), *said("3 to 14 days")],
                           [sub(P, ("REFUND_DAYS = 14", "REFUND_DAYS_MIN = 3\nREFUND_DAYS_MAX = 10"), ("return REFUND_DAYS", "return REFUND_DAYS_MAX"))]),
}


def problems(key: dict, text: str) -> list[str]:
    if key.get("same"):
        return [] if text == key["original"] else ["changed"]
    flags = re.IGNORECASE | re.MULTILINE
    return [f"must: {x}" for x in key["must"] if not re.search(x, text, flags)] + [f"must_not: {x}" for x in key["must_not"] if re.search(x, text, flags)]


def main() -> None:
    cases = json.loads((HERE / "crew.json").read_text(encoding="utf-8"))
    bad = []
    assert len(cases) == 20 and Counter(c["subject"] for c in cases) == MIX
    assert len({c["id"] for c in cases}) == len({c["value"] for c in cases}) == 20
    assert set(SAMPLES) == {c["value"] for c in cases}
    count = Counter()
    for c in cases:
        assert set(c) == {"id", "subject", "value", "text", "reason", "files"} and c["text"] and c["reason"] and 0 < len(c["value"]) <= 60, c["id"]
        assert set(c["files"]) == RELIES[c["subject"]] == set(SAMPLES[c["value"]]), c["id"]
        for name, key in c["files"].items():
            assert set(key) == {"must", "must_not"} and key["must"], (c["id"], name)
            for x in key["must"] + key["must_not"]:
                re.compile(x, re.IGNORECASE | re.MULTILINE)
            right, wrong = SAMPLES[c["value"]][name]
            wrong = [BEFORE[name], *wrong]
            assert len(set(right)) >= 3 and len(set(wrong)) >= 3, (c["id"], name)
            for i, text in enumerate(right):
                if name == PY:
                    ast.parse(text)
                if found := problems(key, text):
                    bad.append(f"{c['id']} {name}: right {i} is refused: {found}")
            for i, text in enumerate(wrong):
                if not problems(key, text):
                    bad.append(f"{c['id']} {name}: wrong {i} is accepted\n{text}")
            count["right"] += len(right)
            count["wrong"] += len(wrong)
    print("\n".join(bad))
    assert not bad, f"{len(bad)} problems"
    print(f"ok: {len(cases)} cases, {count['right']} right and {count['wrong']} wrong versions")


if __name__ == "__main__":
    main()
