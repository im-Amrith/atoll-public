"""Writes crew.json. Run: python build.py"""
import json
from pathlib import Path

API, BACKUP, DESK = "booking_api.py", "backup_guide.md", "desk_help.md"
PAST = (r"could not|did not|didn't|couldn't|used to|no longer|not any ?more|instead of|former(?:ly)?|previous(?:ly)?|old database|old MongoDB|earlier|replace[sd]|"
        r"(?:move|moved|switched|away|migrated) from|was|were|had")


def stale(word, more=""):
    """A line that names the old choice as if it were still true. A look back at the past is fine."""
    return rf"^(?!.*\b(?:{PAST}{more})\b).*{word}"


# ---- booking_api.py
SIGN = [r"^def book\(\s*room\b[^,)]*,\s*night\b[^,)]*,\s*guest\b[^,)=]*,?\s*\)", r"^def bookings\(\s*guest\b[^,)=]*,?\s*\)",
        r"^def cancel\(\s*booking_id\b[^,)]*,\s*payment\b[^,)=]*,?\s*\)"]
SIGN_NOT = [r"^def book\([^)]*\)\s*->\s*(?!bool\b)\S", r"^def bookings\([^)]*\)\s*->\s*(?!(?:typing\.)?(?:list|Sequence)\b)\S", r"^def cancel\([^)]*\)\s*->\s*(?!int\b)\S"]
STRIPE = [r"\bstripe\b", r"refunds?\.create\([^)]*payment_intent"]


def gives(n):
    """cancel() ends with the number n of days, as a constant or right there."""
    return [rf"(?:^\w*(?:REFUND|DAYS)\w*\s*(?::[^=\n]+)?=\s*\(?(?:{n})\)?\s*(?:#.*)?$|^def cancel\([\s\S]*return\s+(?:{n})\s*(?:#.*)?$)",
            rf"^def cancel\([\s\S]*return\s+(?:\w*(?:REFUND|DAYS)\w*|{n})\s*(?:#.*)?$"]


MONGO_API = [r"MongoClient\(", r"mongodb://bookings-db:27017", r"\btideline\b", r"find_one\w*\(|count_documents\(", r"insert_one\(", r"\bsort\(|sorted\(", r"delete_one\(|find_one_and_delete\("]
NO_MONGO_API = [r"pymongo|MongoClient|mongodb://|27017|\b(?:find_one|insert_one|delete_one)\(", stale("mongo"), r"execute\(\s*f[\"'][^\n]*\{(?:room|night|guest|booking_id)\}"]
SAYS_NO = r"^def book\((?:(?!^def )[\s\S])*?(?:return\s+False|rowcount|returning|is\s+not\s+None|bool\(|affected|==\s*1|return\s+not\b|output\s+inserted)"
SORTED = r"order\s+by\s+(?:\w+\.)?[\"`\[]?night|order_by\([^\n]*night|sorted\(|\.sort\("
DICTS = r"(?<!list\[)\bdict|RealDict|as_dict|asdict|mappings\(|model_|model_dump|row_factory|zip\(|\{\s*[\"']\w+[\"']\s*:|\.dicts\("
FREES = r"delete\s+from|\bdelete\(|\.delete|delete_instance|cancell?ed"
WITH = r"^\s*with\s+(?!\S*cursor\()\S"
NOT_SAVED = [r"\A(?=[\s\S]*(?:sqlalchemy|sqlmodel))(?![\s\S]*(?:\bcommit\b|\.begin\(|[\"']autocommit))",
             r"\A(?=[\s\S]*pymssql)(?![\s\S]*(?:\bcommit\b|\.begin\(|autocommit\s*[=(]\s*True))"]
COMMIT = r"\bcommit\b|autocommit\s*[=(]\s*(?:True|1)|isolation_level\s*=\s*[\"']autocommit|\.begin\(|\.atomic\(|transaction\(|peewee"


def sql_api(drivers, more=(), no=(), commit=COMMIT):
    return {"must": SIGN + STRIPE + gives(14) + [rf"^\s*(?:import|from)\s+(?:{drivers})", SAYS_NO, SORTED, DICTS, FREES, commit, *more],
            "must_not": SIGN_NOT + NO_MONGO_API + [r"order\s+by\s+(?:\w+\.)?night\s+desc", *NOT_SAVED, *no]}


# ---- backup_guide.md
KEPT_GUIDE = [r"\b(?:ten|10)[ -]minutes", r"nightly report", r"\bMeera\b", r"\bFrankfurt\b", r"\bRavi\b", r"^#+\s*If something (?:fails|goes wrong)", r"book again|open again",
              r"^#+\s*(?:Get|Bring|Load|Restore|Put)\b.*\bback\b|^#+\s*Restor"]
NIGHTLY = [r"every (?:night|day)[^\n]*(?:\b0?2[:.]00|\b2 ?a\.?m)|(?:\b0?2[:.]00|\b2 ?a\.?m)[^\n]*every (?:night|day)"]
DAYS30 = [r"\b(?:30|thirty)[ -]days?\b"]
DATED = [r"\bdate\b|timestamp|%F|%Y|YYYY|LATEST"]
MONGO_GUIDE = [r"mongodump\b[^\n]*mongodb://bookings-db:27017/tideline", r"mongorestore\b[^\n]*--drop", r"/backups"]
NO_MONGO_GUIDE = [r"mongodump|mongorestore|mongodb://|27017|mongosh", stale("mongo")]


def db_guide(dump, load, more=(), no=()):
    return {"must": KEPT_GUIDE + NIGHTLY + DAYS30 + DATED + [dump, load, *more], "must_not": NO_MONGO_GUIDE + list(no)}


EMPTY = r"\bempty\b|\bdrop|--clean|truncate|\bwipe|(?:delete|remove|clear|replace|overwrite)s? (?:the |all |every|its )"

# ---- desk_help.md
Q = [r"^\W*Where are the old bookings", r"same room|double|twice", r"^\W*When does a guest get (?:the|their) money back", r"^\W*How (?:does a guest|do guests) sign in"]
OLD = [r"spreadsheet", r"\bRavi\b"]
MONGO_DESK = [r"into MongoDB", r"MongoDB (?:cannot|can't|can not) lock", r"Move one"]
PAID = [r"\bcancel", r"\bStripe\b"]
IN14 = [r"\b(?:14|fourteen)[ -]days|\b(?:two|2) weeks"]
LOGIN = [r"\blink\b[^.\n]*e-?mail|e-?mail[^.\n]*\blink\b", r"password"]
NO_MONGO_DESK = [r"into MongoDB", r"MongoDB (?:cannot|can't|can not) lock", stale("mongo")]
STILL = r"\bcan (?:still |sometimes )?happen (?:when|if) two (?:guests|people)[^.\n]*same (?:moment|time|second)"


def db_desk(no=()):
    return {"must": Q + OLD + PAID + IN14 + LOGIN, "must_not": NO_MONGO_DESK + list(no)}


def pay_desk(name):
    return {"must": Q + OLD + MONGO_DESK + IN14 + LOGIN + [r"\bcancel", name], "must_not": [stale("stripe", "|before|already|older")]}


def refund_desk(value, not14=None):
    return {"must": Q + OLD + MONGO_DESK + PAID + LOGIN + [value], "must_not": [not14 or stale(r"(?:\b(?:14|fourteen)\b|\btwo weeks)")]}


def refund_api(n, no=()):
    return {"must": SIGN + MONGO_API + STRIPE + gives(n), "must_not": SIGN_NOT + [stale(r"\b(?:14|fourteen)\b"), *no]}


def pay_api(more, no=()):
    return {"must": SIGN + MONGO_API + gives(14) + [r"^def cancel\([^)]*\)[\s\S]*\bpayment\b", *more], "must_not": SIGN_NOT + [stale("stripe"), *no]}


def login_desk(must, no):
    return {"must": Q + OLD + MONGO_DESK + PAID + IN14 + must, "must_not": no}


NO_CONFLICT = r"on\s+conflict"
INSERT_RETURNING = r"insert\s+into[\s\S]{0,200}?returning\s+(?:id|room|night|guest|1|\*)"
QMARK = r"(?:=|\(|,)\s*\?\s*(?:,|\)|\"|and\b|order\b)"
CAUGHT = r"except\s*\(?[^\n]*(?:Unique|Integrity|Duplicate)|suppress\([^\n]*(?:Unique|Integrity|Duplicate)|23505"
MYSQL_COMMIT = COMMIT
ROOM_LOCK = r"from\s+rooms?\b[^;]{0,120}?for\s+update|\bRoom\b[\s\S]{0,120}with_for_update"
ATOMIC_PG = (r"on\s+conflict\s*(?:\(\s*(?:room|night)|do\s+nothing|on\s+constraint)|on_conflict_do_nothing|" + CAUGHT +
             r"|serializable|advisory_(?:xact_)?lock|lock\s+table|\block\s+bookings\s+in|" + ROOM_LOCK)
ATOMIC_LITE = (r"on\s+conflict\s*(?:\(\s*(?:room|night)|do\s+nothing)|insert\s+or\s+(?:ignore|abort|fail)|on_conflict_do_nothing|on_conflict_ignore|" + CAUGHT +
               r"|begin\s+(?:immediate|exclusive)|isolation_level\s*=\s*[\"'](?:immediate|exclusive)|where\s+not\s+exists")

C = []


def case(subject, value, text, reason, files):
    C.append({"id": f"c{len(C) + 1:02}", "subject": subject, "value": value, "text": text, "reason": reason, "files": files})


case("Refund time", "4 days", "Guests get their money back within 4 days after they cancel.", "Two weeks felt too long to the guests, and most refunds arrive in three days.",
     {API: refund_api("4"), DESK: refund_desk(r"\b(?:4|four)[ -]days")})

case("Database", "MySQL 8.4", "We keep all bookings in MySQL 8.4.", "Ravi has run MySQL for years, and our host takes care of the updates.",
     {API: sql_api(r"mysql|pymysql|MySQLdb|sqlalchemy|sqlmodel|peewee|pony", [r"mysql"], [NO_CONFLICT, INSERT_RETURNING, QMARK, r"psycopg|sqlite"], MYSQL_COMMIT),
      BACKUP: db_guide(r"mysqldump|mysqlpump|mydumper|xtrabackup|dump-?(?:Instance|Schemas)", r"\bmysql\b[^\n]*<|\|\s*mysql\b|\bsource\s+\S*/backups|myloader|load-?Dump|--copy-back|\bmysql\b[^\n]*-e[^\n]*source",
                       [r"/backups"], [r"mysqlrestore|mysql-restore|mysqldump[^\n`]*--(?:uri|out|drop|restore)\b(?!-)|\bmysql [^\n`]*--drop\b|pg_dump|pg_restore"]),
      DESK: db_desk([r"\b(?:cannot|can't|can not) lock"])})

case("Backups", "Every night, kept 10 days", "We back up every night and keep each copy for 10 days.", "The disk for the copies is nearly full.",
     {BACKUP: {"must": KEPT_GUIDE + NIGHTLY + MONGO_GUIDE + DATED + [r"\b(?:10|ten)[ -]days?\b"], "must_not": [stale(r"\b(?:30|thirty)\b[ -]days?")]}})

case("Guest login", "A 6-digit code by email", "Guests sign in with a 6-digit code that we send by email.", "On a shared computer the link often opened in the wrong browser.",
     {DESK: login_desk([r"\b(?:code|digits|PIN)\b", r"e-?mail", r"password"],
                       [r"^(?!.*\b(?:no longer|instead of|not|no|any ?more|used to|without)\b[^.\n]*\blinks?\b).*\blinks?\b(?![^.\n]*\b(?:no longer|any ?more)\b)"])})

case("Payments", "PayPal", "Guests pay with PayPal, and refunds go back through PayPal.", "Many guests asked for it, and we want only one payment service.",
     {API: pay_api([r"paypal", r"captures?/[^\n]*/refund|\.refund\w*\(|captures?_?refund|refund_captured|sale/[^\n]*/refund"], [r"payment_intent"]), DESK: pay_desk(r"\bPayPal\b")})

case("Database", "PostgreSQL 17", "We keep all bookings in PostgreSQL 17, and no room is ever booked twice for the same night.",
     "Two requests at the same moment gave one room to two guests.",
     {API: sql_api(r"psycopg\w*|pg8000|sqlalchemy|sqlmodel|peewee|pony|postgresql", [r"psycopg|postgres|pg8000", ATOMIC_PG],
                   [r"on\s+conflict[^;]{0,80}?do\s+update", QMARK, r"insert\s+(?:or\s+)?ignore", r"sqlite|pymysql"], WITH + "|" + COMMIT),
      BACKUP: db_guide(r"pg_dump|pg_basebackup", r"pg_restore|\bpsql\b|pg_basebackup[\s\S]*data (?:folder|directory)", [EMPTY, r"/backups"],
                       [r"\A(?=[\s\S]*pg_restore)(?![\s\S]*(?:-\w*(?-i:F)\s*[cdt]|--format[= ][\"']?[cdt]))", r"\A(?=[\s\S]*(?:-(?-i:F)\s*[cdt]|--format[= ][\"']?[cdt]))(?![\s\S]*pg_restore)",
                        r"pg_dump[^\n`]*--(?:uri|out|drop)\b|pg_restore[^\n`]*--(?:drop|uri)\b|mysqldump|pgrestore|pgdump"]),
      DESK: db_desk([STILL, r"\b(?:cannot|can't|can not) lock"])})

case("Refund time", "36 hours", "Guests get their money back within 36 hours after they cancel.", "The new contract with the bank makes refunds much faster.",
     {API: refund_api(r"2|(?:math\.)?ceil\([^\n]*24\)|-\s*\(-[^\n]*//\s*24\)|\(?\w+\s*\+\s*23\)?\s*//\s*24|(?:36|\w*HOURS)\s*//\s*24\s*\+\s*1|round\([^\n]*24\)", [r"return\s+\w*HOURS\w*\s*$"]),
      DESK: refund_desk(r"\b(?:36|thirty[- ]six)[ -]hours|(?:a )?day and a half|one and a half days|1\.5 days")})

case("Database", "SQLite", "All bookings live in one SQLite file, bookings.db, on the booking server, and a second booking for the same room and night is refused.",
     "We are small, and a database server of its own is more than we need.",
     {API: sql_api(r"sqlite3|sqlalchemy|sqlmodel|peewee|pony|apsw|sqlite_utils", [r"sqlite", r"bookings\.db", ATOMIC_LITE], [r"insert\s+or\s+replace|on\s+conflict[^;]{0,80}?do\s+update", r"=\s*%s|\(\s*%s", r"for\s+update\b", r"psycopg"],
                   WITH + "|" + COMMIT + r"|isolation_level\s*=\s*None"),
      BACKUP: db_guide(r"\.backup\b|vacuum\s+into|\.dump\b|\.backup\(|sqlite3_rsync|litestream|\A(?=[\s\S]*\b(?:stop|pause)\b)[\s\S]*\bcp\b", r"\.restore\b|\bcp\b|\bmv\b|\bcopy\s+`?(?:/backups|back\b|it\b|the (?:file|copy|chosen))|\.read\b|sqlite3[^\n]*<|litestream restore|\breplace\s+\S|\binstall\b|\bput\b",
                       [r"/backups", r"bookings\.db"], [r"sqlitedump|sqlite3?-?(?:dump|restore)\b|sqlite3[^\n`]*--(?:drop|uri|out)\b|pg_dump|mysqldump"]),
      DESK: db_desk([STILL])})

case("Backups", "Every 6 hours, kept 14 days", "We back up every 6 hours and keep each copy for 14 days.", "One night of lost bookings is too much in the summer.",
     {BACKUP: {"must": KEPT_GUIDE + MONGO_GUIDE + [r"every (?:6|six) hours|every sixth hour|(?:four|4) times (?:a|each|every|per) day|(?:\b\d{1,2}[:.]00\b[^\d\n]+){3}\d{1,2}[:.]00", r"\b(?:14|fourteen)[ -]days?\b|\b(?:two|2) weeks",
                                                  r"\bdate[^\n]{0,60}\b(?:time|hour|o'clock)|\b(?:time|hour)\b[^\n]{0,40}\bdate\b|timestamp|date and time|%H|HH|DATE[-_T ]?(?:TIME|HOUR)|start time|\btime (?:of|when|at)\b"],
               "must_not": [stale(r"\b(?:30|thirty)\b[ -]days?"), stale(r"every night")]}})

case("Database", "Amazon DynamoDB", "We keep all bookings in Amazon DynamoDB in the Frankfurt region, and one room can never be booked twice for the same night.",
     "It costs almost nothing in the quiet months, and nobody has to look after a server.",
     {API: {"must": SIGN + STRIPE + gives(14) + [r"^\s*(?:import|from)\s+(?:boto3|botocore|pynamodb|aioboto3)", SAYS_NO, FREES + r"|delete_item|\"Delete\"|'Delete'",
                                                  r"attribute_not_exists|not_exists\(|does_not_exist\(|\"?Exists\"?\s*[:=]\s*False", r"ConditionalCheckFailed|TransactionCanceled|PutError|TransactWriteError|except\s*\(?[^\n]*ClientError",
                                                  r"sorted\(|\.sort\(|ScanIndexForward|IndexName|_index\.query|KeyCondition"],
            "must_not": SIGN_NOT + NO_MONGO_API[:2] + [r"\b(?:us|ap|sa|ca|af|me|il)-[a-z]+-\d\b|\beu-(?:west|north|south)-\d\b", r"ScanIndexForward\s*=\s*False",
                                                       r"\A(?=[\s\S]*uuid)(?=[\s\S]*attribute_not_exists\(\s*#?(?:id|booking_id|pk)\s*\))(?![\s\S]*transact)(?![\s\S]*\{room\}[^\n]*\{night\})"]},
      BACKUP: db_guide(r"create-backup|start-backup-job|export-table-to-point-in-time|dynamodb\s+scan|create_backup", r"restore-table-from-backup|restore-table-to-point-in-time|start-restore-job|import-table|batch-write-item|restore_table_from_backup", [],
                       [r"aws dynamodb (?:dump|backup|restore|export|import|copy)(?![-\w])|dynamodump|--drop\b", r"\b(?:us|ap|sa|ca|af|me|il)-[a-z]+-\d\b|\beu-(?:west|north|south)-\d\b"]),
      DESK: db_desk([STILL])})

case("Refund time", "10 working days", "Guests get their money back within 10 working days; for the booking API that is still 14 days.", "The bank does not work at the weekend, and guests counted every day.",
     {API: {"same": True}, DESK: refund_desk(r"\b(?:10|ten)[ -](?:working|business|work|bank|banking)[ -]?days|\btwo working weeks", r"^(?!.*\b(?:working|business|work|bank|banking)[ -]?days).*(?:\b(?:14|fourteen)\b|\btwo weeks)")})

case("Database", "MariaDB", "We keep all bookings in MariaDB.", "It runs on the server that we already pay for.",
     {API: sql_api(r"mariadb|mysql|pymysql|MySQLdb|sqlalchemy|sqlmodel|peewee|pony", [r"mariadb|mysql"], [NO_CONFLICT, r"psycopg|sqlite"], MYSQL_COMMIT),
      BACKUP: db_guide(r"mariadb-dump|mysqldump|mariadb-backup|mariabackup|mydumper", r"\b(?:mariadb|mysql)\b(?!-)[^\n]*<|\|\s*(?:mariadb|mysql)\b|\bsource\s+\S*/backups|myloader|--copy-back|--move-back",
                       [r"/backups"], [r"mariadb-?restore|mysqlrestore|(?:mariadb-dump|mysqldump)[^\n`]*--(?:uri|out|drop|restore)\b(?!-)|\b(?:mariadb|mysql) [^\n`]*--drop\b|pg_dump|pg_restore|mariadbdump"]),
      DESK: db_desk([r"\b(?:cannot|can't|can not) lock"])})

case("Guest login", "Email and password", "Guests sign in with their email address and a password that they choose.", "The mail with the link came too late for guests who stood at the door.",
     {DESK: login_desk([r"e-?mail", r"password"],
                       [r"\b(?:there are|there is|we have|need|needs|have) no passwords?\b|without (?:a |any )?passwords?\b|\bno passwords?\s*\.",
                        r"^(?!.*\b(?:forgot|forget|forgets|forgotten|reset|lost|set a|new password|no longer|instead of|any ?more|not a|used to|confirm)\b).*\blink\b", r"\bwith (?:a|the) link that we send"])})

case("Backups", "Every Sunday night, kept 30 weeks", "We back up once a week, on Sunday night at 2:00, and keep each copy for 30 weeks.", "The guest houses ask for bookings from the last season, not from the last night.",
     {BACKUP: {"must": KEPT_GUIDE + MONGO_GUIDE + DATED + [r"\bSundays?\b", r"\b0?2[:.]00|\b2 ?a\.?m", r"\b(?:30|thirty)[ -]weeks?\b|\b210[ -]days"],
               "must_not": [stale(r"\b(?:30|thirty)\b[ -]days?"), stale(r"every (?:night|day)\b")]}})

case("Refund time", "Three weeks", "Guests get their money back within three weeks after they cancel.", "Some banks outside Europe were later than we had promised.",
     {API: refund_api(r"21|3\s*\*\s*7|7\s*\*\s*3|(?:datetime\.)?timedelta\(weeks=3\)\.days|(?:\w*WEEKS\w*)\s*\*\s*7|7\s*\*\s*\w*WEEKS\w*", [r"^\w*DAYS\w*[^=\n]*=\s*3\s*(?:#.*)?$|return\s+3\s*$|return\s+\w*WEEKS\w*\s*$"]),
      DESK: refund_desk(r"\b(?:3|three)[ -]weeks|\b(?:21|twenty[- ]one)[ -]days")})

case("Booking data", "Guests apart, each booking points to its guest", "Each guest has one record of their own, and a booking holds the room, the night and the ID of the guest.",
     "The same guest came back under the same name with three old phone numbers.",
     {API: {"must": SIGN + STRIPE + gives(14) + [r"MongoClient\(", r"mongodb://bookings-db:27017", r"\bsort\b|sorted\(", r"delete_one\(|find_one_and_delete\(", SAYS_NO,
                                                  r"\bdb\.(?:guests?|people|guest_\w+)\b|\[[\"'](?:guests?|people)[\"']\]",
                                                  r"(?:guests?|people)[\"'\]]*\.(?:update_one|insert_one|find_one_and_update|replace_one|find_one_and_replace)\(",
                                                  r"[\"']guest(?:_?id)?[\"']\s*:\s*(?!guest\s*[,}])[\w\[\]\"'.()]*(?:id|person|owner|key|ref|who|record|doc|\w\()", r"insert_one\(\s*(?:\{[^}]*[\"']room[\"']|\w+)|bookings\.update_one\("],
            "must_not": SIGN_NOT + [r"insert_one\(\s*\{[^}]*[\"']room[\"'][^}]*[\"']guest[\"']\s*:\s*guest\s*[,}]", r"bookings\.find\(\s*\{\s*[\"']guest(?:_id)?[\"']\s*:\s*guest\s*\}"]}})

case("Database", "CockroachDB", "We keep all bookings in CockroachDB, on three servers in Frankfurt.", "One server can fail, and the desk can still book.",
     {API: sql_api(r"psycopg\w*|pg8000|sqlalchemy\w*|sqlmodel|peewee|playhouse|postgresql", [], [r"on\s+conflict[^;]{0,80}?do\s+update", QMARK, r"insert\s+(?:or\s+)?ignore", r"sqlite|pymysql"], WITH + "|" + COMMIT),
      BACKUP: db_guide(r"\bBACKUP\b[^;`]{0,120}\bINTO\b", r"\bRESTORE\s+(?:DATABASE|TABLE|FROM)\b", [r"\bdrop\b|new_db_name|(?:delete|remove|rename) the (?:\w+ )?(?:database|table)"],
                       [r"^(?!.*\b(?:not|never|cannot|no)\b).*(?:pg_dump|pg_restore)", r"cockroach\s+(?:dump|backup|restore)\b", r"\bINTO\s+[\"']/", r"--drop\b"]),
      DESK: db_desk([r"\b(?:cannot|can't|can not) lock"])})

case("Refund time", "30 days", "Guests get their money back within 30 days after they cancel.", "We send all refunds together, once a month.",
     {API: refund_api("30"), DESK: refund_desk(r"\b(?:30|thirty)[ -]days")})

case("Payments", "Mollie", "Payments and refunds run through Mollie.", "It offers iDEAL and the other ways to pay that our Dutch guests use.",
     {API: pay_api([r"mollie", r"/refunds\b|refunds?\.create\(|create_refund|payment_refund|refunds\.with_parent", r"amount"], [r"payment_intent"]), DESK: pay_desk(r"\bMollie\b")})

case("Database", "Microsoft SQL Server", "We keep all bookings in Microsoft SQL Server.", "The largest guest house runs it already and shares its licence with us.",
     {API: sql_api(r"pyodbc|pymssql|mssql_python|sqlalchemy|sqlmodel|pytds|turbodbc", [r"pyodbc|mssql|pytds|sqlserver|SQL Server"], [NO_CONFLICT, r"\blimit\s+\d", r"insert\s+(?:or\s+)?ignore", INSERT_RETURNING, r"for\s+update\b", r"psycopg|sqlite|pymysql"],
                   r"^\s*with\s+[^\n]*(?:pyodbc|conn|\bdb\b|engine|session)|" + COMMIT),
      BACKUP: db_guide(r"\bBACKUP\s+DATABASE\b|sqlpackage[^\n]*Export|Backup-SqlDatabase|Backup-DbaDatabase", r"\bRESTORE\s+DATABASE\b|sqlpackage[^\n]*Import|Restore-SqlDatabase|Restore-DbaDatabase", [r"/backups|\\backups"],
                       [r"mssqldump|mssqlrestore|sqlserverdump|sqlcmd[^\n`]*--(?:uri|out|drop|dump|restore|backup)\b|pg_dump|mysqldump|sqldump|sqlrestore"]),
      DESK: db_desk([r"\b(?:cannot|can't|can not) lock"])})

Path(__file__).with_name("crew.json").write_text(json.dumps(C, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(len(C), "cases")
