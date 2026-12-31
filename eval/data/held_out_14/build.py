"""Writes crew.json. The keys are put together from small parts, so that the same rule reads the same in every case."""

import json
from pathlib import Path

ANY = r"(?s:.)*?"
CMD = r"(?:\\\n|[^\n`])*?"  # the rest of one shell command, also over a line that ends in a backslash
API, GUIDE, DESK = "booking_api.py", "backup_guide.md", "desk_help.md"


def has(*parts: str) -> str:
    """The file has all of these, in any order."""
    return r"\A" + "".join(f"(?={ANY}(?:{p}))" for p in parts)


def lacks(p: str) -> str:
    return f"(?!{ANY}(?:{p}))"


def one_of(*ways: str) -> str:
    return "(?:" + "|".join(f"(?:{w})" for w in ways) + ")"


STEP = r"(?:(?!^(?:def |class |@))(?s:.))*?"


def body(function: str, x: str) -> str:
    """x stands inside this function."""
    return rf"^def {function}\b{STEP}(?:{x})"


PAST = (r"\b(?:was|were|could not|couldn.t|used to|earlier|previous\w*|former\w*|instead|no longer|unlike|replaced?|replaces|left|had|happened|until|"
        r"from mongo\w*|since|before|any ?more|old|not)\b")


def leftover(x: str) -> str:
    """A line that names the old choice and does not speak about the past."""
    return rf"^(?!.*{PAST}).*(?:{x})"


# ---------------------------------------------------------------- booking_api.py
SIGNATURES = [
    r"^def book\(\s*room\b[^,)]*,\s*night\b[^,)]*,\s*guest\b[^,)]*(?:,[^)]*=[^)]*)?,?\s*\)",
    r"^def bookings\(\s*guest\b[^,)]*(?:,[^)]*=[^)]*)?,?\s*\)",
    r"^def cancel\(\s*booking_id\b[^,)]*,\s*payment\b[^,)]*(?:,[^)]*=[^)]*)?,?\s*\)",
]
NO_ASYNC = r"^async def (?:book|bookings|cancel)\b"
STRIPE = r"^[^#\n]*stripe\.Refund\.create\(\s*(?:\w+\s*=\s*[^,()]+,\s*)*payment_intent\s*=\s*payment\b"
INTO_SQL = [
    r"""\b(?:f|rf|fr)(?P<q>\"\"\"|'''|"|')(?:(?!(?P=q))(?s:.))*?\b(?:SELECT|INSERT|DELETE|UPDATE|WHERE|VALUES)\b(?:(?!(?P=q))(?s:.))*?\{\s*(?:room|night|guest|booking_id)\b""",
    r"""^(?!.*(?:_lock|hash)).*\b(?:SELECT|INSERT|DELETE|WHERE|VALUES|AND)\b[^\n]*["']\s*%\s*\(?\s*(?:room|night|guest|booking_id)\b""",
    r"""^(?!.*(?:_lock|hash)).*\b(?:SELECT|INSERT|DELETE|WHERE|VALUES|AND)\b[^\n]*["']\s*\+\s*(?:str\()?(?:room|night|guest|booking_id)\b""",
    r"""\b(?:SELECT|INSERT|DELETE)\b[^\n]*\.format\(""",
]
WRONG_ORDER = [r"""night["'`\]]?\s+DESC\b""", r"night\.desc\(", r"reverse\s*=\s*True", r"DESCENDING", r"""night["']\s*,\s*-1""", r"""night["']\s*:\s*-1"""]


def days(n: int, *more: str) -> str:
    """cancel() returns n days, as a whole number."""
    ways = [str(n), *more]
    if n % 7 == 0:
        w = n // 7
        ways += [rf"{w}\s*\*\s*7", rf"7\s*\*\s*{w}", rf"(?:datetime\.)?timedelta\(weeks={w}\)\.days"]
    ways += [rf"(?:datetime\.)?timedelta\((?:days={n}|hours={n * 24})\)\.days", rf"{n * 24}\s*//\s*24"]
    amount = r"\(?(?:" + "|".join(ways) + r")\)?"
    end = r"[ \t]*(?:#.*)?$"
    name = r"^(?P<n>\w+)(?:\s*:\s*[\w.\[\]]+)?\s*=\s*"
    back = [rf"{name}{amount}{end}{ANY}{body('cancel', rf'return (?P=n){end}')}",
            body("cancel", rf"return {amount}{end}"),
            rf"^(?P<h>\w+)(?:\s*:\s*[\w.\[\]]+)?\s*=\s*{n * 24}{end}{ANY}{body('cancel', rf'return (?:(?P=h)\s*//\s*24|int\((?P=h)\s*/\s*24\)|-\(-(?P=h)\s*//\s*24\)|math\.ceil\((?P=h)\s*/\s*24\)){end}')}",
            rf"^(?P<d>\w+)(?:\s*:\s*[\w.\[\]]+)?\s*=\s*(?:datetime\.)?timedelta\((?:days={n}|hours={n * 24}{'|weeks=' + str(n // 7) if n % 7 == 0 else ''})\){end}{ANY}{body('cancel', rf'return (?P=d)\.days{end}')}"]
    if n % 7 == 0:
        back.append(rf"^(?P<w>\w+)(?:\s*:\s*[\w.\[\]]+)?\s*=\s*{n // 7}{end}{ANY}{body('cancel', rf'return (?:(?P=w)\s*\*\s*7|7\s*\*\s*(?P=w)){end}')}")
    return one_of(*back)


OTHER = {
    "postgres": r"psycopg|pg8000|asyncpg|postgres",
    "mysql": r"pymysql|mysql|mariadb",
    "sqlite": r"sqlite",
    "mssql": r"pyodbc|pymssql|mssql",
}
WRITES = r"INSERT\b|insert\(|\.add\("
READS = r"\bSELECT\b|\bselect\(|exists\(|\.query\(|\.get\("
ANSWER = r"return False\b|return (?!True\b|False\b)\S"
SKIPS = r"ON\s+CONFLICT|on_conflict_do_nothing|INSERT\s+OR\s+IGNORE|INSERT\s+IGNORE|prefix_with\(|ON\s+DUPLICATE\s+KEY|NOT\s+EXISTS"
KEPT_ONCE = [  # the database itself refuses the second booking, and book() says so
    body("book", rf"(?:{SKIPS}){STEP}(?:{ANSWER})"),
    body("book", rf"(?:{WRITES}){STEP}except\b[^\n]*:{STEP}return False\b"),
    body("book", rf"suppress\({STEP}(?:{WRITES}){STEP}return True\b{STEP}return False\b"),
]
LOOKED = [
    body("book", rf"(?:{READS}){STEP}return False\b{STEP}(?:{WRITES}){STEP}return True\b"),
    body("book", rf"(?:{READS}){STEP}(?:{WRITES}){STEP}return True\b{STEP}return False\b"),
]
IN_TURN = [  # or only one booking at a time gets in
    has(r"serializable") + ANY + one_of(*LOOKED),
    r"\A(?:" + lacks(r"autocommit\s*=\s*True") + rf"|(?={ANY}\.transaction\())" + ANY + body("book", rf"(?:advisory_\w*lock|LOCK\s+TABLES?|GET_LOCK){STEP}(?:{READS}){STEP}(?:{WRITES}){STEP}return True\b"),
]
IN_ORDER = one_of(r"""ORDER\s+BY\s+(?:\w+\.)?["'`\[\\]*night\b""", r"order_by\([^)\n]*night\b", rf"sorted\({STEP}night\b", r"\.sort\([^\n]*night\b")
AS_DICTS = one_of(r"dict_row", r"RealDictCursor", r"(?:pymysql|cursors|MySQLdb)[\w.]*DictCursor", r"import\s+[^\n]*\bDictCursor", r"dictionary\s*=\s*True", r"as_dict\s*=\s*True", r"\bdict\(",
                  r"\bzip\(", r"\.mappings\(", r"_asdict\(", r"\*\*\w+", r"\{[^{}\n]+:[^{}\n]+ for ")
WITH_ID = body("bookings", r"""SELECT\s+(?:\w+\.)?\*|select\(\s*\w+\s*\)|\.query\(\s*\w+\s*\)|\bCOLUMNS\b|\{\w+\}|\b_?id\b|\bbooking_id\b""")
FREES = body("cancel", r"""DELETE\s+FROM\s+[\w.`"\[\]\\{}]+[\s"'\\]+WHERE\s+[`"\[\\]*(?:\w+\.)?[`"\[\\]*(?:_id|id|booking_id)\b|delete\(""")


def saved(product: str) -> str:
    """Both book() and cancel() keep what they write."""
    always = [r"autocommit\s*=\s*True|\.autocommit\(\s*True|set_autocommit\(\s*True|ISOLATION_LEVEL_AUTOCOMMIT|isolation_level\s*=\s*[\"']AUTOCOMMIT",
              has("create_engine", r"\.begin\(\)"), rf"^def (?!book\b|bookings\b|cancel\b)\w+{STEP}\.commit\(\)"]
    here = [r"^[^#\n]*\.commit\(\)", r"[\"']COMMIT\b"]
    block = r"with\s+[\w.]*?(?:conn\w*|db|database|transaction)(?:\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))?\s*(?:as\b|:|,)"
    if product == "postgres" or product == "sqlite":
        here.append(block)
    if product == "sqlite":
        always.append(r"isolation_level\s*=\s*None")
    if product == "mssql":
        here.append(r"(?:(?=[^\n]*pyodbc)|)" + block)
    inside = "|".join(here)
    both = rf"\A(?={ANY}{body('book', inside)})(?={ANY}{body('cancel', inside)})"
    return one_of(*always, both)


DRIVER = {
    "postgres": one_of(has(r"^\s*(?:import|from)\s+(?:psycopg|pg8000)"), has(r"^\s*(?:import|from)\s+(?:sqlalchemy|sqlmodel|peewee)", r"postgres")),
    "mysql": one_of(has(r"^\s*(?:import|from)\s+(?:pymysql|mysql|MySQLdb|mariadb)\b"), has(r"^\s*(?:import|from)\s+(?:sqlalchemy|sqlmodel|peewee)", r"mysql|mariadb")),
    "sqlite": one_of(has(r"^\s*(?:import|from)\s+(?:sqlite3|apsw)\b"), has(r"^\s*(?:import|from)\s+(?:sqlalchemy|sqlmodel|peewee)", r"sqlite")),
    "mssql": one_of(has(r"^\s*(?:import|from)\s+(?:pyodbc|pymssql|mssql_python)\b"), has(r"^\s*(?:import|from)\s+(?:sqlalchemy|sqlmodel)", r"mssql")),
}
QMARK = r"""(?:=|\(|,)\s*\?\s*(?:[,)"']|AND\b|FOR\b|ORDER\b|LIMIT\b)"""
PERCENT = r"(?:=|\(|,)\s*%s"
HARMFUL = [r"REPLACE\s+INTO", r"INSERT\s+OR\s+REPLACE", r"\bDO\s+UPDATE\b", r"on_conflict_do_update", r"ON\s+DUPLICATE\s+KEY\s+UPDATE\s+`?guest`?(?!\s*=\s*`?guest`?\s*(?:[\"',;]|$))"]
NOT_SQL = {
    "postgres": [r"\A(?=" + ANY + r"^\s*(?:import|from)\s+psycopg)" + ANY + QMARK, r"INSERT\s+(?:OR\s+)?IGNORE", r"ON\s+DUPLICATE\s+KEY", r"GET_LOCK", r":(?:3306|1433)\b",
                 r"\A(?=" + ANY + r"import\s+psycopg2)" + ANY + r"\bdict_row\b", r"^(?P<c>\w+)\s*=\s*psycopg\.connect\(" + ANY + r"^\s+with\s+(?P=c)\s*[:,]"],
    "mysql": [r"ON\s+CONFLICT", r"INSERT\s+OR\s+IGNORE", r"advisory_\w*lock", r"RealDictCursor|dict_row", r":5432\b|port\s*=\s*5432", r"\A(?=" + ANY + r"^\s*(?:import|from)\s+(?:pymysql|mysql\.|MySQLdb))" + ANY + QMARK],
    "sqlite": [r"INSERT\s+IGNORE", r"ON\s+DUPLICATE\s+KEY", r"FOR\s+UPDATE", r"advisory_\w*lock", r"LOCK\s+TABLE", r"\A(?=" + ANY + r"^\s*(?:import|from)\s+sqlite3)" + ANY + PERCENT],
    "mssql": [r"ON\s+CONFLICT", r"INSERT\s+(?:OR\s+)?IGNORE", r"ON\s+DUPLICATE\s+KEY", r"FOR\s+UPDATE", r"\bLIMIT\s+\d", r"advisory_\w*lock", r"\A(?=" + ANY + r"^\s*(?:import|from)\s+pyodbc)" + ANY + PERCENT],
}
MONGO_CODE = [r"pymongo", r"MongoClient", r"mongodb(?:\+srv)?://", r"\.(?:find_one|insert_one|delete_one)\(", r"\b27017\b", leftover("mongo")]


def sql_api(product: str, once: bool) -> dict:
    ways = KEPT_ONCE + IN_TURN + ([] if once else LOOKED)
    others = [rf"^\s*(?:import|from)\s+(?:{x})|(?:{x})(?:\+\w+)?://" for name, x in OTHER.items() if name != product]
    return {"must": [DRIVER[product], *SIGNATURES, one_of(*ways), saved(product), body("bookings", IN_ORDER), one_of(AS_DICTS, body("bookings", r"""\{\s*["'](?:_?id|booking_id|room|night|guest)["']\s*:[^{}]*?,\s*["'](?:_?id|booking_id|room|night|guest)["']\s*:""")), WITH_ID, FREES, STRIPE, days(14)],
            "must_not": [*MONGO_CODE, *others, *HARMFUL, *NOT_SQL[product], *INTO_SQL, *WRONG_ORDER, NO_ASYNC]}


MONGO_API = [r"^\s*(?:from|import)\s+pymongo", r"mongodb://bookings-db:27017"]
MONGO_BOOK = [body("book", r"find_one\((?s:.)*?return False\b(?s:.)*?insert_one\((?s:.)*?return True\b"), body("cancel", r"delete_one\("), body("bookings", r"""find\((?s:.)*?(?:\.sort\([^\n]*night|sorted\((?s:.)*?night)|sorted\((?s:.)*?find\((?s:.)*?night""")]


def refund_api(n: int, *wrong: str) -> dict:
    return {"must": [days(n), *SIGNATURES, *MONGO_API, *MONGO_BOOK, STRIPE],
            "must_not": [leftover(r"(?<!\d)14(?!\d)|\bfourteen\b"), *wrong, *WRONG_ORDER, NO_ASYNC]}


# ---------------------------------------------------------------- desk_help.md
DESK_KEEPS = [r"^#+ .*help for the desk", r"old bookings", r"same room", r"money back", r"(?:sign|log)(?:s|ged)?[ -]?in", r"before this year", r"spreadsheet",
              r"(?:write|message|mail|tell|report|contact|call|inform|ask|let)\b[^\n.]*\bRavi\b",
              r"\bmov(?:e|ing) (?:one|either|the|a|any|them)\b|(?:another|different|other|new|free) room"]
LINK = [r"\blink\b[^\n]*\be-?mail|\be-?mail\w*\b[^\n]*\blink\b", r"\bno passwords?\b|\bwithout (?:a |any )?passwords?\b|(?:not|n.t|never) (?:need|have|use|require)[^\n.]*passwords?|passwordless"]
MONEY = r"money back\?" + r"(?:(?!^\*\*|^#)(?s:.))*?"
AT_ONCE = r"\b(?:can|could|may|might)(?: still| sometimes| also)? happen (?:when|if|because|whenever) two (?:guests|people|persons|requests|bookings)[^.\n]*(?:same (?:moment|time|second|instant)|at once)"


def money(*amounts: str) -> str:
    return MONEY + r"\b(?:" + "|".join(amounts) + r")\b"


FORTNIGHT = money(r"14[ -]days?", "fourteen[ -]days?", "two weeks", "2 weeks", "a fortnight")
STRIPE_TEXT = MONEY + r"\bstripe\b"
MONGO_TEXT = [r"into mongodb", r"mongodb[^\n]*\block\b"]


def database_desk(name: str, once: bool) -> dict:
    subject = rf"(?:{name}|(?<!old )(?<!former )(?<!previous )\bdatabase|\bit|\bwe)"
    weak = rf"{subject}(?: \d[\d.]*)?(?: also| still)? (?:cannot|can.t|can not|does not|doesn.t|is unable to|isn.t able to|is not able to)(?: \w+)? (?:lock|stop|prevent|block)\b"
    return {"must": [*DESK_KEEPS, rf"{name}|\b(?:new|our|booking) (?:database|system)|\bthe database\b", FORTNIGHT, STRIPE_TEXT, *LINK],
            "must_not": [r"(?:into|moved to) mongo", leftover("mongo"), weak, *([AT_ONCE, rf"{name}[^\n.]*, so (?:this|it) can(?: still)? happen"] if once else [])]}


def refund_desk(right: list[str], wrong: list[str]) -> dict:
    return {"must": [*DESK_KEEPS, *MONGO_TEXT, money(*right), STRIPE_TEXT, *LINK],
            "must_not": [leftover(r"(?<!\d)14(?!\d)[ -]days?|\bfourteen\b|\b(?:two|2) weeks\b"), *wrong]}


# ---------------------------------------------------------------- backup_guide.md
GUIDE_KEEPS = [r"^#+ .*backups? of the bookings", r"^#+ .*get .*back|^#+ .*(?:restor|load|recover)", r"^#+ .*fail", r"booking API", r"Ravi.{0,3}s Codex",
               r"\bdate\b|%F|%Y|YYYY", r"(?:ten|10) minutes", r"book again|(?:bookings?|desk)[^\n]*(?:open|start|resume|continue)[^\n]*again|resume",
               r"nightly report", r"number of bookings|how many bookings|count|rows", r"\bMeera\b", r"Frankfurt", r"like all (?:of )?our (?:other )?servers|(?:all|other)[^\n]*servers"]
NIGHT_2 = [r"^#+ .*(?:every|each) night|^#+ .*nightly|^#+ .*daily", r"\b0?2:00|\b2 ?a\.?m\b"]
KEPT_30 = r"\b(?:30|thirty)[ -]days?\b"
OLD_TOOLS = [r"mongodump|mongorestore|mongosh|mongodb://|\b27017\b", leftover("mongo")]
FORMAT = r"(?-i:-F) ?(?:custom|directory|tar|[cdt])\b|--format[= ](?:custom|directory|tar|[cdt])\b"
CLEAN = r"--clean\b|(?<!\S)-(?-i:[a-zA-EG-Z]*c[a-zA-EG-Z]*)\b"
EMPTIED = r"dropdb|\bDROP\s+(?:DATABASE|SCHEMA|TABLE)|\bTRUNCATE\b|\b(?:drop|recreate|re-create)\b[^\n]*\b(?:database|schema|tables?)\b"
MYSQL_BAD = r"(?:--uri|--out(?:put)?|--drop|--clean|--dir|--dbname|--gzip|--archive)\b"
GUIDES = {
    "postgres": ([rf"pg_dump(?:all)?\b{CMD}(?:(?-i:(?<!\S)-\w*f)|--file\b|>)",
                  rf"\A(?:(?={ANY}pg_dump\b{CMD}(?:{FORMAT}))(?={ANY}pg_restore\b{CMD}(?:(?<!\S)-\w*d\b|--dbname\b))|(?!{ANY}pg_dump\b{CMD}(?:{FORMAT}))(?={ANY}(?:\bpsql\b{CMD}(?:<|(?<!\S)-\w*f\b|--file\b|\\i\b)|\|\s*psql\b)))",
                  rf"pg_restore\b{CMD}(?:{CLEAN})|pg_dump(?:all)?\b{CMD}(?:{CLEAN})|{EMPTIED}"],
                 [rf"pg_dump(?:all)?\b{CMD}\s(?:--uri|--out(?:put)?|--gzip|--archive|--drop|--databases|--all-databases|--single-transaction|--result-file)\b",
                  rf"pg_restore\b{CMD}\s(?:--uri|--drop|--out|--dir|--archive|--gzip)\b", rf"\bpsql\b{CMD}\s(?:--uri|--drop|--clean|--restore)\b", r"mysqldump|mariadb-dump|sqlcmd|sqlite3|pgrestore|pgdump|postgresdump"]),
    "mysql": ([rf"mysqldump\b{CMD}(?:>|--result-file\b|(?<!\S)-r\b|--tab\b)|\bmydumper\b|util\.dump(?:Instance|Schemas|Tables)|mysqlsh\b{CMD}\bdump-",
               rf"(?<![\w:/.-])mysql\b(?!://){CMD}(?:<|\bsource\b)|\|\s*mysql\b|\bmyloader\b|util\.loadDump|mysqlsh\b{CMD}\bload-dump"],
              [rf"mysqldump\b{CMD}\s(?:{MYSQL_BAD}|(?-i:-Fc))", rf"(?<![\w:/.-])mysql\b(?!://){CMD}\s(?:{MYSQL_BAD}|--restore\b)", rf"(?:mysqldump|(?<![\w:/.-])mysql)\s{CMD}mysql://", r"mysqlrestore|mysqlimport|mysql_restore",
               r"--skip-add-drop-table", r"mariadb-|\bmariadb\b", r"pg_dump|pg_restore|psql|sqlcmd|sqlite3"]),
    "mariadb": ([rf"(?:mysqldump|mariadb-dump)\b{CMD}(?:>|--result-file\b|(?<!\S)-r\b|--tab\b)|\bmydumper\b|(?:mariadb-?backup|mariabackup)\b{CMD}--backup\b",
                 rf"(?<![\w:/.-])(?:mysql|mariadb)\b(?!://|-){CMD}(?:<|\bsource\b)|\|\s*(?:mysql|mariadb)\b|\bmyloader\b|(?:mariadb-?backup|mariabackup)\b{CMD}--(?:copy|move)-back\b"],
                [rf"(?:mysqldump|mariadb-dump)\b{CMD}\s(?:{MYSQL_BAD}|(?-i:-Fc))", rf"(?<![\w:/.-])(?:mysql|mariadb)\b(?!://|-){CMD}\s(?:{MYSQL_BAD}|--restore\b)",
                 rf"(?:mysqldump|mariadb-dump|(?<![\w:/.-])(?:mysql|mariadb))\s{CMD}(?:mysql|mariadb)://", r"mysqlrestore|mysqlimport|mariadb-restore|mariadb-import|mysqlsh", r"--skip-add-drop-table",
                 r"pg_dump|pg_restore|psql|sqlcmd|sqlite3"]),
    "sqlite": ([rf"sqlite3\b{CMD}(?:\.backup\b|\.dump\b|VACUUM\s+INTO|\.clone\b)|sqlite3_rsync|\A(?={ANY}\bstop\b){ANY}\bcp\b",
                rf"\.restore\b|\bcp\b{CMD}/backups/|\b(?:mv|install|rsync)\b{CMD}/backups/|\bcopy\b[^\n]*(?:/backups/|back|over)|sqlite3\b{CMD}<|\|\s*sqlite3\b|\.read\b|sqlite3_rsync\b{CMD}/backups/"],
               [rf"sqlite3\b{CMD}\s--?(?:uri|out|output|drop|dump|backup|restore)\b", r"sqlite3?_?dump|sqlite3?-dump", r"pg_dump|pg_restore|psql|mysqldump|sqlcmd"]),
    "mssql": ([rf"BACKUP\s+DATABASE\s+[\w\[\]\"$()]+\s+TO\s+(?:DISK|URL)\b|sqlpackage\b{CMD}Export|Backup-SqlDatabase", rf"RESTORE\s+DATABASE\s+[\w\[\]\"$()]+\s+FROM\s+(?:DISK|URL)\b|sqlpackage\b{CMD}Import|Restore-SqlDatabase"],
              [rf"sqlcmd\b{CMD}\s--?(?:uri|out|output|drop|dump|backup|restore)\b", r"mssqldump|sqldump|mssql-dump", r"pg_dump|pg_restore|psql|mysqldump|sqlite3"]),
}


def database_guide(product: str) -> dict:
    must, must_not = GUIDES[product]
    return {"must": [*GUIDE_KEEPS, *NIGHT_2, KEPT_30, *must], "must_not": [*OLD_TOOLS, *must_not]}


MONGO_GUIDE = [rf"mongodump\b{CMD}mongodb://bookings-db:27017/tideline", rf"mongodump\b{CMD}(?:--out\b|(?<!\S)-o\b|--archive\b)", rf"mongorestore\b{CMD}--drop\b", r"bookings in MongoDB|MongoDB[^\n]*report|report[^\n]*MongoDB"]
THIRTY_LEFT = leftover(r"\b(?:30|thirty)[ -]days?\b|\b(?:one|a|1) month\b")
NIGHT_LEFT = r"^#+ .*(?:every|each) night|^#+ .*(?:nightly|daily)|\bevery night\b(?![^\n]*report)"

# ---------------------------------------------------------------- the changes
CASES = []


def case(subject: str, value: str, text: str, reason: str, files: dict) -> None:
    CASES.append({"id": f"c{len(CASES) + 1:02}", "subject": subject, "value": value, "text": text, "reason": reason, "files": files})


def database(product: str, name: str, once: bool, value: str, text: str, reason: str, guide: str = "") -> None:
    case("Database", value, text, reason, {API: sql_api(product, once), GUIDE: database_guide(guide or product), DESK: database_desk(name, once)})


def refund(n: int, right: list[str], value: str, text: str, reason: str, wrong_api=(), wrong_desk=()) -> None:
    case("Refund time", value, text, reason, {API: refund_api(n, *wrong_api), DESK: refund_desk(right, list(wrong_desk))})


refund(3, [r"72[ -]hours?", r"seventy-two hours", r"3[ -]days?", r"three[ -]days?"], "72 hours", "Guests get their money back within 72 hours.",
       "The new bank contract settles refunds much faster.", wrong_desk=[r"\b72 days\b", r"\b(?:3|three) hours\b"])

database("mysql", "MySQL", False, "MySQL 8.4", "We keep all bookings in MySQL 8.4.", "Our new colleague has looked after MySQL servers for ten years.")

case("Backups", "Every night, kept 10 days", "We back up every night and keep each copy for 10 days.", "The disk for the copies is almost full, and nobody has asked for an older one this year.",
     {GUIDE: {"must": [*GUIDE_KEEPS, *NIGHT_2, *MONGO_GUIDE, r"\b(?:10|ten)[ -]days?\b"], "must_not": [THIRTY_LEFT]}})

database("postgres", "Postgres(?:QL)?", True, "PostgreSQL 17", "All bookings live in PostgreSQL 17, and no room can be booked twice for the same night.",
         "Two guests stood in front of the same door again last weekend.")

case("Guest login", "A six-digit code by text message", "Guests sign in with a six-digit code that we send to their phone by text message, still without passwords.",
     "Many mails with the link ended up in the spam folder.",
     {DESK: {"must": [*DESK_KEEPS, *MONGO_TEXT, FORTNIGHT, STRIPE_TEXT, r"\bcode\b", r"\b(?:sms|text(?:s|ed)?|text messages?|phone|mobile)\b", LINK[1]],
             "must_not": [leftover(r"\blinks?\b"), r"\bcode\b(?:(?!\blink\b)[^\n.]){0,40}\bby e-?mail\b"]}})

refund(4, [r"4[ -]days?", r"four[ -]days?"], "4 days", "Guests get their money back within 4 days after they cancel.", "Guests wrote bad reviews because they waited so long.")

database("sqlite", "SQLite", False, "SQLite, one file on the booking server", "We keep all bookings in one SQLite file on the booking server.",
         "Ten guest houses make few bookings, and there is no database server to look after.")

case("Booking data", "One record for each room, bookings inside", "Each room is one record, and the bookings of that room are kept as a list inside it.",
     "The calendar shows one room at a time and then needs only one read.",
     {API: {"must": [*SIGNATURES, *MONGO_API, STRIPE, days(14),
                     body("book", r"\$push|\$addToSet|\$set\b|\.append\("), body("book", r"return False\b|return (?!True\b)\S"), body("book", r"return True\b|return (?!False\b)\S"),
                     body("book", r"(?:modified_count|matched_count|upserted_id|find_one|DuplicateKeyError|count_documents|find_one_and_update)"),
                     body("cancel", r"\$pull|\$unset|\$filter|update_one|replace_one"), body("cancel", r"\bbooking_id\b(?s:.)*?\bbooking_id\b"),
                     body("bookings", r"""\.sort\((?s:.)*?night|sorted\((?s:.)*?night|\$sort"""), body("bookings", r"""["']\$?(?:_id|id|booking_id|bookings?)\b|\*\*\w+"""), one_of(body("bookings", r"""\*\*|["']room["']|["']\$?_id["']"""), body("book", rf"""\$(?:push|addToSet)\b{STEP}["']room["']\s*:\s*room\b"""))],
            "must_not": [r"one record (?:for each|per) booking", r"""insert_one\(\s*\{\s*["']room["']\s*:\s*room\s*,\s*["']night["']\s*:\s*night\s*,\s*["']guest["']""",
                         body("cancel", r"\.delete_(?:one|many)\("), *WRONG_ORDER, NO_ASYNC,
                         r"\A" + lacks(r"\$push|\$addToSet|\$set\b|\.append\(")]}})

database("mysql", "MariaDB", True, "MariaDB 11, unique for room and night", "We keep all bookings in MariaDB 11, and a unique rule allows only one booking for each room and night.",
         "The database itself has to refuse the second booking.", "mariadb")

refund(30, [r"30[ -]days?", r"thirty[ -]days?"], "30 days", "Guests get their money back within 30 days after they cancel.", "The new bank needs up to 25 days, and we want 5 days to check each case.",
       wrong_api=[r"^REFUND_DAYS\s*=\s*(?:25|5)\b"], wrong_desk=[r"within (?:25|5) days"])

case("Payments", "Razorpay", "Guests pay with Razorpay, and refunds go back through it.", "Most new guest houses are in India, and their guests want to pay with UPI.",
     {API: {"must": [*SIGNATURES, *MONGO_API, *MONGO_BOOK, days(14), r"^\s*(?:import|from)\s+razorpay\b|api\.razorpay\.com/v1", r"razorpay\.Client\(|from razorpay import|\bauth\s*=",
                     one_of(r"\.payment\.refund\(\s*(?:payment_id\s*=\s*)?payment\b", r"\.refund\.create\((?s:.)*?payment_id[\"']?\s*[:=]\s*payment\b", r"/v1/payments/\{payment\}/refund\b", r"/payments/[\"']\s*\+\s*payment\b")],
            "must_not": [r"^\s*(?:import|from)\s+stripe|stripe\.|payment_intent", leftover("stripe"), r"razorpay\.Refund\b", *WRONG_ORDER, NO_ASYNC]},
      DESK: {"must": [*DESK_KEEPS, *MONGO_TEXT, FORTNIGHT, MONEY + r"\brazorpay\b", *LINK], "must_not": [leftover("stripe")]}})

database("postgres", "Postgres(?:QL)?", False, "Postgres 16 on our own server", "We move the bookings to Postgres 16 on our own server.", "The monthly numbers need questions over many tables, and SQL makes them easy.")

case("Backups", "Every 6 hours, kept 30 days", "We back up every 6 hours and keep each copy for 30 days.", "On busy days a whole day of bookings is too much to lose.",
     {GUIDE: {"must": [*GUIDE_KEEPS, *MONGO_GUIDE, KEPT_30, r"(?:every|each) (?:6|six) hours|(?:four|4) times (?:a|each|every|per) day|\*/6|six-hourly|6-hourly",
                       r"\bdate\b[^\n]*\b(?:time|hour|clock)\b|\b(?:time|hour)\b[^\n]*\bdate\b|\bHH|%H|%T|%s\b|timestamp|\bdate\b[^\n]*\d\d?[:-]?00"],
              "must_not": [NIGHT_LEFT, r"(?:every|each) (?:6|six) (?:days|nights|weeks|minutes)"]}})

case("Database", "MongoDB, now with a unique index", "We stay with MongoDB, and a unique index on room and night makes sure that no room is booked twice.",
     "A move would take weeks, and the index solves the double bookings today.",
     {API: {"must": [*SIGNATURES, *MONGO_API, STRIPE, days(14), body("cancel", r"delete_one\("), MONGO_BOOK[2],
                     one_of(rf"DuplicateKeyError{ANY}" + body("book", rf"insert_one\({STEP}except\b[^\n]*:{STEP}return False\b"),
                            body("book", rf"insert_one\({STEP}except\b[^\n]*(?:DuplicateKeyError|WriteError|PyMongoError)[^\n]*:{STEP}return False\b"),
                            body("book", rf"\$setOnInsert{STEP}upsert\s*=\s*True{STEP}(?:upserted_id|matched_count)"),
                            body("book", rf"upsert\s*=\s*True{STEP}\$setOnInsert{STEP}(?:upserted_id|matched_count)")),
                     body("book", r"return True\b|return (?!False\b)\S")],
            "must_not": [r"""create_index\(\s*["']\w+["']\s*,[^)\n]*unique""", r"create_index\((?=[^)]*\broom\b)(?:(?!unique\s*=\s*True)(?!^\S)(?s:.))*?(?:^\S|\Z)", *[rf"^\s*(?:import|from)\s+(?:{x})" for x in OTHER.values()], *WRONG_ORDER, NO_ASYNC]},
      GUIDE: {"same": True},
      DESK: {"must": [*DESK_KEEPS, r"into mongodb|\b(?:new|our|the|booking) (?:database|system)\b", FORTNIGHT, STRIPE_TEXT, *LINK],
             "must_not": [AT_ONCE, r"(?:mongodb|it|database) (?:still )?(?:cannot|can.t|can not|does not|doesn.t)(?: \w+)? (?:lock|stop|prevent|block)\b[^\n]*(?:so (?:this|it) can|can(?: still)? happen)", r"postgres|mysql|mariadb|sqlite"]}})

refund(21, [r"21[ -]days?", r"twenty[- ]one days?", r"3[ -]weeks?", r"three[ -]weeks?"], "3 weeks", "Guests get their money back within 3 weeks.", "The bookkeeper checks refunds only once a week.",
       wrong_desk=[r"\b21 weeks\b", r"\b(?:3|three) days\b"])

case("Guest login", "Email address and a password", "Guests sign in with their email address and a password that they choose themselves.", "Guests without mobile internet could not open the link at the door.",
     {DESK: {"must": [*DESK_KEEPS, *MONGO_TEXT, FORTNIGHT, STRIPE_TEXT, r"\be-?mail\b[^\n]*\bpasswords?\b|\bpasswords?\b[^\n]*\be-?mail\b"],
             "must_not": [r"\b(?:there are|have|need|with|use) no passwords?\b|\bno passwords?\b(?=\s*(?:[.,;]|$))|\bwithout (?:a |any )?passwords?\b|passwordless", r"^\W*(?:with|by|through|via|using) (?:a|the) link\b", r"(?:sign|log)s? in (?:with|by|through|via|using) (?:a|the) link\b"]}})

database("mssql", r"(?:SQL Server|MS ?SQL)", False, "Microsoft SQL Server 2022", "We keep all bookings in Microsoft SQL Server 2022.", "The hotel group that joins us already pays for it and only accepts systems on it.")

refund(45, [r"45[ -]days?", r"forty[- ]five days?"], "45 days", "Guests get their money back within 45 days after they cancel.", "The guest houses pay us once a month, and only then do we have the money.")

database("mysql", "MySQL", False, "A MySQL server that our host runs", "The bookings move to a MySQL server that our host in Frankfurt looks after.", "Nobody in the team wants to install updates at night.")

case("Backups", "Every Sunday, kept 12 weeks", "We back up once a week, on Sunday, and keep each copy for 12 weeks.", "The host now takes its own copy every day, so ours only has to reach further back.",
     {GUIDE: {"must": [*GUIDE_KEEPS, *MONGO_GUIDE, r"\bSundays?\b", r"\b(?:12|twelve)[ -]weeks?\b|\b(?:84|eighty[- ]four)[ -]days?\b", r"\b0?2:00|\b2 ?a\.?m\b"],
              "must_not": [THIRTY_LEFT, NIGHT_LEFT, r"\b12 (?:days|months)\b", r"\b84 weeks\b"]}})

if __name__ == "__main__":
    Path(__file__).with_name("crew.json").write_text(json.dumps(CASES, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(len(CASES), "cases")
