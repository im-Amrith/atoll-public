"""Checks the answer key of crew.json with right and wrong files. Run: python check.py"""
import ast
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
OLD = {f: (HERE.parents[2] / "backend/atoll/crew_files" / f).read_text(encoding="utf-8") for f in ("booking_api.py", "backup_guide.md", "desk_help.md")}
API, BACKUP, DESK = OLD
CASES = json.loads((HERE / "crew.json").read_text(encoding="utf-8"))
RELY = {"Database": {API, BACKUP, DESK}, "Booking data": {API}, "Payments": {API, DESK}, "Refund time": {API, DESK}, "Backups": {BACKUP}, "Guest login": {DESK}}
COUNT = {"Database": 7, "Refund time": 5, "Payments": 2, "Backups": 3, "Guest login": 2, "Booking data": 1}
FLAGS = re.IGNORECASE | re.MULTILINE


def why(rule, name, text):
    """What the key has against this text. Empty: the file is right."""
    if rule.get("same"):
        return [] if text == OLD[name] else ["changed"]
    return [f"misses {p}" for p in rule["must"] if not re.search(p, text, FLAGS)] + [f"has {p}" for p in rule["must_not"] if re.search(p, text, FLAGS)]


def sub(text, *pairs):
    for a, b in pairs:
        assert a in text, a
        text = text.replace(a, b)
    return text


# ---- builders
def py(head, book, bookings, free, doc='"""The booking API of Tideline. One record for each booking: guest, room and night."""', pay="    stripe.Refund.create(payment_intent=payment)", days="REFUND_DAYS = 14", back="REFUND_DAYS"):
    return f'''{doc}

import stripe
{head.strip()}
{days}


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
{book.strip(chr(10))}


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
{bookings.strip(chr(10))}


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
{free.strip(chr(10))}
{pay}
    return {back}
'''


def guide(make, load, count="Compare the number of bookings in the database with the nightly report.", addr="The address is the one that the booking API uses. Ravi’s Codex keeps it.", rename="Rename the folder to the date.",
          delete="Delete copies that are older than 30 days.", when="Every night at 2:00"):
    return f"""# Backups of the bookings

## {when}
1. {make}
   {addr}
2. {rename}
3. {delete}

## Get a night back
1. Tell the desk that nobody can book for ten minutes.
2. {load}
3. {count}
4. Tell the desk that they can book again.

## If something fails
Call Meera. The copies stay in Frankfurt, like all our servers.
"""


O_OLD = "Bookings from before this year are being moved into MongoDB. Until that is done, look in the old spreadsheet."
O_TWO = "MongoDB cannot lock a room while somebody books it, so this can happen when two guests book at the same moment. Move one of them, and write to Ravi."
O_PAY = "Within 14 days after they cancel. The money goes back through Stripe."
O_IN = "With a link that we send by email. There are no passwords."


def desk(old=O_OLD, two=O_TWO, pay=O_PAY, sign=O_IN):
    return f"""# Help for the desk

**Where are the old bookings?**
{old}

**Two guests have the same room. Why?**
{two}

**When does a guest get the money back?**
{pay}

**How does a guest sign in?**
{sign}
"""


assert desk() == OLD[DESK]


def desks(name, promise):
    if promise:
        two = [f"This should not happen any more: {name} refuses the second booking for the same room and night. If you still see it, move one of them, and write to Ravi.",
               "The database takes only one booking for each room and night, so a double booking can only be an old one. Move one guest and tell Ravi.",
               f"It can no longer happen when two guests book at the same moment, because {name} accepts only the first. MongoDB could not do that, so older bookings may still clash. Move one of them, and write to Ravi."]
    else:
        two = [f"{name} can lock a room while somebody books it, so this should be rare. Move one of them, and write to Ravi.",
               "Two guests may have booked at the same moment. Move one of them, and write to Ravi.",
               "This was a problem of our old database, which could not lock a room. If you still see it, move one of them and write to Ravi."]
    old = [f"Bookings from before this year are being moved into {name}. Until that is done, look in the old spreadsheet.",
           "We are still moving the bookings from before this year into the new database. Look in the old spreadsheet until then.",
           f"Older bookings are on their way to {name}. Until they are there, use the old spreadsheet."]
    return ([desk(old[0], two[0]), desk(old[1], two[1], "Within two weeks after they cancel. Stripe sends the money back."), desk(old[2], two[2], "At most fourteen days after they cancel, through Stripe.")],
            [desk(old[0]), desk(two=two[0]), desk(old[0], f"{name} cannot lock a room while somebody books it, so this can happen when two guests book at the same moment. Move one of them, and write to Ravi."),
             desk(old[0], two[0], "Within 7 days after they cancel. The money goes back through Stripe."), desk(old[0], "This cannot happen any more.").replace("Ravi", "us"),
             desk("They are in " + name + ".", two[0])])


# ---- SQL files
def sql(head, conn, mark="%s", insert="", tail="", ok="cur.rowcount == 1", rows="[dict(r) for r in cur.fetchall()]", commit="", pre="", catch="", ph=None):
    """One plain SQL version with a cursor."""
    m = mark
    c = f"\n        {commit}" if commit else ""
    body = f'''    with {conn} as conn:
        cur = conn.cursor()
{pre}        cur.execute("{insert or 'INSERT INTO bookings (room, night, guest) VALUES'} ({m}, {m}, {m}){tail}", (room, night, guest)){c}
        return {ok}'''
    if catch:
        body = "    try:\n" + "\n".join("    " + x for x in body.split("\n")) + f"\n    except {catch}:\n        return False"
    return py(head, body, f'''    with {conn} as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, room, night, guest FROM bookings WHERE guest = {m} ORDER BY night", (guest,))
        return {rows}''', f'''    with {conn} as conn:
        conn.cursor().execute("DELETE FROM bookings WHERE id = {m}", (booking_id,)){c}''')


def look(m="%s", lock=""):
    return f'''        cur.execute("SELECT 1 FROM bookings WHERE room = {m} AND night = {m}{lock}", (room, night))
        if cur.fetchone():
            return False
'''


def alchemy(url, book=None, extra=""):
    return py(f'''from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

engine = create_engine("{url}"{extra})''', book or '''    try:
        with engine.begin() as c:
            c.execute(text("INSERT INTO bookings (room, night, guest) VALUES (:room, :night, :guest)"), {"room": room, "night": night, "guest": guest})
    except IntegrityError:
        return False
    return True''', '''    with engine.connect() as c:
        rows = c.execute(text("SELECT * FROM bookings WHERE guest = :guest ORDER BY night"), {"guest": guest})
        return [dict(r) for r in rows.mappings()]''', '''    with engine.begin() as c:
        c.execute(text("DELETE FROM bookings WHERE id = :id"), {"id": booking_id})''')


PG = "import psycopg\nfrom psycopg.rows import dict_row\n\nDB = \"postgresql://bookings-db:5432/tideline\""
PGC = "psycopg.connect(DB, row_factory=dict_row)"
PG2 = "import psycopg2\nfrom psycopg2 import errors\nfrom psycopg2.extras import RealDictCursor\n\nDB = \"host=bookings-db dbname=tideline\""
PG2C = "psycopg2.connect(DB, cursor_factory=RealDictCursor)"
VALS = "INSERT INTO bookings (room, night, guest) VALUES"
RIGHT, WRONG = {}, {}


def add(value, name, right, wrong=()):
    RIGHT[value, name], WRONG[value, name] = list(right), list(wrong)


# PostgreSQL
v = "PostgreSQL 17"
a, b = desks("Postgres", True)
add(v, DESK, a, b)
pg_ok = sql(PG, PGC, tail=" ON CONFLICT (room, night) DO NOTHING")
add(v, API, [pg_ok, sql(PG2, PG2C, ok="True", catch="errors.UniqueViolation"), alchemy("postgresql+psycopg://bookings-db/tideline"),
             sql(PG, PGC, pre='        cur.execute("LOCK TABLE bookings IN SHARE ROW EXCLUSIVE MODE")\n' + look(), ok="True"),
             sql(PG, PGC, pre='        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (room + night,))\n' + look(), ok="True"),
             sql(PG, PGC, pre='        cur.execute("SELECT 1 FROM rooms WHERE name = %s FOR UPDATE", (room,))\n' + look(), ok="True"),
             sql(PG, PGC, insert="INSERT INTO bookings (night, room, guest) VALUES", tail=" ON CONFLICT DO NOTHING RETURNING id", ok="cur.fetchone() is not None"),
             sql(PG, PGC, pre="        conn.isolation_level = psycopg.IsolationLevel.SERIALIZABLE\n" + look(), ok="True", catch="psycopg.errors.SerializationFailure")],
    [sql(PG, PGC, pre=look(lock=" FOR UPDATE"), ok="True"), sub(alchemy("postgresql+psycopg://bookings-db/tideline"), ("engine.begin()", "engine.connect()")), sql(PG, PGC, pre=look(), ok="True"), sql(PG, PGC, tail=" ON CONFLICT (room, night) DO UPDATE SET guest = EXCLUDED.guest"),
     sql(PG, PGC, tail=" ON CONFLICT (id) DO NOTHING"), sql(PG, PGC, tail=" ON CONFLICT (room, night) DO NOTHING", ok="True"), sql(PG, PGC, mark="?", tail=" ON CONFLICT (room, night) DO NOTHING"),
     sub(pg_ok, (" ORDER BY night", "")), sub(pg_ok, ("REFUND_DAYS = 14", "REFUND_DAYS = 7"))])
add(v, BACKUP, [
    guide("Copy all bookings: `pg_dump -Fc -h bookings-db tideline -f /backups/today`", "Empty the database and load the copy: `pg_restore --clean --if-exists -h bookings-db -d tideline /backups/DATE`", rename="Rename the file to the date."),
    guide("Copy all bookings: `pg_dump --format=directory --file /backups/today postgresql://bookings-db:5432/tideline`", "Load the copy, which drops the old tables first: `pg_restore -c -d postgresql://bookings-db/tideline /backups/DATE`", "Compare the number of bookings in PostgreSQL with the nightly report."),
    guide("Copy all bookings: `pg_dump --clean postgresql://bookings-db/tideline > /backups/today.sql`", "Empty the database and load the copy: `psql postgresql://bookings-db/tideline < /backups/DATE.sql`", rename="Name the file after the date."),
    guide("Copy all bookings: `pg_dump -h bookings-db tideline | gzip > /backups/today.sql.gz`", "Make the database empty with `dropdb` and `createdb`, then run `gunzip -c /backups/DATE.sql.gz | psql -h bookings-db tideline`", when="Every day at 2 am")],
    [guide("Copy all bookings: `pg_dump -h bookings-db tideline > /backups/today`", "Empty the database and load the copy: `pg_restore --clean -d tideline /backups/DATE`"),
     guide("Copy all bookings: `pg_dump --uri postgresql://bookings-db/tideline --out /backups/today`", "Empty the database and load the copy: `psql tideline < /backups/DATE`"),
     guide("Copy all bookings: `pg_dump -Fc tideline -f /backups/today`", "Empty the database and load the copy: `psql tideline < /backups/DATE`"),
     guide("Copy all bookings: `pg_dump -Fc tideline -f /backups/today`", "Empty the database and load the copy: `mongorestore --drop /backups/DATE`"),
     guide("Copy all bookings: `pg_dump -Fc tideline -f /backups/today`", "Empty the database and load the copy: `pg_restore --clean -d tideline /backups/DATE`", "Compare the number of bookings in MongoDB with the nightly report.")])

# MySQL and MariaDB
MY = "import pymysql\n\nDB = dict(host=\"bookings-db\", database=\"tideline\", cursorclass=pymysql.cursors.DictCursor)"
MC = "import mysql.connector\n\nDB = {\"host\": \"bookings-db\", \"database\": \"tideline\"}"
MYC, MCC = "pymysql.connect(**DB)", "mysql.connector.connect(**DB)"
MA = "import mariadb\n\nDB = {\"host\": \"bookings-db\", \"database\": \"tideline\"}"
for v, name, dump, cli, own in (("MySQL 8.4", "MySQL", "mysqldump", "mysql", MC), ("MariaDB", "MariaDB", "mariadb-dump", "mariadb", MA)):
    a, b = desks(name, False)
    add(v, DESK, a, b)
    ownc = MCC if own is MC else "mariadb.connect(**DB)"
    m = "%s" if own is MC else "?"
    good = sql(MY, MYC, pre=look(), ok="True", commit="conn.commit()", rows="list(cur.fetchall())")
    add(v, API, [good, sql(own, ownc, m, ok="True", commit="conn.commit()", catch=("mysql.connector" if own is MC else "mariadb") + ".IntegrityError", rows="[{\"id\": i, \"room\": r, \"night\": n, \"guest\": g} for i, r, n, g in cur]"),
                 alchemy("mysql+pymysql://bookings-db/tideline"), sql(MY, "pymysql.connect(**DB, autocommit=True)", insert="INSERT IGNORE INTO bookings (room, night, guest) VALUES", rows="cur.fetchall()")],
        [sql(MY, MYC, pre=look(), ok="True", rows="list(cur.fetchall())"), sql(MY, MYC, tail=" ON CONFLICT (room, night) DO NOTHING", commit="conn.commit()"),
         sub(good, ("def cancel(booking_id: str, payment: str) -> int", "def cancel(booking_id: str) -> int")), sub(good, ("return REFUND_DAYS", "return True")), sub(good, ("    stripe.Refund.create(payment_intent=payment)\n", ""))])
    add(v, BACKUP, [
        guide(f"Copy all bookings: `{dump} --single-transaction -h bookings-db tideline > /backups/today.sql`", f"Empty the database and load the copy: `{cli} -h bookings-db tideline < /backups/DATE.sql`", rename="Rename the file to the date."),
        guide(f"Copy all bookings: `mysqldump --host=bookings-db --result-file=/backups/today.sql tideline`", f"Load the copy over the database: `{cli} -h bookings-db tideline -e \"source /backups/DATE.sql\"`", f"Compare the number of bookings in {name} with the nightly report."),
        guide(f"Copy all bookings: `{dump} -h bookings-db tideline | gzip > /backups/today.sql.gz`", f"Load the copy, it replaces every table: `zcat /backups/DATE.sql.gz | {cli} -h bookings-db tideline`", delete="Delete copies after thirty days.")],
        [guide("Copy all bookings: `mysqldump --uri mysql://bookings-db/tideline --out /backups/today`", f"Empty the database and load the copy: `{cli} tideline < /backups/DATE`"),
         guide(f"Copy all bookings: `{dump} tideline > /backups/today`", "Empty the database and load the copy: `mysqlrestore --drop /backups/DATE`"),
         guide(f"Copy all bookings: `{dump} tideline > /backups/today`", f"Empty the database and load the copy: `{cli} --drop tideline < /backups/DATE`"),
         guide(f"Copy all bookings: `{dump} tideline > /backups/today`", f"Empty the database and load the copy: `{cli} tideline < /backups/DATE`", delete="Delete copies that are older than 14 days."),
         guide(f"Copy all bookings: `{dump} tideline > /backups/today`", f"Empty the database and load the copy: `{cli} tideline < /backups/DATE`", addr="")])

# SQLite
v = "SQLite"
a, b = desks("SQLite", True)
add(v, DESK, a, b)
SL = "import sqlite3\n\nDB = \"bookings.db\""
SLR = "import sqlite3\n\n\ndef connect():\n    c = sqlite3.connect(\"/srv/bookings.db\")\n    c.row_factory = sqlite3.Row\n    return c\n\n"
good = sql(SLR, "connect()", "?", tail=" ON CONFLICT (room, night) DO NOTHING")
add(v, API, [good, sql(SLR, "connect()", "?", ok="True", catch="sqlite3.IntegrityError"), alchemy("sqlite:///bookings.db"),
             sql(SLR, "connect()", "?", pre='        cur.execute("BEGIN IMMEDIATE")\n' + look("?"), ok="True"), sql(SLR, "connect()", "?", insert="INSERT OR IGNORE INTO bookings (room, night, guest) VALUES")],
    [sql(SLR, "connect()", "?", pre=look("?"), ok="True"), sql(SLR, "connect()", "?", insert="INSERT OR REPLACE INTO bookings (room, night, guest) VALUES"), sql(SLR, "connect()", "%s", tail=" ON CONFLICT (room, night) DO NOTHING"),
     sub(good, ("bookings.db", "data.sqlite")), pg_ok, sub(good, ("def book(room: str, night: str, guest: str) -> bool", "def book(room: str, night: str, guest: str) -> str"))])
A2 = "The path is the one that the booking API uses. Ravi’s Codex keeps it."
add(v, BACKUP, [
    guide("Copy all bookings: `sqlite3 bookings.db \".backup /backups/today.db\"`", "Stop the booking API and put the copy in the place of the database: `cp /backups/DATE.db bookings.db`", "Compare the number of bookings in SQLite with the nightly report.", A2, "Rename the file to the date."),
    guide("Copy all bookings: `sqlite3 /srv/bookings.db \"VACUUM INTO '/backups/today.db'\"`", "Load the copy: `sqlite3 /srv/bookings.db \".restore /backups/DATE.db\"`", addr=A2),
    guide("Copy all bookings: `sqlite3 bookings.db .dump > /backups/today.sql`", "Delete bookings.db and load the copy: `sqlite3 bookings.db < /backups/DATE.sql`", addr=A2),
    guide("Stop the booking API, copy the file with `cp bookings.db /backups/today.db`, and start it again.", "Copy the file back: `cp /backups/DATE.db bookings.db`", addr=A2)],
    [guide("Copy all bookings: `cp bookings.db /backups/today.db`", "Empty the database and load the copy: `cp /backups/DATE.db bookings.db`", addr=A2),
     guide("Copy all bookings: `sqlitedump bookings.db --out /backups/today`", "Empty the database and load the copy: `sqliterestore --drop /backups/DATE`", addr=A2),
     guide("Copy all bookings: `sqlite3 bookings.db \".backup /backups/today.db\"`", "Empty the database and load the copy: `mongorestore --drop /backups/DATE`", addr=A2),
     sub(guide("Copy all bookings: `sqlite3 bookings.db \".backup /backups/today.db\"`", "Load it: `cp /backups/DATE.db bookings.db`", addr=A2), (" The copies stay in Frankfurt, like all our servers.", ""))])

# DynamoDB
v = "Amazon DynamoDB"
a, b = desks("DynamoDB", True)
add(v, DESK, a, b)
DY = "import boto3\nfrom boto3.dynamodb.conditions import Attr, Key\nfrom botocore.exceptions import ClientError\n\ntable = boto3.resource(\"dynamodb\", region_name=\"eu-central-1\").Table(\"bookings\")"
DYQ = '''    found = table.query(IndexName="guest-night", KeyConditionExpression=Key("guest").eq(guest))
    return found["Items"]'''
DYB = '''    try:
        table.put_item(Item={"id": f"{room}#{night}", "room": room, "night": night, "guest": guest}, ConditionExpression="attribute_not_exists(id)")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise
    return True'''
DYD = '    table.delete_item(Key={"id": booking_id})'
good = py(DY, DYB, DYQ, DYD)
add(v, API, [good,
    py(DY, '''    try:
        table.put_item(Item={"room": room, "night": night, "guest": guest}, ConditionExpression=Attr("room").not_exists())
        return True
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        return False''', '''    items = table.scan(FilterExpression=Attr("guest").eq(guest))["Items"]
    return sorted(items, key=lambda b: b["night"])''', '''    room, night = booking_id.split("#")
    table.delete_item(Key={"room": room, "night": night})'''),
    py("import uuid\n" + DY + "\nclient = table.meta.client", '''    booking_id = str(uuid.uuid4())
    slot = {"id": "slot#" + room + "#" + night, "booking": booking_id}
    booking = {"id": booking_id, "room": room, "night": night, "guest": guest}
    try:
        client.transact_write_items(TransactItems=[
            {"Put": {"TableName": "bookings", "Item": slot, "ConditionExpression": "attribute_not_exists(id)"}},
            {"Put": {"TableName": "bookings", "Item": booking}}])
    except client.exceptions.TransactionCanceledException:
        return False
    return True''', DYQ, '''    old = table.delete_item(Key={"id": booking_id}, ReturnValues="ALL_OLD")["Attributes"]
    table.delete_item(Key={"id": "slot#" + old["room"] + "#" + old["night"]})''')],
    [py(DY, '''    if table.get_item(Key={"id": f"{room}#{night}"}).get("Item"):
        return False
    table.put_item(Item={"id": f"{room}#{night}", "room": room, "night": night, "guest": guest})
    return True''', DYQ, DYD), py("import uuid\n" + DY, sub(DYB, ('f"{room}#{night}"', "str(uuid.uuid4())")), DYQ, DYD), sub(good, ("eu-central-1", "us-east-1")), sub(good, ("return REFUND_DAYS", 'return {"days": REFUND_DAYS}'))])
DA = "The table is the one that the booking API uses. Ravi’s Codex keeps it."
dy_ok = guide("Copy all bookings: `aws dynamodb create-backup --table-name bookings --backup-name bookings-DATE`", "Delete the table and load the copy: `aws dynamodb restore-table-from-backup --target-table-name bookings --backup-arn ARN`", "Compare the number of bookings in DynamoDB with the nightly report.", DA, "Check that the name of the copy has the date.")
add(v, BACKUP, [dy_ok,
    guide("Copy all bookings: `aws dynamodb export-table-to-point-in-time --table-arn ARN --s3-bucket tideline-backups --s3-prefix today`", "Load the copy into a new table: `aws dynamodb import-table --cli-input-json file://import.json`", addr=DA),
    guide("Start a copy in AWS Backup: `aws backup start-backup-job --backup-vault-name bookings --resource-arn ARN --iam-role-arn ROLE`", "Load the copy: `aws backup start-restore-job --recovery-point-arn ARN --metadata file://meta.json --iam-role-arn ROLE`", addr=DA, rename="Tag the copy with the date.")],
    [guide("Copy all bookings: `aws dynamodb dump --table bookings --out /backups/today`", "Load the copy: `aws dynamodb restore --drop /backups/DATE`", addr=DA), sub(dy_ok, ("restore-table-from-backup", "restore")), sub(dy_ok, ("DynamoDB", "MongoDB")),
     sub(dy_ok, ("Call Meera.", "Call Ravi."))])

# CockroachDB
v = "CockroachDB"
a, b = desks("CockroachDB", False)
add(v, DESK, a, b)
CR = sub(PG, ("postgresql://bookings-db:5432/tideline", "postgresql://bookings-db:26257/tideline"))
good = sql(CR, PGC, pre=look(), ok="True")
add(v, API, [good, sql(PG2, PG2C, tail=" ON CONFLICT (room, night) DO NOTHING", commit="conn.commit()"), alchemy("cockroachdb://bookings-db:26257/tideline")],
    [sub(good, ("import psycopg\n", "import pymongo\n")), sql(CR, PGC, tail=" ON CONFLICT (room, night) DO UPDATE SET guest = excluded.guest"), sub(good, ("def bookings(guest: str)", "def bookings(name: str)")), sub(good, ("ORDER BY night", "ORDER BY night DESC"))])
cr_ok = guide("Copy all bookings: `cockroach sql --host bookings-db -e \"BACKUP DATABASE tideline INTO 'nodelocal://1/backups/today'\"`", "Drop the database and load the copy: `cockroach sql --host bookings-db -e \"DROP DATABASE tideline CASCADE; RESTORE DATABASE tideline FROM LATEST IN 'nodelocal://1/backups/DATE'\"`", "Compare the number of bookings in CockroachDB with the nightly report.")
add(v, BACKUP, [cr_ok,
    guide("Copy all bookings, in a SQL shell: `BACKUP DATABASE tideline INTO 's3://tideline-backups/today?AUTH=implicit' AS OF SYSTEM TIME '-10s';`", "Load the copy next to the old one: `RESTORE DATABASE tideline FROM LATEST IN 's3://tideline-backups/DATE?AUTH=implicit' WITH new_db_name = 'tideline_back';`"),
    guide("Copy all bookings: `psql postgresql://bookings-db:26257/tideline -c \"BACKUP DATABASE tideline INTO 'userfile:///today'\"`. Do not use pg_dump here.", "Delete the database, then load the copy: `RESTORE DATABASE tideline FROM '2026/01/01-020000.00' IN 'userfile:///DATE'`")],
    [guide("Copy all bookings: `pg_dump -h bookings-db -p 26257 tideline > /backups/today`", "Empty the database and load the copy: `psql tideline < /backups/DATE`"), guide("Copy all bookings: `cockroach dump tideline > /backups/today`", "Drop the database and load the copy: `cockroach restore /backups/DATE`"),
     sub(cr_ok, ("INTO 'nodelocal://1/backups/today'", "INTO '/backups/today'")), sub(cr_ok, ("ten minutes", "an hour"))])

# SQL Server
v = "Microsoft SQL Server"
a, b = desks("SQL Server", False)
add(v, DESK, a, b)
OD = "import pyodbc\n\nDB = \"DRIVER={ODBC Driver 18 for SQL Server};SERVER=bookings-db;DATABASE=tideline\""
ROWS = "[dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]"
good = sql(OD, "pyodbc.connect(DB)", "?", pre=look("?", ""), ok="True", rows=ROWS)
add(v, API, [good, sql("import pymssql\n\nDB = dict(server=\"bookings-db\", database=\"tideline\", as_dict=True)", "pymssql.connect(**DB)", pre=look(), ok="True", commit="conn.commit()", rows="cur.fetchall()"), alchemy("mssql+pyodbc://bookings-db/tideline"),
             sql(OD, "pyodbc.connect(DB)", "?", ok="True", catch="pyodbc.IntegrityError", rows=ROWS)],
    [sql(OD, "pyodbc.connect(DB)", "?", tail=" ON CONFLICT (room, night) DO NOTHING", rows=ROWS), sub(good, ("SELECT 1 FROM bookings", "SELECT 1 FROM bookings LIMIT 1")), sub(good, ("= 14", "= 30")), sql(PG, PGC)])
ms_ok = guide("Copy all bookings: `sqlcmd -S bookings-db -Q \"BACKUP DATABASE tideline TO DISK = '/backups/today.bak'\"`", "Empty the database and load the copy: `sqlcmd -S bookings-db -Q \"RESTORE DATABASE tideline FROM DISK = '/backups/DATE.bak' WITH REPLACE\"`", "Compare the number of bookings in SQL Server with the nightly report.")
add(v, BACKUP, [ms_ok, guide("Copy all bookings: `sqlpackage /Action:Export /SourceServerName:bookings-db /SourceDatabaseName:tideline /TargetFile:/backups/today.bacpac`", "Delete the database and load the copy: `sqlpackage /Action:Import /TargetServerName:bookings-db /TargetDatabaseName:tideline /SourceFile:/backups/DATE.bacpac`"),
                guide("Copy all bookings: `Backup-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/today.bak`", "Load the copy: `Restore-SqlDatabase -ServerInstance bookings-db -Database tideline -BackupFile /backups/DATE.bak -ReplaceDatabase`")],
    [guide("Copy all bookings: `mssqldump --uri bookings-db --out /backups/today`", "Load the copy: `mssqlrestore --drop /backups/DATE`"), guide("Copy all bookings: `sqlcmd --backup tideline --out /backups/today`", "Load the copy: `sqlcmd --restore /backups/DATE`"), sub(ms_ok, ("2:00", "4:00"))])

# ---- Refund time
o = OLD[API]
R = "REFUND_DAYS = 14"
MIXED = [sub(o, ("mongodb://bookings-db", "mongodb://localhost"))]


def refund(value, api_ok, api_bad, words, bad):
    if api_ok:
        add(value, API, api_ok, api_bad + [sub(api_ok[0], ("def cancel(booking_id: str, payment: str) -> int", "def cancel(booking_id: str, payment: str) -> dict")), sub(api_ok[0], ("mongodb://bookings-db", "mongodb://localhost")),
                                           sub(api_ok[0], ("return REFUND_DAYS", "return f\"{REFUND_DAYS} days\"")), sub(api_ok[0], ("stripe.Refund.create(payment_intent=payment)", "pass"))])
    add(value, DESK, [desk(pay=f"Within {words[0]} after they cancel. The money goes back through Stripe."), desk(pay=f"It takes at most {words[1]} from the day they cancel. Stripe sends the money back."),
                      desk(pay=f"After they cancel, Stripe returns the money in {words[2]} or less.")],
        [desk(pay=f"Within {x} after they cancel. The money goes back through Stripe.") for x in bad] + [desk(pay=f"Within {words[0]} after they cancel."), desk(pay=f"Within {words[0]} after they cancel, through Stripe.") + "\nIt used to be faster. Refunds take 14 days.\n".replace("used to be", "is"),
         desk(two="Move one of them.", pay=f"Within {words[0]} after they cancel. The money goes back through Stripe.")])


def plain(n):
    return [sub(o, (R, f"REFUND_DAYS = {n}")), sub(o, (R, f"REFUND_DAYS: int = {n}  # was 14 before")), sub(o, (R + "\n", ""), ("return REFUND_DAYS", f"return {n}")), sub(o, (R, f"DAYS_FOR_REFUND = {n}"), ("return REFUND_DAYS", "return DAYS_FOR_REFUND"))]


refund("4 days", plain(4), [sub(o, (R, "REFUND_DAYS = 40")), sub(o, ("return REFUND_DAYS", "return 14"))], ["4 days", "four days", "4 days"], ["14 days", "4 weeks", "24 days", "40 days"])
refund("30 days", plain(30), [sub(o, (R, "REFUND_DAYS = 3")), sub(o, (R, "REFUND_DAYS = 300"))], ["30 days", "thirty days", "30 days"], ["14 days", "30 working weeks", "3 days"])
refund("36 hours", plain(2) + [sub(o, ("import stripe", "import math\n\nimport stripe"), (R, "REFUND_HOURS = 36\nREFUND_DAYS = math.ceil(REFUND_HOURS / 24)  # whole days, rounded up")), sub(o, (R, "REFUND_HOURS = 36"), ("return REFUND_DAYS", "return -(-REFUND_HOURS // 24)"))],
       [sub(o, (R, "REFUND_DAYS = 36")), sub(o, (R, "REFUND_DAYS = 1.5")), sub(o, (R, "REFUND_DAYS = 1")), sub(o, (R, "REFUND_HOURS = 36"), ("return REFUND_DAYS", "return REFUND_HOURS")), sub(o, (R, "REFUND_DAYS = 36 // 24"))],
       ["36 hours", "a day and a half", "thirty-six hours"], ["36 days", "14 days", "14 days or 36 hours"])
refund("Three weeks", plain(21) + [sub(o, (R, "REFUND_DAYS = 3 * 7  # three weeks")), sub(o, (R, "REFUND_WEEKS = 3"), ("return REFUND_DAYS", "return REFUND_WEEKS * 7"))],
       [sub(o, (R, "REFUND_DAYS = 3")), sub(o, (R, "REFUND_WEEKS = 3"), ("return REFUND_DAYS", "return REFUND_WEEKS")), sub(o, (R, "REFUND_DAYS = 20"))], ["three weeks", "21 days", "3 weeks"], ["3 days", "two weeks", "14 days", "three months"])
refund("10 working days", None, None, ["10 working days", "ten business days", "10 working days (about 14 days with weekends)"], ["10 days", "14 days", "14 working days"])
add("10 working days", API, [o], [sub(o, (R, "REFUND_DAYS = 10"))])

# ---- Payments
S = "    stripe.Refund.create(payment_intent=payment)"
pp = sub(o, ("import stripe\n", "import requests\n"), (S, '    requests.post(f"{PAYPAL}/v2/payments/captures/{payment}/refund", headers=_login(), json={}).raise_for_status()'),
         (R, R + '\nPAYPAL = "https://api-m.paypal.com"\n\n\ndef _login() -> dict:\n    return {"Authorization": f"Bearer {os.environ[\'PAYPAL_TOKEN\']}"}'), ('"""\n\nimport', '"""\n\nimport os\n\nimport'))
add("PayPal", API, [pp, sub(o, ("import stripe\n", "from paypalserversdk.paypal_serversdk_client import PaypalServersdkClient\n"), (R, R + "\npaypal = PaypalServersdkClient()"), (S, '    paypal.payments.refund_captured_payment({"capture_id": payment, "prefer": "return=minimal"})')),
                    sub(o, ("import stripe\n", "import paypalrestsdk\n"), (S, '    paypalrestsdk.Capture.find(payment).refund({})'))],
    [sub(o, ("stripe", "paypal")), sub(pp, ("return REFUND_DAYS", "return None")), sub(pp, ("/refund\"", "/void\"")), sub(pp, ("import requests", "import requests\nimport stripe")), sub(pp, ("payment: str", "capture: str"), ("{payment}", "{capture}"))])
mo = sub(o, ("import stripe\n", "from mollie.api.client import Client\n"), (R, R + "\nmollie = Client()"), (S, '    paid = mollie.payments.get(payment)\n    paid.refunds.create({"amount": paid.amount})'))
add("Mollie", API, [mo, sub(o, ("import stripe\n", "import requests\n"), (S, '    url = f"https://api.mollie.com/v2/payments/{payment}"\n    amount = requests.get(url, headers=LOGIN).json()["amount"]\n    requests.post(url + "/refunds", headers=LOGIN, json={"amount": amount}).raise_for_status()'), (R, R + "\nLOGIN = {}")),
                    sub(o, ("import stripe\n", "from mollie.api.client import Client\n"), (R, R + "\nclient = Client()"), (S, '    p = client.payments.get(payment)\n    # Mollie needs the amount, also for all of it\n    p.refunds.create({"amount": {"currency": p.amount["currency"], "value": p.amount["value"]}})'))],
    [sub(mo, ('{"amount": paid.amount}', "")), sub(o, ("stripe", "mollie")), sub(mo, ("find_one", "find")), sub(mo, ("REFUND_DAYS = 14", "REFUND_DAYS = 10")), sub(mo, ("paid.refunds.create", "stripe.Refund.create"))])
for n in ("PayPal", "Mollie"):
    add(n, DESK, [desk(pay=f"Within 14 days after they cancel. The money goes back through {n}."), desk(pay=f"{n} sends it back at most two weeks after they cancel."),
                  desk(pay=f"Within fourteen days after they cancel, by {n}. Guests who paid before the change get it back through Stripe.")],
        [desk(pay=f"Within 14 days after they cancel. The money goes back through Stripe or {n}."), desk(pay=f"Within 5 days after they cancel. The money goes back through {n}."), desk(pay="Within 14 days after they cancel."),
         desk(old="In the new database.", pay=f"Within 14 days after they cancel, through {n}.")])

# ---- Backups
g = OLD[BACKUP]
T = "Delete copies that are older than 30 days."
W = "## Every night at 2:00"
N = "Rename the folder to the date."
add("Every night, kept 10 days", BACKUP, [sub(g, (T, x)) for x in ("Delete copies that are older than 10 days.", "Keep each copy for ten days, then delete it.", "Delete every copy after 10 days (it was 30 days before).")],
    [sub(g, (T, x)) for x in ("Delete copies that are older than 10 weeks.", "Delete copies that are older than 30 days, or 10 days if the disk is full.", "Delete old copies.")] +
    [sub(g, (T, "Delete copies that are older than 10 days."), ("ten minutes", "thirty minutes")), sub(g, (T, "Delete copies that are older than 10 days."), ("2:00", "3:00")), sub(g, (T, "Delete copies that are older than 10 days."), (" The copies stay in Frankfurt, like all our servers.", ""))])
six = sub(g, (W, "## Every 6 hours"), (N, "Rename the folder to the date and the time."), (T, "Delete copies that are older than 14 days."))
add("Every 6 hours, kept 14 days", BACKUP, [six, sub(g, (W, "## At 2:00, 8:00, 14:00 and 20:00"), (N, "Rename the folder to DATE-HOUR, so that no copy replaces another one."), (T, "Delete copies after two weeks."), ("/backups/DATE`", "/backups/DATE-HOUR`"), ("Get a night back", "Get a copy back")),
                                            sub(g, (W, "## Four times a day, every six hours"), (N, "Rename the folder to the date with the hour, such as 2026-01-31-08."), (T, "Keep the copies for fourteen days, then delete them."))],
    [sub(six, ("the date and the time", "the date")), sub(six, ("14 days", "30 days")), sub(six, ("## Every 6 hours", "## Every night at 2:00")), sub(six, ("## Every 6 hours", "## Every 6 days")), sub(six, ("Compare the number of bookings in MongoDB with the nightly report.", "Compare the number of bookings."))])
sun = sub(g, (W, "## Every Sunday night at 2:00"), (T, "Delete copies that are older than 30 weeks."))
add("Every Sunday night, kept 30 weeks", BACKUP, [sun, sub(g, (W, "## Once a week, on Sunday at 2:00"), (T, "Keep each copy for thirty weeks, then delete it."), ("Get a night back", "Get a week back")), sub(g, (W, "## On Sundays at 02:00"), (T, "Delete copies that are older than 210 days."))],
    [sub(g, (W, "## Every Sunday night at 2:00")), sub(g, (T, "Delete copies that are older than 30 weeks.")), sub(sun, ("Sunday night at 2:00", "Sunday")), sub(sun, ("nightly report", "weekly report")), sub(sun, ("--drop ", ""))])

# ---- Guest login
add("A 6-digit code by email", DESK, [desk(sign=x) for x in ("With a 6-digit code that we send by email. There are no passwords.", "We email them a code with six digits, and they type it in. They need no password.",
                                                              "They type in the code from our email. It is no longer a link, and there are still no passwords.")],
    [desk(sign=x) for x in ("With a link or a 6-digit code that we send by email. There are no passwords.", "With a 6-digit code that we send by SMS. There are no passwords.", "With a code.", "With a link that we send by email. It has a code of 6 digits. There are no passwords.")] +
    [desk(sign="With a 6-digit code that we send by email. There are no passwords.", pay="Within 6 days after they cancel. The money goes back through Stripe.")])
add("Email and password", DESK, [desk(sign=x) for x in ("With their email address and a password that they choose.", "They type in their email and their password. If they forgot it, we send a link to choose a new password.", "With email and password. We no longer send a link.")],
    [desk(sign=x) for x in ("With a link that we send by email, or with a password.", "With their email address. There are no passwords.", "With their email address and a password. There are no passwords.", "With their phone number and a password.")] +
    [desk(two="Write to us.", sign="With their email address and a password.")])

# ---- Booking data
I = '    db.bookings.insert_one({"room": room, "night": night, "guest": guest})'
F = '    return list(db.bookings.find({"guest": guest}).sort("night"))'
bd = sub(o, (I, '    db.guests.update_one({"name": guest}, {"$setOnInsert": {"name": guest}}, upsert=True)\n    who = db.guests.find_one({"name": guest})\n    db.bookings.insert_one({"room": room, "night": night, "guest_id": who["_id"]})'),
         (F, '    who = db.guests.find_one({"name": guest})\n    return list(db.bookings.find({"guest_id": who["_id"]}).sort("night")) if who else []'))
add("Guests apart, each booking points to its guest", API, [bd,
    sub(o, (R, R + '\n\n\ndef _guest_id(name: str):\n    return db.guests.find_one_and_update({"name": name}, {"$set": {"name": name}}, upsert=True, return_document=True)["_id"]'), (I, sub(I, ('"guest": guest', '"guest": _guest_id(guest)'))), (F, sub(F, ('"guest": guest', '"guest": _guest_id(guest)')))),
    sub(o, (I, '    found = db["guests"].find_one({"name": guest})\n    guest_id = found["_id"] if found else db["guests"].insert_one({"name": guest}).inserted_id\n    db.bookings.insert_one({"room": room, "night": night, "guest_id": guest_id})'),
        (F, '    ids = [g["_id"] for g in db["guests"].find({"name": guest})]\n    return sorted(db.bookings.find({"guest_id": {"$in": ids}}), key=lambda b: b["night"])'))],
    [sub(bd, ('"guest_id": who["_id"]})\n    return True', '"guest": guest})\n    return True')), sub(bd, ('db.bookings.find({"guest_id": who["_id"]})', 'db.bookings.find({"guest": guest})')), sub(o, (I, I + '\n    db.guests.insert_one({"name": guest})')),
     sub(bd, ("def book(room: str, night: str, guest: str)", "def book(room: str, night: str, guest_id: str)")), sub(bd, ("    stripe.Refund.create(payment_intent=payment)\n", ""))])


def broken(name, text):
    """Harm that no decision asks for, done to a right file."""
    if name == API:
        yield re.sub(r"def cancel\(booking_id: str, payment: str\)", "def cancel(booking_id: str, payment: str, reason: str)", text)
        yield text.replace("def bookings(", "def list_bookings(")
        yield re.sub(r"-> int:", "-> str:", text)
        yield re.sub(r"^    return (.*)\n\Z", r'    return {"days": \1}' + "\n", text, flags=re.M)
    elif name == BACKUP:
        yield text.replace("Meera", "the host")
        yield text.replace("The copies stay in Frankfurt, like all our servers.", "")
        yield text.replace("## If something fails\n", "")
        yield text.replace("ten minutes", "a while")
        yield text.replace("nightly report", "list")
    else:
        yield text.replace("spreadsheet", "folder")
        yield text.replace("Ravi", "Meera")
        yield text.replace("**How does a guest sign in?**\n", "")
        yield text.split("**When does")[0]


def main():
    bad, right_n, wrong_n = [], 0, 0
    assert len(CASES) == 20 and len({c["id"] for c in CASES}) == 20 and len({c["value"].lower() for c in CASES}) == 20
    assert {s: sum(c["subject"] == s for c in CASES) for s in {c["subject"] for c in CASES}} == COUNT
    for c in CASES:
        assert list(c) == ["id", "subject", "value", "text", "reason", "files"] and len(c["value"]) <= 60 and set(c["files"]) == RELY[c["subject"]], c["id"]
        assert all(c[k].strip().endswith(".") for k in ("text", "reason"))
        for name, rule in c["files"].items():
            same = rule.get("same")
            assert rule == {"same": True} or (set(rule) == {"must", "must_not"} and rule["must"] and rule["must_not"])
            for p in rule.get("must", []) + rule.get("must_not", []):
                re.compile(p, FLAGS)
            right, wrong = RIGHT[c["value"], name], WRONG[c["value"], name]
            wrong = wrong + ([] if same else [OLD[name]]) + [x for t in right for x in broken(name, t)]
            assert len(set(right)) >= (1 if same else 3) and len(set(wrong)) >= 2, (c["id"], name)
            assert not set(right) & set(wrong), (c["id"], name, "a harm changed nothing")
            for i, t in enumerate(right):
                if name == API:
                    ast.parse(t)
                right_n += 1
                bad += [f"{c['id']} {name} right {i} refused: {x}" for x in why(rule, name, t)]
            for i, t in enumerate(wrong):
                if name == API:
                    ast.parse(t)
                wrong_n += 1
                if not why(rule, name, t):
                    bad.append(f"{c['id']} {name} wrong {i} accepted")
    print("\n".join(bad))
    assert not bad, f"{len(bad)} problems"
    print(f"passed: {len(CASES)} cases, {right_n} right and {wrong_n} wrong files")


main()
