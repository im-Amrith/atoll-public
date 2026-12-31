"""What the crew's agents are asked, and how the Critic checks them with code. Nothing here reads or writes the database.

The model proposes. This file decides whether an answer has the right shape, and whether a file may count as brought in line.
"""

import ast
import difflib
import json
import re
import textwrap

from . import hosted
from .hosted import TEXT, _inside, _object
from .redact import redact

LONGEST = 6000  # characters of a work file
TOOLS = ("edit_file", "find_decision", "try_action", "ask_agent", "ask_person", "confirm_change")

WORK = _object(
    out_of_date={"type": "array", "items": _object(line={"type": "integer"}, why=TEXT)},
    plan={"type": "array", "items": TEXT},
    new_file={"type": "array", "items": TEXT},
    calls={"type": "array", "items": _object(tool={"type": "string", "enum": list(TOOLS)}, why=TEXT, to=TEXT, text=TEXT)})
WORK_RULES = (
    "You are {name}, one of several AI agents in a small team. You keep one file: {file}. A person of the team changed a decision. "
    "Bring your file in line with it, and with nothing else. <brief> is what Atoll told you, <file> is your file with line numbers, "
    "<before> is what you did so far and what came back.\n"
    "out_of_date: the lines that no longer fit the new decision, each with the reason in at most 12 words. plan: 1 to 4 short steps. "
    "calls: the tools you use now, in order. why: the reason in at most 12 words, for people who watch.\n"
    "edit_file: put the whole new file in new_file, one line after the other, without line numbers, and leave text empty. Leave new_file empty if you do not edit now. Change every line that depends on the old decision: names, commands, code, imports, comments and "
    "what the text says about how things behave. If the brief has usual_forms, use exactly these forms. The new choice may work differently, so do not just swap the name: use its own usual commands and code, which you know, and make sure "
    "that what the decision promises really happens, also when two people act at the same moment. Looking whether something is there and then adding it are two steps, and SELECT … FOR UPDATE locks no row that does not exist yet. Let the database refuse the second one in one step, such as INSERT … ON CONFLICT (columns) DO NOTHING in Postgres or INSERT IGNORE in MySQL, and say in a comment which rule the table needs. Never write a password or a user name, so no -U, -u or user=. Use the names in names_to_keep exactly, also those of tables and folders in your file, and give the server and the database in every command that needs them. Keep every other line, heading, function name, constant with its unit, and "
    "parameter exactly as it is, and keep every instruction, each of sentences_to_keep, who to call or write to when something goes wrong, and every other thing that is only mentioned, such as a report. Do not mention the old choice any more.\n"
    "find_decision: text is a question about what the team decided. "
    "ask_agent: to is the name of another agent, text is one question that only that agent can answer. Use it when your file says that another agent keeps something you need, such as an address, and then edit in your next turn. "
    "Never ask for commands or code that you know yourself, and never when questions_left is 0. "
    "try_action: if your new file makes people or programs delete, empty or overwrite data, you must check that step once with this tool, before confirm_change. text is the step in one plain sentence. "
    "Skip it if the file has no such step. If the answer is ask, keep the step in the file but say in the file that a person must agree first.\n"
    "ask_person: text is what a person must decide, only if you cannot go on. "
    "confirm_change: your file is now in line. Call it last, in the same list, after edit_file.\n"
    "When turns_left is 1, finish now with what you know. Leave to and text empty where they are not needed. Do not repeat a call that already worked. Answer with JSON on a single line, without spaces between its parts.")

ANSWER = _object(answer=TEXT)
ANSWER_RULES = ("You are {name}, an AI agent in a small team. Another agent asks you something about your work. Answer in at most 40 words, only from <brief> and <file>. "
                "If it is not there, say that you do not know.")

HOLDS = _object(holds={"type": "string", "enum": ["yes", "no"]}, why=TEXT)
HOLDS_RULES = (
    "You are {name}, an AI agent in a small team. A person changed a decision. <card> is another decision that was built on the old one. "
    'holds is "yes" if the team can keep <card> exactly as it is worded, now that <now> is in force. It is "no" if its words became wrong or cannot be done any more. '
    "A card may hold although its first reason is gone. why: one short sentence.")

CHECKED = _object(problems={"type": "array", "items": _object(quote=TEXT, why=TEXT)}, verdict={"type": "string", "enum": ["pass", "fail"]})
CHECK_RULES = (
    "You are the Critic. You check the work of another AI agent. A decision changed from <before> to <now>. <old_file> was in line with <before>. "
    "<new_file> should be in line with <now>, and must otherwise say and do the same as <old_file>. "
    "Look for: something that still depends on the old choice, code or commands that cannot work with the new choice, a step or a fact that was lost or invented, "
    "a change that the decision does not ask for (a report, a person or a place that is only mentioned is not part of the decision), and code or text that does not really do what <now> promises. problems: each with a short quote from the new file and the reason in at most 20 words. "
    'Text that tells people what to do or whom to write to if something goes wrong all the same is right, also when it should not happen any more. '
    'Leave out matters of taste and things that were already so in the old file. verdict: "fail" only if there is a real problem, else "pass".')

WARNED = " Atoll asked for one addition: the new file says that a person must agree before a step that is hard to undo. That is right and not a problem."

CARD_CHECK_RULES = (
    "You are the Critic. Another AI agent says that <card> can stay as it is worded, although the decision it was built on changed from <before> to <now>. "
    'problems: what in the words of <card> is wrong or impossible under <now>, each with a short quote from the card and the reason. An old reason that no longer counts is not a problem. verdict: "fail" only if there is one, else "pass".')


def numbered(text: str) -> str:
    return "\n".join(f"{n:>3} {x}" for n, x in enumerate(text.split("\n"), 1)).replace("</", "<\\/")


def _bad(why: str):
    raise hosted.Failed("another shape: " + why)


def work(ask, name: str, file: str, text: str, brief: dict, before: list[dict]) -> dict:
    """One turn of an agent. Only the known tools, only the right shape."""
    said = ask(WORK_RULES.format(name=name, file=file), f"<brief>\n{_inside(brief)}\n</brief>\n<file>\n{numbered(text)}\n</file>\n<before>\n{_inside(before)}\n</before>", WORK, 2200)
    if not all(isinstance(said.get(k), list) for k in ("out_of_date", "plan", "new_file", "calls")) or not all(isinstance(x, str) for x in said["new_file"]):
        _bad("lists")
    if "\x00" in str(said) or "\\x00" in repr(said["new_file"]):
        _bad("a null character")
    new = textwrap.dedent("\n".join(said["new_file"])).strip("\n")  # a model sometimes copies the space after the line numbers
    lines = len(text.split("\n"))
    found = [{"line": x["line"], "why": x["why"][:160]} for x in said["out_of_date"][:40]
             if isinstance(x, dict) and type(x.get("line")) is int and 1 <= x["line"] <= lines and isinstance(x.get("why"), str)]
    calls = []
    for x in said["calls"][:8]:
        if not isinstance(x, dict) or x.get("tool") not in TOOLS or not all(isinstance(x.get(k), str) for k in ("why", "to", "text")):
            _bad("a call")
        if x["tool"] == "edit_file":
            x["text"] = new and new + "\n"
        if x["tool"] in ("edit_file", "find_decision", "try_action", "ask_agent", "ask_person") and not x["text"].strip():
            _bad("a call without its text")
        calls.append({"tool": x["tool"], "why": " ".join(x["why"].split())[:160], "to": x["to"].strip()[:80], "text": x["text"][:LONGEST + 1]})
    if not calls:
        _bad("no call")
    return {"out_of_date": found, "plan": [" ".join(x.split())[:160] for x in said["plan"][:4] if isinstance(x, str) and x.strip()], "calls": calls}


def answer(ask, name: str, brief: dict, text: str, question: str) -> str:
    said = ask(ANSWER_RULES.format(name=name), f"<brief>\n{_inside(brief)}\n</brief>\n<file>\n{_inside(text)}\n</file>\n<question>{_inside(question)}</question>", ANSWER, 160).get("answer")
    if not isinstance(said, str) or not said.strip():
        _bad("no answer")
    return " ".join(said.split())[:500]


def holds(ask, name: str, card: dict, before: list, now: list) -> tuple[bool, str]:
    said = ask(HOLDS_RULES.format(name=name), f"<before>{_inside(before)}</before>\n<now>{_inside(now)}</now>\n<card>{_inside(card)}</card>", HOLDS, 120)
    if said.get("holds") not in ("yes", "no") or not isinstance(said.get("why"), str):
        _bad("holds")
    return said["holds"] == "yes", " ".join(said["why"].split())[:200]


def verdict(ask, rules: str, words: str) -> list[str]:
    """The model's part of the check. An empty list means that it passed."""
    said = ask(rules, words, CHECKED, 500)
    if said.get("verdict") not in ("pass", "fail") or not isinstance(said.get("problems"), list):
        _bad("verdict")
    if said["verdict"] == "pass":
        return []
    found = [f"“{' '.join(x['quote'].split())[:100]}”: {' '.join(x['why'].split())[:200]}" for x in said["problems"][:5]
             if isinstance(x, dict) and isinstance(x.get("quote"), str) and isinstance(x.get("why"), str)]
    return found or ["The Critic's model found a problem and did not say which."]


def check_file(ask, before: list, now: list, old: str, new: str, warned: bool = False) -> list[str]:
    found = verdict(ask, CHECK_RULES + (WARNED if warned else ""), f"<before>{_inside(before)}</before>\n<now>{_inside(now)}</now>\n<old_file>\n{_inside(old)}\n</old_file>\n<new_file>\n{_inside(new)}\n</new_file>")
    # code insists that these names stay, so a line that names them is no reason to refuse. The two parts of the Critic must not contradict each other
    keep = _people(old)
    return [x for x in found if not any(re.search(rf"^“[^”]*\b{re.escape(n)}\b", x) for n in keep)]


def check_card(ask, before: list, now: list, card: dict) -> list[str]:
    return verdict(ask, CARD_CHECK_RULES, f"<before>{_inside(before)}</before>\n<now>{_inside(now)}</now>\n<card>{_inside(card)}</card>")


# The Critic's first part: plain code

_SMALL = {"every", "with", "from", "that", "this", "they", "have", "each", "only", "first", "then", "than", "into", "kept", "keep", "days", "week", "month", "night", "hour", "minute"}
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)[\s-]*(%|[a-zA-Z]+)?")


def marks(value: str, other: str) -> list[re.Pattern]:
    """What gives a choice away in a file: its names, also inside longer words such as mongodump, and its numbers with their unit.
    Leaves out what the other choice has too."""
    out, there = [], other.casefold()
    for word in re.findall(r"[^\W\d_]{4,}", value):
        w = word.casefold()
        stem = w.removesuffix("db") if len(w) > 6 else w
        if w not in _SMALL and stem not in there:
            out.append(re.compile(re.escape(stem), re.I))
    for number, unit in _NUMBER.findall(value):
        unit = unit.casefold().rstrip("s")
        if not re.search(rf"(?<!\d){re.escape(number)}(?!\d)[\s-]*{re.escape(unit)}", other, re.I):
            # also the other way round, as in REFUND_DAYS = 14
            out.append(re.compile(rf"(?<![\d.]){re.escape(number)}[\s-]*{re.escape(unit)}|{re.escape(unit)}[a-z]*\W{{1,4}}{re.escape(number)}(?![\d.])" if unit else rf"(?<![\d.]){re.escape(number)}(?![\d.])", re.I))
    return out


def _shape(tree: ast.AST) -> list[tuple[str, list[str]]]:
    return [(x.name, [a.arg for a in x.args.args]) for x in ast.walk(tree) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]


_USER = re.compile(r"""\buser(?:name)?\s*=\s*["']?(?!os\b|env|settings|config|getenv)[a-z_]\w*|\s-[uU]\s*[a-z_]\w*|://\w+@""")


def addresses(text: str) -> list[str]:
    """The servers and databases that a file reaches: "mongodb://bookings-db:27017/tideline" and MongoClient("…").tideline."""
    found = re.findall(r"""\w+://([\w.-]+)(?::\d+)?(?:/([\w-]+))?(?:["']\)\.(\w+))?""", text)
    return list(dict.fromkeys(x for row in found for x in row if x))


_DO = "add ask call check compare copy delete empty keep load look move rename restart restore send start stop tell wait write".split()


def _asks(text: str) -> list[str]:
    """What the text tells people to do: verbs that begin a sentence, a step or a part of one."""
    plain = re.sub(r"`[^`]*`", " ", "\n".join(re.sub(r"^\s*\d+\.\s*", "", x) for x in text.split("\n") if not x.startswith(("#", "**"))))
    first = [(re.match(r"\s*(?:please\s+)?([A-Za-z]+)", x, re.I) or ["", ""])[1].lower() for x in re.split(r"[.,;:!?\n]|\band\b|\bthen\b", plain)]
    return [v for v in dict.fromkeys(first) if v in _DO]


def still_said(name: str, old: str, before: str, now: str) -> list[str]:
    """Sentences that tell people to do something and do not name the old choice, in a line that has to change."""
    if not name.endswith(".md"):
        return []
    stale = marks(before, now)
    lines = [x for x in old.split("\n") if any(m.search(x) for m in stale) and "`" not in x and not x.startswith(("#", "**"))]
    return [s for x in lines for s in re.split(r"(?<=[.!?])\s+", x) if _asks(s) and not any(m.search(s) for m in stale)]


def _people(text: str) -> list[str]:
    """Names of people and places: words with a capital letter inside a sentence, outside of commands and headings."""
    plain = re.sub(r"`[^`]*`", " ", "\n".join(x for x in text.split("\n") if not x.startswith(("#", "**"))))
    return list(dict.fromkeys(re.findall(r"(?<=[a-z,] )([A-Z][a-z]{2,})\b", plain)))


def check_with_code(name: str, old: str, new: str, before: str, now: str) -> list[str]:
    """Reasons why this file cannot be in line. before and now are the values of the decision. Never proves that it is right."""
    out, stale, fresh = [], marks(before, now), marks(now, before)
    if len(new) > LONGEST or not new.strip():
        return ["The file is empty or too long."]
    if redact(new) != new:
        out.append("The file holds something that looks like a password or a key.")
    left = [f"line {n}: {x.strip()[:80]}" for n, x in enumerate(new.split("\n"), 1) if any(m.search(x) for m in stale)]
    if left:
        out.append(f"The old choice, {before}, is still there in " + "; ".join(left[:4]) + ".")
    if gone := [x for x in addresses(old) if not re.search(rf"(?<![\w-]){re.escape(x)}(?![\w-])", new)]:
        out.append("The old file reaches " + " and the database ".join(addresses(old)) + ", and that did not change. The new file must use exactly these names. Missing: " + ", ".join(gone) + ".")
    elif len(names := addresses(old)) == 2:  # a server and its database: a new command that names one needs the other, or it runs on the wrong computer
        half = [x for x in re.findall(r"`([^`\n]+)`", new) if f"`{x}`" not in old and re.search(rf"(?<![\w-]){re.escape(names[1])}(?![\w-])", x) and names[0] not in x]
        if half:
            out.append(f"This command does not say on which server it works, {names[0]}: " + half[0][:100])
    if (m := _USER.search(new)) and not _USER.search(old):
        out.append(f"The file names a user name that nobody gave: {m.group(0).strip()[:60]}. Leave it out, or read it from the settings.")
    was = any(m.search(old) for m in stale)
    if was and fresh and name.endswith(".md") and not any(m.search(new) for m in fresh):
        out.append(f"The new choice, {now}, appears nowhere in the file.")
    if not .5 < len(new) / max(1, len(old)) < 2.2:
        out.append("The file became much shorter or longer than it was.")
    if name.endswith(".py"):
        try:
            tree = ast.parse(new)
        except (SyntaxError, ValueError) as error:
            return [*out, f"The file is not valid Python: {getattr(error, 'msg', 'error')} in line {getattr(error, 'lineno', '?')}."]
        if missing := [f"{n}({', '.join(a)})" for n, a in _shape(ast.parse(old)) if (n, a) not in _shape(tree)]:
            out.append("Other programs call these functions, and they are gone or changed: " + ", ".join(missing) + ".")
        def constants(x):
            return {t.id for n in x.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and t.id.isupper()}
        if gone := constants(ast.parse(old)) - constants(tree):
            out.append(f"Other programs may read {sorted(gone)[0]}. Keep this name and its unit, and change only its value.")
        out += _names(tree) + _races(old, new)
    else:
        same = [x for x in old.split("\n") if x.strip() and not any(m.search(x) for m in stale)]
        there, was_there, lost = new.split("\n"), old.split("\n"), []
        fresh_lines = [x for x in there if x.strip() and x not in was_there]
        for x in same:
            if x not in there and not x.startswith(("#", "**")):
                if like := difflib.get_close_matches(x, fresh_lines, 1, .6):
                    fresh_lines.remove(like[0])  # one new line stands for one old line
                else:
                    lost.append(x)
        if lost:  # a line may get other words. Whether they are right is for the Critic's model
            out.append("A line that has nothing to do with the change is lost: “" + lost[0][:80] + "”.")
        gone = [v for v in _asks(old) if not re.search(rf"\b{v}\b", new, re.I)]
        gone += [x for x in _people(old) if not any(m.search(x) for m in stale) and not re.search(rf"\b{re.escape(x)}\b", new)]
        said = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n", old) if any(re.search(rf"\b{re.escape(g)}\b", x, re.I) for g in gone) and not x.startswith(("#", "**"))]
        if gone:  # with the sentence itself, because the agent may no longer have it in front of it
            out.append(f"The file no longer says: “{' '.join(dict.fromkeys(said))[:260]}”. Keep what it tells people to do ({', '.join(gone)}), also when it is needed less often now, for example after “If it still happens:”.")
        numbers = [h for x in same for h in lengths(x)]
        if [h for h in numbers if h not in lengths(new)]:
            out.append("A length of time that has nothing to do with the change is gone or different.")
        if before.strip() and (says := [x for x in old.split("\n") if before in x and x.replace(before, now) in new.split("\n") and re.search(r"\b(cannot|can’t|can't|does not|never|not)\b", x)]):
            out.append(f"This line still says about {now} what was true for {before}: “{says[0][:90]}”. Say how it is now.")
        if was and (need := [h for h in lengths(now) if h not in lengths(new)]):
            out.append(f"The new length of time is not in the file: {need[0]} hours, from “{now}”.")

        def heads(text):
            return [x for x in text.split("\n") if x.startswith(("#", "**"))]
        if len(heads(new)) < len(heads(old)):  # one may change its words, when the change is about it
            out.append("A heading is gone: " + next((x for x in heads(old) if x not in new), "")[:80])
    return out


# What an agent may confirm at all. In the first drill the Critic's model passed commands that do not exist. So an agent confirms only what the
# code below knows how to check. It finds known mistakes and proves nothing. Everything else is not refused, but goes to a person together with the agent's version.

_OPTIONS_PG = {"-h", "-d", "-f", "-F", "-p", "-c", "-Fc", "-Fd", "-Ft", "-Fp", "--host", "--dbname", "--file", "--format", "--port", "--clean", "--if-exists", "--no-owner", "--create", "--single-transaction"}
_OPTIONS_MY = {"-h", "-P", "-e", "--host", "--port", "--databases", "--single-transaction", "--result-file", "--add-drop-table", "--database", "-D"}
_KNOWN = {  # a database that runs on a server of one's own, its drivers and its commands
    "postgres": ({"psycopg", "psycopg2"}, {x: _OPTIONS_PG for x in ("pg_dump", "pg_restore", "psql")}),
    "mysql": ({"mysql", "pymysql", "MySQLdb"}, {x: _OPTIONS_MY for x in ("mysqldump", "mysql")}),
    "mariadb": ({"mariadb", "mysql", "pymysql"}, {x: _OPTIONS_MY for x in ("mariadb-dump", "mariadb", "mysqldump", "mysql")}),
}
_PLAIN = {"contextlib", "datetime", "os", "uuid", "typing"}
_HOURS = {"hour": 1, "day": 24, "week": 168}
_WORDS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())} | {"twenty": 20, "twenty-one": 21, "thirty": 30, "forty-eight": 48, "sixty": 60, "ninety": 90}
_LENGTH = re.compile(rf"\b(\d+|{'|'.join(sorted(_WORDS, key=len, reverse=True))})[\s-]+(hour|day|week)s?\b", re.I)


def lengths(text: str) -> list[int]:
    """Every length of time in a text, in hours: "14 days", "two weeks"."""
    return [(int(n) if n.isdigit() else _WORDS[n.lower()]) * _HOURS[unit.lower()] for n, unit in _LENGTH.findall(text)]


def product(value: str) -> str:
    """The plain name of a database that this file knows, or "". "Supabase (hosted Postgres)" is not plain: its address is another one."""
    m = re.fullmatch(r"\s*(postgres(?:ql)?|mysql|mariadb)(?:\s+(?:version\s+)?\d+(?:\.\d+)?)?\s*\.?\s*", value, re.I)
    return m.group(1).lower().replace("postgresql", "postgres") if m else ""


def cannot_check(name: str, old: str, new: str, before: str, now: str) -> str:
    """Why no code can say that this version is right, or ""."""
    if new == old:
        return "" if not any(m.search(old) for m in marks(before, now)) else "The file still says the old thing."
    known = _KNOWN.get(product(now))
    if name.endswith(".py"):
        return _code(ast.parse(old), ast.parse(new), known, now)
    for span in re.findall(r"`([^`\n]+)`", new):
        if f"`{span}`" in old or _same_command(span, old):
            continue
        for part in re.split(r"\s*(?:\||&&|;)\s*", span):
            words = re.sub(r"[<>]+\s*\S+", " ", part).split()
            if not words or known is None or words[0] not in known[1]:
                return f"Atoll does not know the command “{part[:80]}”, so it cannot check it."
            if odd := [w for w in words[1:] if w.startswith("-") and w.split("=")[0] not in known[1][words[0]]]:
                return f"Atoll does not know the option {odd[0][:40]} of {words[0]}, so it cannot check it."
    dump, load = re.search(r"pg_dump[^`]*", new), "pg_restore" in new
    if dump and load != bool(re.search(r"-F\s*[cdt]\b|--format[= ]\s*[cdt]", dump.group(0))):
        return "The backup and the command that loads it again do not fit together: pg_restore needs a copy that was made with -Fc or -Fd, and psql needs plain text."
    if dump and not re.search(r"--clean\b|\s-c\b", dump.group(0) + (re.search(r"pg_restore[^`]*", new) or [""])[0]):
        return "The copy would be loaded on top of what is there. Use pg_restore with --clean --if-exists, or pg_dump with --clean for a plain text copy."
    if dump and re.search(r"-F\s*d\b|--format[= ]\s*d", dump.group(0)) and not re.search(r"\s-f\s|--file", dump.group(0)):
        return "pg_dump writes a folder (-Fd) only with -f and the name of the folder, not with >."
    return ""


def _same_command(span: str, old: str) -> bool:
    """The same command with another path, such as /backups/DATE_TIME for /backups/DATE."""
    def bare(x):
        return re.sub(r"/backups/\S+", "/backups/", x)
    return bare(span) in {bare(x) for x in re.findall(r"`([^`\n]+)`", old)}


def _code(old: ast.Module, new: ast.Module, known, now: str) -> str:
    def constants(tree):
        return {t.id: ast.unparse(x.value) for x in tree.body if isinstance(x, ast.Assign) for t in x.targets if isinstance(t, ast.Name) and t.id.isupper()}

    def rest(tree):  # everything but the constants and the words in between
        class Bare(ast.NodeTransformer):
            def visit_Expr(self, x):
                return None if isinstance(x.value, ast.Constant) else self.generic_visit(x)
        kept = [x for x in tree.body if not (isinstance(x, ast.Assign) and all(isinstance(t, ast.Name) and t.id.isupper() for t in x.targets))]
        return [ast.unparse(Bare().visit(ast.parse(ast.unparse(x)))) for x in kept if not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant))]
    was, are = constants(old), constants(new)
    for name, value in are.items():
        if was.get(name) == value:
            continue
        unit = re.search(r"(HOUR|DAY|WEEK)S?$", name)
        hours = lengths(now)
        if name not in was or not unit or not value.isdigit() or len(set(hours)) != 1 or int(value) * _HOURS[unit.group(1).lower()] != hours[0]:
            return f"Atoll cannot check that {name} = {value[:40]} means “{now[:60]}”."
    a, b = rest(old), rest(new)
    if a == b:
        return ""
    if known is None:
        return "This change needs new code, and Atoll has no way to check that it is right. Nobody has run it."
    modules = {(y.name if isinstance(x, ast.Import) else x.module or "").split(".")[0] for x in ast.walk(new) if isinstance(x, (ast.Import, ast.ImportFrom)) for y in x.names}
    had = {(y.name if isinstance(x, ast.Import) else x.module or "").split(".")[0] for x in ast.walk(old) if isinstance(x, (ast.Import, ast.ImportFrom)) for y in x.names}
    if odd := modules - had - known[0] - _PLAIN:
        return f"Atoll does not know the library {sorted(odd)[0]}, so it cannot check the code that uses it."
    if money := _money(old, new):
        return f"It has new code that moves money: “{money}”. That always goes to a person."
    if money := _money(new, old):
        return f"A line that moves money is gone: “{money}”. It has to stay as it was."
    return _database(old, new, "postgres" if known is _KNOWN["postgres"] else "mysql")


_WRITES = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.I)


_ON_CONNECTION = {"cursor", "commit", "rollback", "close", "autocommit"}
_ON_CURSOR = {"execute", "executemany", "fetchone", "fetchall", "fetchmany", "rowcount", "close"}
_ON_ERROR = {"errno", "pgcode", "sqlstate", "args", "errors", "err", "extras", "cursors", "connector", "UniqueViolation", "IntegrityError", "Error", "RealDictCursor", "DictCursor", "errorcode", "ER_DUP_ENTRY"}


def _unknown_names(f, connections: set[str], three: bool) -> str:
    """Something that these libraries do not have. Agents invented cursor.all() and connection.rowcount."""
    on_connection = _ON_CONNECTION | ({"execute", "transaction"} if three else set())
    for x in ast.walk(f):
        if not isinstance(x, ast.Attribute) or ast.unparse(x).startswith("stripe."):
            continue
        ok = on_connection if isinstance(x.value, ast.Name) and x.value.id in connections else _ON_CONNECTION | _ON_CURSOR | _ON_ERROR | {"connect", "transaction", "append"}
        if x.attr not in ok:
            return f"uses {ast.unparse(x)[-60:]}, which this library does not have or Atoll does not know. Use only execute, fetchone, fetchall and rowcount."
    return ""


def _database(old: ast.Module, new: ast.Module, kind: str) -> str:
    """What is wrong or cannot be checked in code that talks to Postgres or MySQL. Written after a tester found that the Critic's model can miss every one of these."""
    def functions(tree):
        return {x.name: x for x in ast.walk(tree) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))}
    src, was, before = ast.unparse(new), functions(old), ast.unparse(old)
    tables, columns = set(re.findall(r"\bdb\.(\w+)\.\w+\(", before)), set(re.findall(r"insert_one\(\{(.*?)\}\)", before))
    columns = {c for x in columns for c in re.findall(r"'(\w+)':", x)}
    three = bool(re.search(r"^(import psycopg$|from psycopg[ .]|import psycopg\.)", src, re.M))
    connections = {t.id for x in ast.walk(new) if isinstance(x, ast.Assign) and isinstance(x.value, ast.Call) and ast.unparse(x.value.func).endswith("connect") for t in x.targets if isinstance(t, ast.Name)}
    connections |= {x.optional_vars.id for n in ast.walk(new) if isinstance(n, ast.With) for x in n.items if isinstance(x.optional_vars, ast.Name) and re.search(r"conn|connect", ast.unparse(x.context_expr)) and "cursor" not in ast.unparse(x.context_expr)}
    if "psycopg2.extras" in src and not re.search(r"^(import psycopg2\.extras|from psycopg2)", src, re.M):
        return "psycopg2.extras is used and never imported."
    if odd := [n for n, ok in (("row_factory", three), ("cursor_factory", "psycopg2" in src), ("dictionary=True", kind == "mysql"), ("ON CONFLICT", kind == "postgres"), ("INSERT IGNORE", kind == "mysql"), ("ON DUPLICATE KEY", kind == "mysql")) if n in src and not ok]:
        return f"{odd[0]} does not belong to this database or library."
    if kind == "mysql" and any(isinstance(x, ast.Call) and ast.unparse(x.func).endswith("connect") and x.args for x in ast.walk(new)):
        return "The connection to MySQL needs names for its values, such as host=…, database=…."
    auto = bool(re.search(r"autocommit\s*=\s*True|autocommit\(True\)", src))
    for name, f in functions(new).items():
        text, there = ast.unparse(f), ast.unparse(was[name]) if name in was else ""
        if text == there:
            continue
        calls = [x for x in ast.walk(f) if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in ("execute", "executemany")]
        queries = []
        for x in calls:
            if not x.args or not isinstance(x.args[0], ast.Constant) or not isinstance(x.args[0].value, str):
                return f"{name}() puts its SQL together itself. Use one fixed text with %s, and give the values apart from it."
            sql, values = x.args[0].value, x.args[1] if len(x.args) > 1 else None
            queries.append((x.lineno, sql))
            if isinstance(x.func.value, ast.Name) and x.func.value.id in connections and not three:
                return f"{name}() calls execute on the connection. This library needs a cursor for that."
            if sql.count("%s") != (len(values.elts) if isinstance(values, (ast.Tuple, ast.List)) else 0):
                return f"{name}(): the number of %s and of values is not the same, or it cannot be seen. Write the values as a tuple in the call."
            if found := [t for t in re.findall(r"\b(?:FROM|INTO|UPDATE)\s+[`\"]?(\w+)", sql, re.I) if t not in tables]:
                return f"{name}() uses the table {found[0]}. The old file calls it {', '.join(sorted(tables))}."
            if (m := re.match(r"\s*INSERT\s+(?:IGNORE\s+)?INTO\s+\S+\s*\(([^)]*)\)", sql, re.I)) and not columns <= {c.strip(' `"') for c in m.group(1).split(",")}:
                return f"{name}() does not save everything that the old one saved: {', '.join(sorted(columns))}."
        for old_word, new_word in (("insert_one", "INSERT"), ("delete_one", "DELETE"), (".find(", "SELECT")):
            if old_word in there and not any(q.lstrip().upper().startswith(new_word) for _, q in queries):
                return f"{name}() has no {new_word} any more."
        writes = [n for n, q in queries if _WRITES.match(q)]
        commits = [x.lineno for x in ast.walk(f) if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "commit"]
        for at in writes if not auto else ():
            after = min((n for n in commits if n > at), default=None)
            if after is None or any(isinstance(x, ast.Return) and at < x.lineno < after for x in ast.walk(f)):
                return f"{name}() does not save its change for certain. Call commit() before it returns, or connect with autocommit=True."
        if odd := _unknown_names(f, connections, three):
            return f"{name}() {odd}"
        if "insert_one" in there:
            looks = re.search(r"\.rowcount|RETURNING", text)
            caught = re.search(r"UniqueViolation|IntegrityError|1062|23505|DuplicateKey", text)
            quiet = re.search(r"ON CONFLICT|INSERT IGNORE|ON DUPLICATE", text)
            if not (looks if quiet else looks or caught) or all(isinstance(x.value, ast.Constant) and x.value.value is True for x in ast.walk(f) if isinstance(x, ast.Return)):
                return f"{name}() must say False if somebody has the room. Look at rowcount after the INSERT."
            if wrong := _counts(f, connections, three):
                return f"{name}() {wrong}"
        if ".sort(" in there and not any(re.search(r"ORDER\s+BY\s+[`\"]?night[`\"]?\s*(ASC\s*)?;?\s*$", q, re.I) for _, q in queries):
            return f"{name}() has to give the earliest night first: ORDER BY night."
        if f.returns and "dict" in ast.unparse(f.returns) and not re.search(r"dict_row|DictCursor|dictionary=True|\bdict\(|\{", text) and not re.search(r"connect\([^\n]*(dict_row|DictCursor)|cursor\((dictionary=True|[^\n]*DictCursor)", src):
            return f"{name}() promises dicts, and this library gives plain rows unless it is told otherwise."
    return ""


def _counts(f, connections: set[str], three: bool) -> str:
    """rowcount and fetchone have to belong to the INSERT itself. In the third drill a new, empty cursor was asked, which always says no."""
    def is_insert(x):
        return isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "execute" and bool(x.args) and isinstance(x.args[0], ast.Constant) and str(x.args[0].value).lstrip().upper().startswith("INSERT")
    runs = [x for x in ast.walk(f) if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "execute"]
    for x in ast.walk(f):
        if not isinstance(x, ast.Attribute) or x.attr not in ("rowcount", "fetchone"):
            continue
        who, last = x.value, None
        if three and is_insert(who):
            continue
        if isinstance(who, ast.Name) and who.id not in connections:
            spots = [(r.lineno, r) for r in runs if isinstance(r.func.value, ast.Name) and r.func.value.id == who.id]
            spots += [(a.lineno, a.value) for a in ast.walk(f) if isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == who.id for t in a.targets) and (three or not is_insert(a.value))]
            last = max((s for s in spots if s[0] <= x.lineno), key=lambda s: s[0], default=(0, None))[1]
        if not is_insert(last):
            return f"asks {ast.unparse(x)}, and that does not belong to the INSERT. " + ("Write made = db.execute(…), then return made.rowcount == 1." if three else "Use the cursor that ran the INSERT.")
    for x in ast.walk(f):
        if isinstance(x, ast.Compare) and "rowcount" in ast.unparse(x) and (type(x.ops[0]), ast.unparse(x.comparators[0])) not in ((ast.Eq, "1"), (ast.Gt, "0"), (ast.GtE, "1"), (ast.NotEq, "0"), (ast.Eq, "0"), (ast.Lt, "1")):
            return f"compares {ast.unparse(x)}, which does not say whether the room was free. Use rowcount == 1."
    if any(isinstance(x, ast.Return) and x.value is not None and re.fullmatch(r"\S+\.rowcount (== 0|< 1)", ast.unparse(x.value)) for x in ast.walk(f)):
        return "says True when the room was taken. Use rowcount == 1."
    return ""


HINTS = {
    "postgres": "Python: psycopg.connect(\"host=… dbname=…\", autocommit=True, row_factory=dict_row), then db.execute(\"… %s …\", (value,)). To see whether the room was free: made = db.execute(\"INSERT … ON CONFLICT (…) DO NOTHING\", (…)), then return made.rowcount == 1. "
                "Commands: pg_dump -h HOST -d DATABASE -Fd -f FOLDER, and pg_restore --clean --if-exists -h HOST -d DATABASE FOLDER",
    "mysql": "Python: mysql.connector.connect(host=…, database=…, autocommit=True), then cursor = db.cursor(dictionary=True) and cursor.execute(\"… %s …\", (value,)), with cursor.rowcount after INSERT IGNORE. "
             "Commands: mysqldump -h HOST --single-transaction DATABASE > FILE.sql, and mysql -h HOST DATABASE < FILE.sql",
    "mariadb": "Python: mysql.connector.connect(host=…, database=…, autocommit=True), then cursor = db.cursor(dictionary=True) and cursor.execute(\"… %s …\", (value,)), with cursor.rowcount after INSERT IGNORE. "
               "Commands: mariadb-dump -h HOST --single-transaction DATABASE > FILE.sql, and mariadb -h HOST DATABASE < FILE.sql",
}  # house rules for the agents: forms that Atoll can check


_MONEY = re.compile(r"refund|charge|payout|payment|transfer|capture|\bpay\b", re.I)


def _money(old: ast.Module, new: ast.Module) -> str:
    """A new call that pays, charges or refunds."""
    def calls(tree):
        return [ast.unparse(x) for x in ast.walk(tree) if isinstance(x, ast.Call) and _MONEY.search(ast.unparse(x.func))]
    was = calls(old)
    return next((x[:120] for x in calls(new) if x not in was), "")


def asks_first(old: str, new: str) -> bool:
    """Does a line that is new say that a person decides first?"""
    was = old.split("\n")
    return any(re.search(r"\b(person|owner|somebody|someone)\b.*\b(agree|approv|allow|confirm|ok)|\b(ask|approval|permission)\b", x, re.I) for x in new.split("\n") if x not in was)


_LOOK = re.compile(r"\bSELECT\b|\bfind(?:_one)?\(|\bget_item\(|\bquery\(")
_ADD = re.compile(r"\bINSERT\b|\binsert(?:_one)?\(|\bput_item\(")
_ONE_STEP = re.compile(r"ON CONFLICT\s*(?:\(|ON CONSTRAINT)|ON DUPLICATE KEY|INSERT IGNORE|SERIALIZABLE|LOCK TABLE|advisory_\w*lock|GET_LOCK|BEGIN (?:IMMEDIATE|EXCLUSIVE)"
                       r"|UniqueViolation|UniqueConstraint\w*|\b1062\b|\b23505\b|ER_DUP_ENTRY|IntegrityError|DuplicateKey\w*|ConditionExpression|attribute_not_exists", re.I)


def _races(old: str, new: str) -> list[str]:
    """Code that looks whether something is there and then adds it, in two steps. Two people at the same moment both find nothing.
    Only in functions that the agent changed. SELECT … FOR UPDATE is no help: it locks no row that does not exist yet."""
    def parts(text):
        return {x.name: re.sub(r"#[^\n\"']*$", "", ast.get_source_segment(text, x) or "", flags=re.M) for x in ast.walk(ast.parse(text)) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))}
    was = parts(old)
    return [f"In {name}() two people at the same moment can both add the same thing. SELECT … FOR UPDATE does not stop that. Let the database refuse the second one in the same step, "
            "for example INSERT … ON CONFLICT (the columns) DO NOTHING in Postgres, or INSERT IGNORE in MySQL and MariaDB, and return whether it added a row. Do not look with SELECT before."
            for name, text in parts(new).items() if text != was.get(name) and _ADD.search(text) and not _ONE_STEP.search(text)
            and (_LOOK.search(text) or _LOOK.search(was.get(name, "")) and _ADD.search(was.get(name, "")))]


def _names(tree: ast.Module) -> list[str]:
    """Names that are used but never made, such as a connection that was left out."""
    import builtins
    made = set(dir(builtins)) | {"__name__", "__file__"}
    for x in ast.walk(tree):
        if isinstance(x, (ast.Import, ast.ImportFrom)):
            made |= {(a.asname or a.name).split(".")[0] for a in x.names}
        elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            made.add(x.name)
        elif isinstance(x, ast.arg):
            made.add(x.arg)
        elif isinstance(x, ast.Name) and not isinstance(x.ctx, ast.Load):
            made.add(x.id)
        elif isinstance(x, ast.ExceptHandler) and x.name:
            made.add(x.name)
    unknown = sorted({x.id for x in ast.walk(tree) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)} - made)
    return [f"These names are used but never defined: {', '.join(unknown[:5])}."] if unknown else []


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False)
