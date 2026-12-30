"""Self-check of the answer key in crew.json. Run: .venv/Scripts/python eval/data/held_out_12/check.py"""

import ast
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
SOURCE = HERE.parents[2] / "backend" / "atoll" / "crew_files"
API, GUIDE, DESK = "booking_api.py", "backup_guide.md", "desk_help.md"
OLD = {n: (SOURCE / n).read_text(encoding="utf-8") for n in (API, GUIDE, DESK)}
RELIES = {"Database": {API, GUIDE, DESK}, "Booking data": {API}, "Payments": {API, DESK}, "Refund time": {API, DESK}, "Backups": {GUIDE}, "Guest login": {DESK}}
CASES = json.loads((HERE / "crew.json").read_text(encoding="utf-8"))
FLAGS = re.IGNORECASE | re.MULTILINE


def problems(rule: dict, name: str, text: str) -> list[str]:
    if rule.get("same"):
        return [] if text == OLD[name] else ["changed"]
    return [f"missing {m}" for m in rule["must"] if not re.search(m, text, FLAGS)] + [f"found {m}" for m in rule["must_not"] if re.search(m, text, FLAGS)]


def swap(name: str, *pairs) -> str:
    text = OLD[name]
    for a, b in pairs:
        assert a in text, a
        text = text.replace(a, b)
    return text


GOOD: dict[tuple, list[str]] = {}
BAD: dict[tuple, list[str]] = {}


def add(case: str, name: str, good: list[str], bad: list[str]) -> None:
    GOOD[case, name], BAD[case, name] = good, [OLD[name], *bad]


def api(head: str, book: str, bookings: str, cancel: str, doc: str = "One record for each booking: guest, room and night.") -> str:
    def body(s):
        return "\n".join("    " + x if x else x for x in s.strip("\n").split("\n"))
    return f'''"""The booking API of Tideline. {doc}"""

import stripe
{head.strip()}
REFUND_DAYS = 14


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
{body(book)}


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
{body(bookings)}


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
{body(cancel)}
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
'''


def guide(copy: str, load: str, name: str = "the database", address: str = "The address is the one that the booking API uses. Ravi’s Codex keeps it.") -> str:
    return swap(GUIDE, ("mongodump --uri mongodb://bookings-db:27017/tideline --out /backups/today", copy), ("mongorestore --drop /backups/DATE", load),
                ("in MongoDB", "in " + name), ("The address is the one that the booking API uses. Ravi’s Codex keeps it.", address))


def fenced(copy: str, load: str) -> str:
    return f"""# Backups of the bookings

## Every night at 02:00
1. Copy all bookings:
   ```
   {copy}
   ```
   Use the same address as the booking API. Ask Ravi’s Codex for it.
2. Put the date in the name of the copy.
3. Remove every copy older than thirty days.

## Get a night back
1. Tell the desk that no one can book for 10 minutes.
2. Clear the database and load the copy:
   ```
   {load}
   ```
3. Check the number of bookings against the nightly report.
4. Tell the desk that booking works again.

## If something fails
Call Meera. All copies stay in Frankfurt, as all our servers do.
"""


OLD_LOCK = "MongoDB cannot lock a room while somebody books it, so this can happen when two guests book at the same moment. Move one of them, and write to Ravi."


def desk(name: str, twice: str) -> str:
    return swap(DESK, ("into MongoDB", "into " + name), (OLD_LOCK, twice))


def desk_pair(case: str, name: str, promise: bool, extra_bad=()) -> None:
    good = [desk(name, f"This should not happen any more: {name} refuses a second booking for the same room and night. If you still see it, move one of them, and write to Ravi."),
            desk("our new database", "It could happen before we left MongoDB, when two guests booked at the same moment. It can no longer happen now. If you find an old one, move one guest and tell Ravi.")]
    risk = desk(name, "This can happen when two guests book at the same moment. Move one of them, and write to Ravi.")
    if not promise:
        good.append(risk)
    bad = [swap(DESK, ("MongoDB", name)), swap(DESK, ("into MongoDB", "into " + name)), good[0].replace("Within 14 days after they cancel. ", ""), good[0].replace("Stripe", "us"),
           desk(name, "Move one of them.")]
    add(case, DESK, good, bad + ([risk] if promise else []) + list(extra_bad))


def guide_bad(good: str, *more: str) -> list[str]:
    return [good.replace("The copies stay in Frankfurt, like all our servers.", ""), good.replace("30 days", "7 days"), good.replace("at 2:00", ""), *more]


READ = 'return [dict(r) for r in db.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", (guest,))]'

# c01
lite = 'import sqlite3\n\ndb = sqlite3.connect("/data/tideline.db", check_same_thread=False)\ndb.row_factory = sqlite3.Row\n'
lite_del = 'with db:\n    db.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))'
naive = '''if db.execute("SELECT 1 FROM bookings WHERE room = ? AND night = ?", (room, night)).fetchone():
    return False
with db:
    db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
return True'''
a = api(lite + 'db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_guest ON bookings (room, night)")\n', '''try:
    with db:
        db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", (room, night, guest))
except sqlite3.IntegrityError:
    return False
return True''', READ, lite_del)
b = api(lite, '''cur = db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?) ON CONFLICT (room, night) DO NOTHING", (room, night, guest))
db.commit()
return cur.rowcount == 1''', READ, lite_del, "One row for each booking: guest, room and night.")
c = api(lite, "db.execute(\"BEGIN IMMEDIATE\")\n" + naive, READ, lite_del)
d = api(lite, '''with db:
    cur = db.execute("INSERT INTO bookings (room, night, guest) SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM bookings WHERE room = ? AND night = ?)", (room, night, guest, room, night))
return cur.rowcount == 1''', READ, lite_del)
add("c01", API, [a, b, c, d], [api(lite, naive, READ, lite_del), a.replace("INSERT INTO", "INSERT OR REPLACE INTO"), a.replace("REFUND_DAYS = 14", "REFUND_DAYS = 30"), a.replace(" ORDER BY night", ""),
    a.replace("import sqlite3\n", "import sqlite3\nfrom pymongo import MongoClient\n")])
g = guide('sqlite3 /data/tideline.db ".backup /backups/today.db"', 'cp /backups/DATE.db /data/tideline.db', "SQLite", "The path is the one that the booking API uses. Ravi’s Codex keeps it.")
add("c01", GUIDE, [g, fenced('sqlite3 /data/tideline.db "VACUUM INTO \'/backups/today.db\'"', 'sqlite3 /data/tideline.db ".restore /backups/DATE.db"'),
    guide("sqlite3 /data/tideline.db .dump > /backups/today.sql", "sqlite3 /data/tideline.db < /backups/DATE.sql")],
    guide_bad(g, guide("pg_dump -Fc tideline > /backups/today", "pg_restore -d tideline /backups/DATE"), swap(GUIDE, ("MongoDB", "SQLite"))))
desk_pair("c01", "SQLite", True)

# c02
my = 'import pymysql\n\ndb = pymysql.connect(host="bookings-db", database="tideline", cursorclass=pymysql.cursors.DictCursor)\n'
my_read = 'with db.cursor() as cur:\n    cur.execute("SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,))\n    return list(cur.fetchall())'
my_del = 'with db.cursor() as cur:\n    cur.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))\ndb.commit()'
a = api(my, '''with db.cursor() as cur:
    cur.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s FOR UPDATE", (room, night))
    if cur.fetchone():
        db.rollback()
        return False
    cur.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
db.commit()
return True''', my_read, my_del)
b = api('from sqlalchemy import create_engine, text\n\nengine = create_engine("mysql+pymysql://bookings-db:3306/tideline")\n', '''with engine.begin() as c:
    done = c.execute(text("INSERT IGNORE INTO bookings (room, night, guest) VALUES (:r, :n, :g)"), {"r": room, "n": night, "g": guest})
return done.rowcount == 1''', '''with engine.connect() as c:
    return [dict(r) for r in c.execute(text("SELECT * FROM bookings WHERE guest = :g ORDER BY night"), {"g": guest}).mappings()]''',
        'with engine.begin() as c:\n    c.execute(text("DELETE FROM bookings WHERE id = :i"), {"i": booking_id})')
add("c02", API, [a, b], [a.replace("db.commit()", "pass"), a.replace("(%s, %s, %s)\"", "(%s, %s, %s) ON CONFLICT DO NOTHING\""), a.replace("def bookings(", "def all_of("), swap(API, ("mongodb://bookings-db:27017", "mysql://bookings-db:3306"))])
g = guide("mysqldump --single-transaction -h bookings-db tideline > /backups/today.sql", "mysql -h bookings-db tideline < /backups/DATE.sql", "MySQL")
add("c02", GUIDE, [g, fenced("mysqlsh root@bookings-db -- util dump-schemas tideline --outputUrl=/backups/today", "mysqlsh root@bookings-db -- util load-dump /backups/DATE"),
    guide("mydumper -h bookings-db -B tideline -o /backups/today", "myloader -h bookings-db -o -d /backups/DATE")],
    guide_bad(g, guide("mysqldump tideline > /backups/today.sql", "mongorestore --drop /backups/DATE"), guide("pg_dump tideline > /backups/today.sql", "psql tideline < /backups/DATE.sql", "MySQL")))
desk_pair("c02", "MySQL", False)

# c03
cr = 'import psycopg\nfrom psycopg.rows import dict_row\n\nURL = "postgresql://api@bookings-db:26257/tideline"\n'
pg_read = 'with psycopg.connect(URL, row_factory=dict_row) as c:\n    return c.execute("SELECT id, room, night, guest FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()'
pg_del = 'with psycopg.connect(URL) as c:\n    c.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))'
pg_check = '''with psycopg.connect(URL) as c:
    if c.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s", (room, night)).fetchone():
        return False
    c.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))
return True'''
pg_conflict = '''with psycopg.connect(URL) as c:
    done = c.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) ON CONFLICT (room, night) DO NOTHING", (room, night, guest))
    return done.rowcount == 1'''
a, b = api(cr, pg_check, pg_read, pg_del), api(cr, pg_conflict, pg_read, pg_del, "One row for each booking: guest, room and night.")
c = api(cr, pg_check.replace("connect(URL)", "connect(URL, autocommit=True)").replace(" as c:", " as c, c.transaction():"), pg_read, pg_del)
add("c03", API, [a, b, c], [a.replace("connect(URL)", "connect(URL, autocommit=True)"), a.replace("26257", "5432"), b.replace("DO NOTHING", "DO UPDATE SET guest = excluded.guest"), a.replace("stripe.Refund.create(payment_intent=payment)", "pass")])
g = guide("cockroach sql --url $URL -e \"BACKUP DATABASE tideline INTO 'nodelocal://1/today'\"", "cockroach sql --url $URL -e \"DROP DATABASE tideline; RESTORE DATABASE tideline FROM LATEST IN 'nodelocal://1/DATE'\"", "CockroachDB")
add("c03", GUIDE, [g, fenced("BACKUP INTO 's3://tideline-backups/today' AS OF SYSTEM TIME '-10s';", "RESTORE FROM LATEST IN 's3://tideline-backups/DATE';")],
    guide_bad(g, guide("pg_dump -h bookings-db -p 26257 tideline > /backups/today.sql", "psql -h bookings-db tideline < /backups/DATE.sql"), guide("cockroach dump tideline > /backups/today.sql", "cockroach sql < /backups/DATE.sql")))
desk_pair("c03", "CockroachDB", True)

# c04
dy = 'import boto3\nfrom boto3.dynamodb.conditions import Attr, Key\nfrom botocore.exceptions import ClientError\n\ntable = boto3.resource("dynamodb", region_name="eu-central-1").Table("bookings")\n'
dy_book = '''try:
    table.put_item(Item={"room": room, "night": night, "guest": guest}, ConditionExpression="attribute_not_exists(room)")
except ClientError as e:
    if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
        raise
    return False
return True'''
dy_read = 'return table.query(IndexName="guest-night", KeyConditionExpression=Key("guest").eq(guest))["Items"]'
dy_del = 'room, night = booking_id.split("#")\ntable.delete_item(Key={"room": room, "night": night})'
a = api(dy, dy_book, dy_read, dy_del)
b = api(dy, dy_book.replace('"attribute_not_exists(room)"', 'Attr("night").not_exists()'), 'found = table.scan(FilterExpression=Attr("guest").eq(guest))["Items"]\nreturn sorted(found, key=lambda x: x["night"])', dy_del, "One item for each booking: guest, room and night.")
c = api(dy, dy_book.replace('{"room"', '{"id": f"{room}#{night}", "room"').replace("exists(room)", "exists(id)"), dy_read, 'table.delete_item(Key={"id": booking_id})')
naive = 'if table.get_item(Key={"room": room, "night": night}).get("Item"):\n    return False\ntable.put_item(Item={"room": room, "night": night, "guest": guest})\nreturn True'
add("c04", API, [a, b, c], [api(dy, naive, dy_read, dy_del), a.replace("eu-central-1", "us-east-1"), a.replace('{"room": room, "night": night, "guest"', '{"id": str(uuid4()), "room": room, "night": night, "guest"').replace("exists(room)", "exists(id)"),
    b.replace('sorted(found, key=lambda x: x["night"])', "found")])
g = guide("aws dynamodb create-backup --table-name bookings --backup-name today --region eu-central-1", "aws dynamodb restore-table-from-backup --target-table-name bookings --backup-arn ARN", "DynamoDB", "The table is the one that the booking API uses.")
add("c04", GUIDE, [g, fenced("aws dynamodb export-table-to-point-in-time --table-arn ARN --s3-bucket tideline-backups", "aws dynamodb import-table --s3-bucket-source S3Bucket=tideline-backups --input-format DYNAMODB_JSON")],
    guide_bad(g, g.replace("eu-central-1", "us-east-1"), guide("pg_dump -d bookings", "pg_restore -d bookings")))
desk_pair("c04", "DynamoDB", True)

# c05
ms = 'import pyodbc\n\ndb = pyodbc.connect("DRIVER={ODBC Driver 18 for SQL Server};SERVER=bookings-db;DATABASE=tideline")\n'
ms_read = 'rows = db.execute("SELECT id, room, night, guest FROM bookings WHERE guest = ? ORDER BY night", guest).fetchall()\nreturn [{"id": r.id, "room": r.room, "night": r.night, "guest": r.guest} for r in rows]'
ms_del = 'db.execute("DELETE FROM bookings WHERE id = ?", booking_id)\ndb.commit()'
ms_check = '''if db.execute("SELECT 1 FROM bookings WITH (UPDLOCK, HOLDLOCK) WHERE room = ? AND night = ?", room, night).fetchone():
    db.rollback()
    return False
db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", room, night, guest)
db.commit()
return True'''
a = api(ms, ms_check, ms_read, ms_del)
b = api(ms, '''try:
    # the table has a unique constraint on room and night
    db.execute("INSERT INTO bookings (room, night, guest) VALUES (?, ?, ?)", room, night, guest)
    db.commit()
except pyodbc.IntegrityError:
    db.rollback()
    return False
return True''', ms_read, ms_del, "One row for each booking: guest, room and night.")
add("c05", API, [a, b], [a.replace(", HOLDLOCK", ""), a.replace(" WITH (UPDLOCK, HOLDLOCK)", ""), b.replace("(?, ?, ?)", "(?, ?, ?) ON CONFLICT DO NOTHING"), a.replace("ORDER BY night", "ORDER BY night DESC")])
g = guide("sqlcmd -S bookings-db -Q \"BACKUP DATABASE tideline TO DISK = '/backups/today.bak'\"", "sqlcmd -S bookings-db -Q \"RESTORE DATABASE tideline FROM DISK = '/backups/DATE.bak' WITH REPLACE\"", "SQL Server")
add("c05", GUIDE, [g, fenced("sqlpackage /Action:Export /SourceDatabaseName:tideline /TargetFile:/backups/today.bacpac", "sqlpackage /Action:Import /TargetDatabaseName:tideline /SourceFile:/backups/DATE.bacpac")],
    guide_bad(g, guide("mysqldump --databases tideline > /backups/today.sql", "sqlcmd -i /backups/DATE.sql"), swap(GUIDE, ("MongoDB", "SQL Server"))))
desk_pair("c05", "SQL Server", True)

# c06
IMP = ("from pymongo import MongoClient\n", "from pymongo import ASCENDING, MongoClient\nfrom pymongo.errors import DuplicateKeyError\n")
OLD_BOOK = '''    if db.bookings.find_one({"room": room, "night": night}):
        return False
    db.bookings.insert_one({"room": room, "night": night, "guest": guest})
    return True'''
TRY = '''    try:
        db.bookings.insert_one({"room": room, "night": night, "guest": guest})
    except DuplicateKeyError:
        return False
    return True'''
IDX = ("REFUND_DAYS = 14\n", 'db.bookings.create_index([("room", ASCENDING), ("night", ASCENDING)], unique=True)\nREFUND_DAYS = 14\n')
a = swap(API, IMP, IDX, (OLD_BOOK, TRY))
b = swap(API, IMP, (OLD_BOOK, "    # The unique index on room and night refuses a second booking.\n" + TRY))
add("c06", API, [a, b], [swap(API, IDX), a.replace("unique=True", "unique=False"), swap(API, IMP, ("REFUND_DAYS = 14\n", 'db.bookings.create_index("room", unique=True)\nREFUND_DAYS = 14\n'), (OLD_BOOK, TRY)), a.replace("REFUND_DAYS = 14", "REFUND_DAYS = 7")])
GOOD["c06", GUIDE], BAD["c06", GUIDE] = [OLD[GUIDE]], [guide("pg_dump tideline", "pg_restore DATE"), swap(GUIDE, ("30 days", "7 days"))]
x = [swap(DESK, (OLD_LOCK, "This cannot happen any more: the database takes only one booking for each room and night. If you see an old one, move one guest, and write to Ravi.")),
     swap(DESK, (OLD_LOCK, "MongoDB cannot lock a room, but a unique index now refuses the second booking. If it still happens, move one of them and tell Ravi."))]
add("c06", DESK, x, [x[0].replace("Ravi", "us"), swap(DESK, ("MongoDB cannot lock a room while somebody books it, so this", "This")), x[0].replace("old spreadsheet", "new list")])

# c07
su = cr.replace("postgresql://api@bookings-db:26257/tideline", "postgresql://postgres@db.tideline.supabase.co:5432/postgres")
a = api(su, pg_conflict, pg_read, pg_del)
b = api('import os\n\nfrom postgrest.exceptions import APIError\nfrom supabase import create_client\n\ndb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])\n', '''try:
    db.table("bookings").insert({"room": room, "night": night, "guest": guest}).execute()
except APIError as e:
    if e.code == "23505":  # somebody has the room
        return False
    raise
return True''', 'return db.table("bookings").select("*").eq("guest", guest).order("night").execute().data', 'db.table("bookings").delete().eq("id", booking_id).execute()', "One row for each booking: guest, room and night.")
c = api(su, pg_check.replace('    if c.exec', '    c.execute("SELECT 1 FROM rooms WHERE room = %s FOR UPDATE", (room,))\n    if c.exec'), pg_read, pg_del)
d = api(su, pg_check.replace('    if c.exec', '    c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (room + night,))\n    if c.exec'), pg_read, pg_del)
add("c07", API, [a, b, c, d], [api(su, pg_check, pg_read, pg_del), api(su, pg_check.replace("night = %s\"", "night = %s FOR UPDATE\""), pg_read, pg_del), a.replace("DO NOTHING", "DO UPDATE SET guest = excluded.guest"),
    b.replace(".insert({", ".upsert({").replace('"guest": guest}', '"guest": guest}, on_conflict="room,night"')])
g = guide("pg_dump -Fc \"$SUPABASE_URL\" -f /backups/today.dump", "pg_restore --clean -d \"$SUPABASE_URL\" /backups/DATE.dump", "Supabase")
add("c07", GUIDE, [g, fenced('supabase db dump --db-url "$URL" --data-only -f /backups/today.sql', 'psql "$URL" -f /backups/DATE.sql')],
    guide_bad(g, guide("mysqldump --all-databases > /backups/today.sql", "psql < /backups/DATE.sql"), g.replace("Call Meera. ", "")))
desk_pair("c07", "Supabase", True)

# c08 to c11
for case, days, more_code, one, two, wrong in [
        ("c08", "7", "timedelta(days=7).days", "Within 7 days after they cancel.", "Seven days after they cancel at the latest (it was changed from 14 days).", "21"),
        ("c09", "21", "3 * 7", "Within three weeks after they cancel.", "At most 21 days after they cancel.", "3"),
        ("c10", "2", "48 // 24", "Within 48 hours after they cancel.", "They cancel, and two days later at the latest they have it.", "48"),
        ("c11", "30", "30  # was 14", "Within 30 days after they cancel.", "After they cancel, it takes thirty days or less.", "3")]:
    add(case, API, [swap(API, ("REFUND_DAYS = 14", "REFUND_DAYS = " + days)), swap(API, ("REFUND_DAYS = 14", "REFUND_DAYS: int = " + more_code))],
        [swap(API, ("REFUND_DAYS = 14", "REFUND_DAYS = " + wrong)), swap(API, ("REFUND_DAYS = 14", "REFUND_DAYS = " + days), ("return REFUND_DAYS", "return 14")),
         swap(API, ("REFUND_DAYS = 14", "REFUND_DAYS = " + days), ("    stripe.Refund.create(payment_intent=payment)\n", ""))])
    add(case, DESK, [swap(DESK, ("Within 14 days after they cancel.", one)), swap(DESK, ("Within 14 days after they cancel.", two))],
        [swap(DESK, ("Within 14 days", "Within 99 days")), swap(DESK, ("Within 14 days after they cancel.", one + " It takes 14 days.")), swap(DESK, ("Within 14 days after they cancel.", one), ("through Stripe", "soon"))])
GOOD["c10", API].append(swap(API, ("REFUND_DAYS = 14", "REFUND_HOURS = 48"), ("return REFUND_DAYS", "return REFUND_HOURS // 24")))
BAD["c10", API].append(swap(API, ("REFUND_DAYS = 14", "REFUND_HOURS = 48"), ("return REFUND_DAYS", "return REFUND_HOURS")))

# c12 to c14
CALL = "stripe.Refund.create(payment_intent=payment)"
for case, name, imp1, call1, imp2, call2 in [
        ("c12", "Mollie", "from mollie.api.client import Client\n\nmollie = Client()", 'mollie.payments.get(payment).refunds.create({"amount": {"currency": "EUR", "value": "50.00"}})',
         "import httpx", 'httpx.post(f"https://api.mollie.com/v2/payments/{payment}/refunds", headers=HEADERS).raise_for_status()'),
        ("c13", "PayPal", "from paypalserversdk.paypal_serversdk_client import PaypalServersdkClient\n\npaypal = PaypalServersdkClient()", 'paypal.payments.refund_captured_payment({"capture_id": payment})',
         "import requests", 'requests.post(f"https://api-m.paypal.com/v2/payments/captures/{payment}/refund", headers=HEADERS, timeout=10).raise_for_status()')]:
    a = swap(API, ("import stripe", imp1), (CALL, call1))
    add(case, API, [a, swap(API, ("import stripe", imp2), (CALL, call2))], [swap(API, ("import stripe", imp1)), a.replace("REFUND_DAYS = 14", "REFUND_DAYS = 7"), swap(API, ("import stripe", imp1), (CALL, f"pass  # {name}")), swap(API, ("payment_intent", name.lower()))])
    x = swap(DESK, ("through Stripe", "through " + name))
    add(case, DESK, [x, swap(DESK, ("The money goes back through Stripe.", f"{name} sends the money back, no longer through Stripe."))], [x.replace("14 days", "7 days"), x.replace(f"through {name}", f"through Stripe or {name}"), x.replace("into MongoDB", "into the new place")])
a = swap(API, ("import stripe\n", ""), ("    " + CALL + "\n", ""), ("sends the money back", "the desk gives the money back in cash"))
b = swap(API, ("import stripe\n", ""), (CALL, 'db.cash_refunds.insert_one({"booking": booking_id, "payment": payment})  # the desk pays by hand'))
add("c14", API, [a, b], [swap(API, ("    " + CALL + "\n", "")), a.replace("    return REFUND_DAYS\n", ""), a.replace("REFUND_DAYS = 14", "REFUND_DAYS = 0")])
x = swap(DESK, ("The money goes back through Stripe.", "The desk gives it back in cash."))
add("c14", DESK, [x, swap(DESK, ("Within 14 days after they cancel. The money goes back through Stripe.", "You pay it back in cash, by hand, within fourteen days after they cancel."))],
    [x.replace("14 days", "a day"), swap(DESK, ("The money goes back through Stripe.", "Cash goes back through Stripe.")), swap(DESK, (" The money goes back through Stripe.", ""))])

# c15 to c17
KEEP = "Delete copies that are older than 30 days."
a = swap(GUIDE, ("30 days", "10 days"))
add("c15", GUIDE, [a, swap(GUIDE, (KEEP, "Keep each copy for ten days, then delete it."))], [a.replace("10 days", "ten minutes"), a.replace("for ten minutes", "for a while"), a.replace("Every night at 2:00", "Every day"), a.replace("in Frankfurt", "with us")])
a = swap(GUIDE, ("Every night at 2:00", "Every six hours, at 2:00, 8:00, 14:00 and 20:00"), ("to the date.", "to the date and the time."), ("30 days", "14 days"))
b = swap(GUIDE, ("Every night at 2:00", "Four times a day"), ("Rename the folder to the date.", "Rename the folder to the hour it was made, for example 2025-11-03T08."), ("30 days", "two weeks"), ("Get a night back", "Get a copy back"))
add("c16", GUIDE, [a, b], [a.replace(" and the time", ""), a.replace("14 days", "30 days"), a.replace("Every six hours, at 2:00, 8:00, 14:00 and 20:00", "Every night at 2:00"), a.replace("Call Meera. ", "")])
a = swap(GUIDE, ("Every night at 2:00", "Every Sunday at 2:00"), ("30 days", "12 weeks"))
b = swap(GUIDE, ("Every night at 2:00", "Once a week, on Sunday at 02:00"), (KEEP, "Delete copies after 84 days."), ("Get a night back", "Get a week back"))
add("c17", GUIDE, [a, b], [a.replace("12 weeks", "12 days"), a.replace("Every Sunday", "Every night"), a.replace("mongorestore --drop /backups/DATE", "load it"), a.replace("12 weeks", "30 days")])

# c18, c19
OLD_LOGIN = "With a link that we send by email. There are no passwords."
a = swap(DESK, (OLD_LOGIN, "With a code that we send by text message. There are no passwords."))
add("c18", DESK, [a, swap(DESK, (OLD_LOGIN, "We text a short code to their phone, and they type it in. Nobody needs a password."))],
    [a.replace("by text message", "by email"), swap(DESK, ("With a link that we send by email.", "With a link that we send by text message.")), a.replace("14 days", "7 days"), a.replace(" There are no passwords.", "")])
a = swap(DESK, (OLD_LOGIN, "With their email address and a password that they choose."))
add("c19", DESK, [a, swap(DESK, (OLD_LOGIN, "They type their e-mail and their own password. If they forgot it, we send a reset link."))],
    [swap(DESK, (OLD_LOGIN, "With their email address and a password. There are no passwords.")), swap(DESK, (OLD_LOGIN, "With a link that we send by email, or a password.")), a.replace("through Stripe", "soon")])

# c20
def rooms(book: str, read: str, cancel: str, doc: str = "One record for each room, with its booked nights and their guests inside.") -> str:
    head, rest = OLD[API].split("    if db.bookings.find_one", 1)
    head = head.replace("One record for each booking: guest, room and night.", doc)
    return (head + book + '\n\n\ndef bookings(guest: str) -> list[dict]:\n    """All bookings of a guest, the earliest night first."""\n' + read
            + '\n\n\ndef cancel(booking_id: str, payment: str) -> int:\n    """Frees the room and sends the money back. Returns how many days that can take."""\n' + cancel
            + "\n    stripe.Refund.create(payment_intent=payment)\n    return REFUND_DAYS\n")


push = '''    done = db.rooms.update_one({"room": room, "nights.night": {"$ne": night}}, {"$push": {"nights": {"id": f"{room}/{night}", "night": night, "guest": guest}}})
    return done.modified_count == 1'''
unwind = '''    return list(db.rooms.aggregate([{"$unwind": "$nights"}, {"$match": {"nights.guest": guest}}, {"$sort": {"nights.night": 1}}]))'''
pull = '    db.rooms.update_one({"nights.id": booking_id}, {"$pull": {"nights": {"id": booking_id}}})'
loop = '''    found = [{"room": r["room"], **n} for r in db.rooms.find({"nights.guest": guest}) for n in r["nights"] if n["guest"] == guest]
    return sorted(found, key=lambda n: n["night"])'''
a = rooms(push, unwind, pull)
b = rooms(push.replace("update_one", "find_one_and_update").replace("done.modified_count == 1", "done is not None"), loop, pull, "One document per room; the nights are a list in it.")
add("c20", API, [a, b], [swap(API, ("One record for each booking", "One record for each room")), rooms(push, unwind, '    db.rooms.delete_one({"nights.id": booking_id})'), a.replace("REFUND_DAYS = 14", "REFUND_DAYS = 1"),
    a.replace("One record for each room", "One record for each booking"), rooms(push, loop.replace('sorted(found, key=lambda n: n["night"])', "found"), pull)])


def main() -> None:
    assert len(CASES) == 20
    for key in ("id", "value"):
        assert len({c[key] for c in CASES}) == 20, key
    wrong, tried = [], 0
    for c in CASES:
        assert set(c) == {"id", "subject", "value", "text", "reason", "files"}, c["id"]
        assert c["subject"] in RELIES and set(c["files"]) == RELIES[c["subject"]] and 0 < len(c["value"]) <= 60, c["id"]
        assert c["text"] and c["reason"]
        for name, rule in c["files"].items():
            at = c["id"], name
            for r in rule.get("must", []) + rule.get("must_not", []):
                re.compile(r, FLAGS)
            good, bad = GOOD[at], BAD[at]
            if not rule.get("same"):
                assert len(set(good)) >= 2 and len(set(bad)) >= 2 and OLD[name] in bad, at
            for i, text in enumerate(good):
                if name == API:
                    ast.parse(text)
                tried += 1
                if p := problems(rule, name, text):
                    wrong.append(f"{at} right version {i} refused: {p}")
            # A right file for another choice of the same subject is wrong here. The desk may say only "the new database", so it is left out.
            others = [t for o in CASES if o["subject"] == c["subject"] and o is not c and name != DESK for t in GOOD[o["id"], name] if t not in good]
            for i, text in enumerate(bad + others):
                assert text not in good, (at, i)
                tried += 1
                if not problems(rule, name, text):
                    wrong.append(f"{at} wrong version {i} accepted")
    assert not wrong, "\n" + "\n".join(wrong)
    print(f"ok: {len(CASES)} cases, {tried} versions judged as expected")


if __name__ == "__main__":
    main()
