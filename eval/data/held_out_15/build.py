"""Writes crew.json from shared pieces of the answer key. Run: python build.py"""

import json
from pathlib import Path

PY, GUIDE, HELP = "booking_api.py", "backup_guide.md", "desk_help.md"
ANY = r"(?s:.)"
CMD = r"(?:[^`\n]|\\\n)*"  # the rest of one command


def old(name: str) -> str:
    """The old choice, unless the line speaks of the past."""
    past = (r"no longer|not any ?more|used to|previous|former|unlike|instead of|replace[ds]|when we (?:used|had|kept)|before we|until now|happened|were (?:still )?in|could not|couldn['’]t|\bit was\b|not (?:with )?a link|no links?\b|from (?:our )?(?:old )?"
            + name)
    return rf"^(?![^\n]*(?:{past}))[^\n]*(?:{name})"


# --- the Python file ---
BOOK = r"^def book\(\s*room\b[^,)=]*,\s*night\b[^,)=]*,\s*guest\b[^,)=]*,?\s*\)"
BOOKINGS = r"^def bookings\(\s*guest\b[^,)=]*,?\s*\)"
CANCEL = r"^def cancel\(\s*booking_id\b[^,)=]*,\s*payment\b[^,)=]*,?\s*\)"
FACE = [BOOK, BOOKINGS, CANCEL]
FACE_NOT = [r"booking_id\s*:\s*(?![^,)]*str\b)", r"^def cancel\([^)]*\)\s*->(?!\s*[\"\']?int\b)", r"^def book\([^)]*\)\s*->(?!\s*[\"\']?bool\b)"]
STRIPE = r"(?:Refund|refunds)\.create\([^)]*payment_intent"
DAYS14 = r"^REFUND_DAYS\s*(?::[^=\n]+)?=\s*14\s*(?:#.*)?$"
RETURN = r"^def cancel\(" + ANY + r"*\breturn\s+REFUND_DAYS\s*(?:#.*)?$"
SAYS = [r"^def book\((?:(?!^def )" + ANY + r")*?\breturn\s+(?!True\b|None\b)\S", r"^def book\((?:(?!^def )" + ANY + r")*?\breturn\s+(?!False\b|None\b)\S"]
MONGO_PY = [r"^(?:import|from)\s+pymongo\b", r"mongodb://bookings-db:27017", r"find_one\(" + ANY + r"{0,160}?return\s+False", r"insert_one\(" + ANY + r"{0,260}?return\s+True",
            r"\.sort\([^\n]*night|sorted\([^\n]*night", r"delete_one\([^\n]*booking_id|find_one_and_delete\([^\n]*booking_id"]
VALUES = r"(?:room|night|guest|booking_id)\b"
Q = r"[\"`\[\]]*"
SAVES_NOT = r"(?:(?!commit\(|^\s+with\s+(?!\w+\.cursor\())" + ANY + ")*"
NO_AUTO = r"\A(?!" + ANY + r"*(?:autocommit|isolation_level|\bbegin\(|transaction\())" + ANY + "*"
SQL_MUST = [
    r"insert\s+(?:or\s+\w+\s+|ignore\s+)?into\b|\binsert\(|\.add\(|\.create\(",
    r"delete\s+(?:from\s+)?[\w.\"`\[\]]+[\"'\s]+where\b|\bdelete\(|\.delete\(|\.delete_",
    r"order\s+by\s+[\w.\"`\[]*night\b|order_by\([^)\n]*night|sorted\([^\n]*night|\.sort\([^\n]*night",
    r"\bguest" + Q + r"\s*==?\s*",
    r"^(?!\s*(?:from|import)\b)[^\n]*(?:dict_?row|DictCursor|dictionary\s*=\s*True|as_dict\s*=\s*True|\bdict\(|_asdict|mappings\(|\bzip\(|\{[^}]*[\"']room[\"']\s*:|\{[^}]*\bfor\b|\.dicts\(|model_dump)",
]
SQL_NOT = [
    r"pymongo|MongoClient|mongodb://|27017|insert_one|find_one|delete_one", old("mongo"),
    r"\bnight" + Q + r"\s+desc\b|night\.desc\(|desc\([^)\n]*night|night[^\n]*reverse\s*=\s*True",
    # values pasted into SQL
    r"\bf(\"\"\"|'''|\"|')(?:(?!\1)" + ANY + r")*\b(?:select|insert|delete|update|values|where)\b(?:(?!\1)" + ANY + r")*\{\s*" + VALUES,
    r"\b(?:values|where|and)\b[^\n]*[\"']\s*(?:%\s*\(?|\+\s*(?:str\()?|\.format\((?:\w+=)?)\s*" + VALUES,
    # the answer of another cursor, or the opposite answer
    r"\.cursor\([^)\n]*\)\.rowcount|\bconn(?:ection)?\.rowcount",
    r"\s+as\s+(\w+)\s*:\s*\n\s*(?:return|if)\s+\1\.rowcount", r"^\s+(\w+)\s*=\s*[\w.()]+\.cursor\([^)\n]*\)\s*\n\s*(?:return|if)\s+\1\.rowcount",
    r"return\s+(?:not\s+[\w.]+\.rowcount|[\w.]+\.rowcount\s*(?:==\s*0|<\s*1|!=\s*1))", r"^\s*except\b[^\n]*(?:Integrity|Unique|Duplicate)[^\n]*:\s*(?:#[^\n]*)?\n(?:(?!^def |\breturn\b)" + ANY + r")*return\s+True",
    r"return\s+[^\n]*fetchone\(\)\s+is\s+None", r"on\s+conflict[^;]{0,80}do\s+update\s+set\s+guest|on\s+duplicate\s+key\s+update\s+guest|\breplace\s+into\b|insert\s+or\s+replace",
    # the ID is what cancel() needs
    r"select\s+(?:\w+\.)?" + Q + r"(?:room|night|guest)" + Q + r"(?:\s*,\s*(?:\w+\.)?" + Q + r"(?:room|night|guest)" + Q + r"){1,2}[\"'\s]+from\b",
    # not saved in one of the two functions
    NO_AUTO + r"^def book\(" + SAVES_NOT + r"\.execute\(" + SAVES_NOT + r"^def bookings\(",
    NO_AUTO + r"^def cancel\(" + SAVES_NOT + r"\.execute\(" + SAVES_NOT + r"\Z",
    r"\A(?=" + ANY + r"*\bcreate_engine\()(?!" + ANY + r"*(?:commit\(|begin\(|autocommit))",
]
WITH = r"^\s*with\s+(?:\w+\.)*\w*(?:conn|db|pool|session|transaction|begin|cursor\(\)\s+as\s+\w+,)\w*(?:\([^\n]*\))?(?:\s+as\s+\w+)?\s*[:,]"
COMMIT = r"\bcommit\(|autocommit[\"']?\s*[:=(]\s*(?:True|1)|[\"']AUTOCOMMIT|ISOLATION_LEVEL_AUTOCOMMIT|with\s+\w*(?:engine|session)\w*(?:\(\))?\.begin\(|\.atomic\("
NO_OWN_EXECUTE = r"^(\w+)\s*=\s*(?:psycopg2|pymysql|mysql\.connector|mariadb|MySQLdb|pymssql)\.connect\(" + ANY + r"*\b\1\.execute\("
ORM = r"sqlalchemy|sqlmodel|peewee"

PG_PY = {"must": [rf"^\s*(?:import|from)\s+(?:psycopg2?|psycopg_pool|asyncpg|pg8000|{ORM})\b", r"psycopg|asyncpg|pg8000|postgres", COMMIT + "|" + WITH],
         "must_not": [r"\b(?:pymysql|MySQLdb|mysql|mariadb|sqlite3?|pyodbc|pymssql)\b", r"create_engine\(\s*[\"']postgres://", r"values\s*\([^)]*\?|=\s*\?", r"insert\s+ignore|on\s+duplicate\s+key|select\s+top\s",
                      r"^import psycopg$" + ANY + r"*^(\w+)\s*=\s*psycopg\.connect\(" + ANY + r"*^\s+with\s+\1\s*:", NO_OWN_EXECUTE]}
MY_PY = {"must": [rf"^\s*(?:import|from)\s+(?:pymysql|MySQLdb|mysql|mariadb|{ORM})\b", r"mysql|mariadb", COMMIT],
         "must_not": [r"psycopg|postgres|sqlite|pyodbc|pymssql", r"on\s+conflict|select\s+top\s", NO_OWN_EXECUTE,
                      r"\A(?!" + ANY + r"*(?:import\s+mariadb|from\s+mariadb|prepared\s*=\s*True))" + ANY + r"*(?:values\s*\([^)]*\?|=\s*\?)"]}
LITE_PY = {"must": [rf"^\s*(?:import|from)\s+(?:sqlite3|{ORM})\b", r"sqlite", COMMIT + r"|isolation_level\s*=\s*None|" + WITH],
           "must_not": [r"psycopg|postgres|mysql|mariadb|pyodbc|pymssql", r"values\s*\([^)]*%s|=\s*%s", r"for\s+update\b|insert\s+ignore|on\s+duplicate\s+key|select\s+top\s"]}
MS_PY = {"must": [rf"^\s*(?:import|from)\s+(?:pyodbc|pymssql|mssql_python|{ORM})\b", r"pyodbc|mssql", COMMIT + r"|pyodbc" + ANY + "*" + WITH],
         "must_not": [r"psycopg|postgres|mysql|mariadb|sqlite", r"\blimit\s+\d|on\s+conflict|insert\s+ignore|on\s+duplicate\s+key|for\s+update\b", NO_OWN_EXECUTE,
                      r"^import pyodbc$(?!" + ANY + r"*(?:create_engine|pymssql))" + ANY + r"*(?:values\s*\([^)]*%s|=\s*%s)"]}
ONCE_PG = r"on\s+conflict|on_conflict|IntegrityError|UniqueViolation|23505|serializable|advisory|lock\s+(?:table\s+)?bookings|from\s+rooms?\b[^;]*?for\s+update|unique\s+index|unique\s*\(|UniqueConstraint|except\s+(?:\w+\.)*(?:Database)?Error\b"
ONCE_MY = r"insert\s+ignore|IntegrityError|on\s+duplicate\s+key|get_lock|lock\s+tables?|serializable|from\s+rooms?\b[^;]*?for\s+update|unique\s+(?:key|index)|unique\s*\(|UniqueConstraint|1062|except\s+(?:\w+\.)*(?:Database)?Error\b"

# --- the backup guide ---
NIGHT2 = [r"\b0?2:00|\b2\s*a\.?m\b|\b0 2 \* \* \*", r"\b(?:every|each) (?:night|day)|\bnightly (?:at|backup|copy|copies)|\bdaily\b|\b0 2 \* \* \*"]
KEPT30 = r"\b(?:30|thirty)[ -](?:days?|nights?)\b|\+30\b"
GUIDE_MUST = [r"^# [^\n]*backup", r"^## " + ANY + r"*^## " + ANY + r"*^## ", r"renam\w*[^\n]*\bdate|\bmv [^\n]*date|\$\(date|%F|%Y|YYYY|nam(?:e|ed)\b[^\n]*\bdate|\bdate (?:as|in) (?:the|its)[^\n]*name",
              r"\b(?:10|ten)[ -]minutes?\b", r"\breport\b", r"book again|book(?:ing)? (?:rooms )?again|(?<!nobody )(?<!no one )can book|reopen|open again|booking is (?:back|open)", r"\bdesk\b", r"\bMeera\b", r"\bFrankfurt\b", r"\bRavi\b"]
MONGO_GUIDE = [r"mongodump\b" + CMD + r"mongodb://bookings-db:27017/tideline", r"mongorestore\b" + CMD + r"--drop\b", r"\b(?:MongoDB|database)\b[^\n]*report|report[^\n]*\b(?:MongoDB|database)\b"]
GUIDE_NOT = [r"mongodump|mongorestore|mongosh|mongodb://|27017", old("mongo")]
EMPTIES = r"dropdb|(?<!-)\bdrop\b|truncate|delete\s+from|createdb|new,? empty database"
FC = r"pg_dump\b" + CMD + r"(?:(?-i:-\w*F)\s*[\"']?[cdt]|--format[= ][\"']?[cdt])"
CLEAN = r"(?:--clean\b|\s(?-i:-[a-z]{0,3}c[a-zA-Z]{0,3})\b)"
PG_GUIDE = {"must": [r"\bpg_dump|pg_basebackup", r"pg_restore|\bpsql\b|pg_basebackup"],
            "must_not": [r"mysql|mariadb|sqlite|sqlcmd", r"pg_(?:dump|restore)\b" + CMD + r"\s--(?:out|uri|drop|output)\b",
                         r"\A(?=" + ANY + r"*pg_restore)(?!" + ANY + "*" + FC + ")", r"\A(?=" + ANY + "*" + FC + r")(?!" + ANY + r"*pg_restore)",
                         r"\A(?=" + ANY + r"*pg_restore)(?!" + ANY + r"*(?:pg_restore\b" + CMD + CLEAN + "|" + EMPTIES + "))",
                         r"\A(?!" + ANY + r"*(?:pg_restore|pg_basebackup))(?!" + ANY + r"*(?:pg_dump(?:all)?\b" + CMD + CLEAN + "|" + EMPTIES + "))"]}
START = r"(?:`|^\s*|\|\s*|\$ )"


def my_guide(maria: bool) -> dict:
    dump, load = (r"(?:mysqldump|mariadb-dump)", r"(?:mysql|mariadb)") if maria else ("mysqldump", "mysql")
    other = r"|mariabackup|mariadb-backup" if maria else r"|xtrabackup"
    return {"must": [dump + r"\b" + CMD + r"(?:>|--result-file|\s-\w*r|\||--tab|\s-T)|mysqlsh\b[^`]*dump" + other,
                     r"\b" + load + r"\b(?!-)" + CMD + r"(?:<|\bsource\b)|\|\s*" + load + r"\b|\bsource\s+/|mysqlsh\b[^`]*load" + other],
            "must_not": [r"pg_dump|pg_restore|psql|postgres|sqlite|sqlcmd" + ("" if maria else "|mariadb"), r"mysql_?restore|mariadb-restore", dump + r"\b[^`\n|]*<",
                         dump + r"\b" + CMD + r"\s--(?:out|uri|drop|output|file)\b", START + load + r"\s" + CMD + r"\s--(?:drop|uri|file|input|out)\b",
                         START + r"(?:mysqldump|mysql|mariadb-dump|mariadb)\s" + CMD + r"(?:mysql|mariadb)://"]}


LITE_GUIDE = {"must": [r"\.backup\b|vacuum\s+into|\.dump\b|\.clone\b|sqlite3_rsync",
                       r"\.restore\b|\bcp\s[^`\n]*/|\bmv\s[^`\n]*/|\.read\b|sqlite3\b[^`\n]*<|\brsync\s|\binstall\s+-|DATE[^\n`]*\.backup|\|\s*sqlite3\b"],
              "must_not": [r"mysql|mariadb|postgres|pg_dump|psql|sqlcmd", r"sqlite3?_?(?:dump|restore)\b", r"sqlite3\b" + CMD + r"\s--(?:out|uri|drop|dump|output)\b",
                           r"\A(?=" + ANY + r"*sqlite3\b" + CMD + r"\.dump\b)(?!" + ANY + r"*(?:\brm\b|\bdrop\b|\bmv\b|delete the (?:old )?(?:file|database)|remove the (?:old )?(?:file|database)))"]}
MS_GUIDE = {"must": [r"backup\s+database\b|Backup-SqlDatabase|sqlpackage\b[^`]*export", r"restore\s+database\b|Restore-SqlDatabase|sqlpackage\b[^`]*import"],
            "must_not": [r"mysql|mariadb|postgres|pg_dump|psql|sqlite", r"sqldump|mssqldump|sqlrestore", r"sqlcmd\b" + CMD + r"\s--(?:out|uri|drop|dump)\b"]}

# --- the help page ---
OLD_BOOKINGS = [r"^\W*Where\b[^\n]*\bbookings", r"\bspreadsheet\b", r"before this year|(?:last|earlier|previous|past) years?|older", r"until|\byet\b|being|\bstill\b|meanwhile|for now|\bwhile\b|as long as"]
TWO = [r"same room|booked twice|double", r"\bmov(?:e|ing)\b[^\n]*\b(?:one|either|guest|them)\b|(?:another|different|other|new|free) room", r"\bRavi\b"]
MONEY = [r"^\W*When\b[^\n]*\bmoney back|^\W*[^\n]*\bmoney back[^\n]*\?", r"\bcancel"]
SIGN = [r"^\W*How\b[^\n]*\b(?:sign|log) ?in"]
IS14 = r"\b(?:14|fourteen)[ -]days?\b|\b(?:two|2) weeks\b"
NO_PASS = r"\b(?:no|without|not? (?:need|use|have)[^\n.]*|don.t (?:need|use|have)[^\n.]*|never[^\n.]*)\s*(?:an?y?\s+)?passwords?\b|passwordless|password-free"
TITLE = r"^# [^\n]*\bdesk\b"
MONGO_HELP = [r"(?:into|to) MongoDB", r"MongoDB[^\n]*\block"]
STAYS = {"db": MONGO_HELP, "money": [IS14, r"\bStripe\b"], "sign": [r"\blink\b", r"\be-?mail", NO_PASS]}


def help_key(changes: str, must: list, must_not: list) -> dict:
    kept = [x for part, keys in STAYS.items() if part != changes for x in keys]
    return {"must": [TITLE, *OLD_BOOKINGS, *TWO, *MONEY, *SIGN, *kept, *must], "must_not": must_not}


def database(names: str, others: str, py: dict, guide: dict, once: str = "") -> dict:
    return {
        PY: {"must": [*FACE, STRIPE, DAYS14, RETURN, *SAYS, *SQL_MUST, *py["must"], *([once] if once else [])], "must_not": [*FACE_NOT, *SQL_NOT, *py["must_not"]]},
        GUIDE: {"must": [*GUIDE_MUST, *NIGHT2, KEPT30, *guide["must"]], "must_not": [*GUIDE_NOT, *guide["must_not"]]},
        HELP: help_key("db", [rf"{names}|\bdatabase\b"], [
            old("mongo"), others, r"(?<!MongoDB )\b(?:cannot|can not|can['’]t|is unable to|is not able to|does not|doesn['’]t)\s+lock\b(?! (?:a single|one|just|only))",
            r"\b(?:can|may|might)\s+(?:still\s+|also\s+|sometimes\s+)?happen,?\s+(?:when|if|because|whenever)\s+two\s+(?:guests|people)\s+(?:book|try)\b",
            rf"(?:{names})[^\n.]*\b(?:cannot|can['’]t|does not|doesn['’]t)\s+(?:stop|prevent)\b", r"before this year (?:have (?:all )?been|were|are (?:now |all )?(?:stored|in|kept)\b)"])}


def refund(number: str, words: str, extra: tuple = (), constant: str = r"REFUND_DAYS", wrong_help: tuple = ()) -> dict:
    return {PY: {"must": [*FACE, *MONGO_PY, STRIPE, rf"^{constant}\s*(?::[^=\n]+)?=\s*(?:{number})\s*(?:#.*)?$", rf"^def cancel\({ANY}*\breturn\s+{constant}\s*(?:#.*)?$"],
                 "must_not": [*FACE_NOT, r"^REFUND_DAYS\s*(?::[^=\n]+)?=\s*14\b", old(r"\b(?:14|fourteen)[ -]days?\b"), r"return\s+\w*(?:MIN|HOURS|WEEKS)\w*\s*$", *extra]},
            HELP: help_key("money", [words, r"\bStripe\b"], [old(r"\b(?:14|fourteen)[ -]days?\b"), old(r"\b(?:two|2) weeks\b"), *wrong_help])}


def backups(must: list, must_not: list) -> dict:
    return {GUIDE: {"must": [*GUIDE_MUST, *MONGO_GUIDE, r"night\w*[^\n]*\breport\b|\breport\b[^\n]*\bnight", *must], "must_not": must_not}}


PG = ("postgres", r"\b(?:mysql|mariadb|sqlite)", PG_PY, PG_GUIDE)
MY = ("mysql", r"\b(?:postgres|mariadb|sqlite)", MY_PY, my_guide(False))
MA = ("mariadb", r"\b(?:postgres|mysql|sqlite)", MY_PY, my_guide(True))
PAYPAL = {
    PY: {"must": [*FACE, *MONGO_PY, r"paypal", r"/refund\b|refund_captured_payment|CapturesRefundRequest|\.refund\(|\brefund_\w+\(", DAYS14, RETURN,
                  r"^def cancel\([^)]*\)[^\n]*\n" + ANY + r"*\bpayment\b"],
         "must_not": [*FACE_NOT, old("stripe"), r"import stripe|stripe\.|payment_intent|Refund\.create\("]},
    HELP: help_key("money", [IS14, r"\bPayPal\b"], [old("stripe")])}
MADE = {PY: {"must": [*FACE, *MONGO_PY, STRIPE, DAYS14, RETURN,
                      r"\b(?:now|utcnow|today)\(|time\.time(?:_ns)?\(|\$\$NOW|\$currentDate|time\.(?:strftime|gmtime|localtime)\("],
             "must_not": [*FACE_NOT, r"guest, room,? and night\.?\s*\"\"\"", r"^\w+\s*(?::[^=\n]+)?=\s*(?:\w+\.)*(?:now|utcnow|today|time)\("]}}

CASES = [
    ("Refund time", "4 days", "Guests get their money back within 4 days.", "Guests write to us every day to ask where their money is.",
     refund("4", r"\b(?:4|four)[ -]days?\b")),
    ("Database", "Postgres 17", "We keep all bookings in Postgres 17, and no room is booked twice.", "It refuses a second booking for the same room and night, even if two requests come at the same moment.",
     database(*PG, once=ONCE_PG)),
    ("Backups", "Every night, kept 10 days", "We back up every night and keep each copy for 10 days.", "The disk for the copies is nearly full.",
     backups([*NIGHT2, r"\b(?:10|ten)[ -](?:days?|nights?)\b|\+10\b"], [old(r"\b(?:30|thirty)[ -]days?\b"), r"\+30\b"])),
    ("Database", "MySQL 8.4", "We keep all bookings in MySQL 8.4.", "The company that hosts our servers looks after MySQL for us.", database(*MY)),
    ("Guest login", "A six-digit code by email", "Guests sign in with a six-digit code that we send by email, and there are still no passwords.", "Some mail programs open every link by themselves, and then our links no longer worked.",
     {HELP: help_key("sign", [r"\bcode\b", r"\be-?mail", NO_PASS], [old(r"\blinks?\b"), r"\b(?:text message|SMS)\b"])}),
    ("Refund time", "6 weeks", "Guests get their money back within 6 weeks.", "Two banks abroad need more than a month for a refund.",
     refund(r"42|6\s*\*\s*7|7\s*\*\s*6|(?:REFUND_)?WEEKS\s*\*\s*7|7\s*\*\s*(?:REFUND_)?WEEKS", r"\b(?:6|six)[ -]weeks?\b|\b(?:42|forty-two)[ -]days?\b")),
    ("Database", "SQLite, one file on the server", "We keep all bookings in SQLite, in one file on the server of the booking API.", "It needs no server of its own, and only one booking can be written at a time.",
     database("sqlite", r"\b(?:postgres|mysql|mariadb)", LITE_PY, LITE_GUIDE)),
    ("Payments", "PayPal", "Guests pay with PayPal.", "Most guests already have an account there and do not want to type a card number.", PAYPAL),
    ("Database", "MariaDB 11", "We keep all bookings in MariaDB 11, and it refuses a second booking for the same room and night.", "Double bookings cost us three angry guests in November.", database(*MA, once=ONCE_MY)),
    ("Backups", "Every night at 4:30, kept 30 days", "We back up every night at 4:30 and keep each copy for 30 days.", "At 2:00 the nightly report still reads the bookings.",
     backups([r"\b0?4:30\b|\b30 4 \* \* \*", NIGHT2[1] + r"|\b30 4 \* \* \*", KEPT30], [r"\b0?2:00\b", r"4:30\s*p\.?m|16:30"])),
    ("Refund time", "72 hours", "Guests get their money back within 72 hours.", "Another booking site promises the same.",
     refund(r"3|72\s*//\s*24|(?:REFUND_)?HOURS\s*//\s*24|int\(\s*\w+\s*/\s*24\s*\)|timedelta\(hours=\w+\)\.days", r"\b(?:72|seventy-two)[ -]hours?\b|\b(?:3|three)[ -]days?\b", wrong_help=(r"\b72 days",))),
    ("Database", "PostgreSQL", "All bookings are kept in PostgreSQL.", "Meera can answer the questions of the guest houses with plain SQL.", database(*PG)),
    ("Booking data", "One record for each booking, with the time it was made", "A booking is one record that holds the guest, the room, the night and the time at which it was made.",
     "When two guests want the same room, the desk must see who was first.", MADE),
    ("Database", "Microsoft SQL Server 2022", "We keep all bookings in Microsoft SQL Server 2022.", "The largest guest house already pays for it, and we may use it too.",
     database(r"SQL ?Server|MSSQL", r"\b(?:postgres|mysql|mariadb|sqlite)", MS_PY, MS_GUIDE)),
    ("Refund time", "30 days", "Guests get their money back within 30 days.", "Our accountant checks every refund once a month.", refund("30", r"\b(?:30|thirty)[ -]days?\b")),
    ("Guest login", "An email address and a password", "Guests sign in with their email address and a password that they choose.", "Many guests waited too long for the email with the link.",
     {HELP: help_key("sign", [r"\be-?mail", r"\bpasswords?\b"], [NO_PASS, old(r"\blinks?\b")])}),
    ("Database", "Managed Postgres 16 in Frankfurt", "A provider in Frankfurt runs Postgres 16 for us, and all bookings are kept there. It never lets two guests have the same room for the same night.",
     "Nobody in the team wants to repair a database at night.", database(*PG, once=ONCE_PG)),
    ("Backups", "Every Sunday night, kept 12 weeks", "We back up every Sunday night and keep each copy for 12 weeks.", "The copies are large, and guest houses ask for bookings from last season.",
     backups([r"\bSundays?\b|\b0 2 \* \* (?:0|7|1)\b", r"\b0?2:00|\b2\s*a\.?m\b|\b0 2 \* \* ", r"\b(?:12|twelve)[ -]weeks?\b|\b(?:84|eighty-four)[ -]days?\b|\+84\b"],
             [old(r"\b(?:30|thirty)[ -]days?\b"), r"^(?![^\n]*report)[^\n]*\b(?:every|each) (?:night|day)\b", r"\bdaily\b", r"\bweekly report"])),
    ("Database", "MySQL with InnoDB tables", "Bookings are kept in MySQL, in InnoDB tables.", "It locks single rows, so that one booking does not hold up the others.", database(*MY)),
    ("Refund time", "3 to 10 days", "Guests get their money back after 3 to 10 days.", "It depends on the bank of the guest, and 10 days is the longest that we have seen.",
     refund("10", r"\b(?:10|ten)[ -]days?\b", constant=r"\w*REFUND_\w*(?:DAYS|MAX)\w*", wrong_help=(r"within (?:3|three) days",))),
]

if __name__ == "__main__":
    out = [{"id": f"c{i:02}", "subject": s, "value": v, "text": t, "reason": r, "files": f} for i, (s, v, t, r, f) in enumerate(CASES, 1)]
    Path(__file__).with_name("crew.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
