"""What the crew's agents are asked, and how the Critic checks them with code. Nothing here reads or writes the database.

The model proposes. This file decides whether an answer has the right shape, and whether a file may count as brought in line.
"""

import ast
import json
import re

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
    "what the text says about how things behave. The new choice may work differently, so do not just swap the name: use its own usual commands and code, which you know, and make sure "
    "that what the decision promises really happens, also when two people act at the same moment. Never write a password or a user name. Keep the names of servers, databases, tables and folders. Keep every other line, heading, function name and "
    "parameter exactly as it is. Do not mention the old choice any more.\n"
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
    "a change that the decision does not ask for, and code or text that does not really do what <now> promises. problems: each with a short quote from the new file and the reason in at most 20 words. "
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
    new = "\n".join(said["new_file"]).strip("\n")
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
    return verdict(ask, CHECK_RULES + (WARNED if warned else ""), f"<before>{_inside(before)}</before>\n<now>{_inside(now)}</now>\n<old_file>\n{_inside(old)}\n</old_file>\n<new_file>\n{_inside(new)}\n</new_file>")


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
        out += _names(tree)
    else:
        same = [x for x in old.split("\n") if x.strip() and not any(m.search(x) for m in stale)]
        lost = [x for x in same if x not in new.split("\n")]
        if len(lost) > max(2, .35 * len(same)):
            out.append("Lines that have nothing to do with the change were changed or lost, such as “" + lost[0][:80] + "”.")
        if heads := [x for x in same if x.startswith(("#", "**")) and x not in new]:
            out.append("A heading is gone: " + heads[0][:80])
    return out


def asks_first(old: str, new: str) -> bool:
    """Does a line that is new say that a person decides first?"""
    was = old.split("\n")
    return any(re.search(r"\b(person|owner|somebody|someone)\b.*\b(agree|approv|allow|confirm|ok)|\b(ask|approval|permission)\b", x, re.I) for x in new.split("\n") if x not in was)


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
