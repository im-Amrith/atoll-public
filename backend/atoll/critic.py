"""Reads one pull request and names the lines that go against a decision. It reads only: nothing here can write to GitHub.

The code itself is never stored. What stays is which card, which file and which line, for the person who asked.
"""

import json
import re
from itertools import islice

import httpx
from sqlalchemy import and_, delete, func, insert, or_, select, update

from . import access, db, guard, helper, hosted
from .access import Refused, Viewer
from .record import LIVE, change, new_id
from .redact import redact

ADDRESS = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})/pull/(\d{1,9})(?:[/?#].*)?$")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")
MOST_LINES, LINE, AT_ONCE, MOST_FILES, MOST_BYTES = 600, 300, 100, 100, 8_000_000
A_DAY, KEPT, DAY = 30, 50, 86_400_000
LONGEST_READ = 4000  # of one line. Far more than is shown, so a secret at the edge is still seen whole

TOUCHED = hosted._object(touched={"type": "array", "items": hosted._object(card=hosted.TEXT, line=hosted.TEXT, why=hosted.TEXT, does={"type": "string", "enum": ["follows", "against", "unrelated"]})})
TOUCHED_RULES = (
    "You check a change to a project against what its team decided. You get cards, and new lines of files with an id each. "
    "Go through the cards one after the other. For each card, look for every line that sets, uses, allows or says something the card decides about, and list it. "
    "For each such line: first why, in up to 20 words, with the value in the line and the value on the card side by side, worked out in the same unit. "
    'Then does: "against" if the line leads to something else than the card says or goes over its limit. "follows" if it does what the card says, stays inside the limit or checks it. '
    '"unrelated" if it only shares a word or topic. '
    "Compare meanings, not words: a product or a setting can stand for a kind of thing, a date can be a weekend, and seconds, bytes and prices may have to be worked out. "
    "Name the line that states it, not the lines around it. Leave out cards that no line touches. Never guess.")


def address(text: str) -> tuple[str, int]:
    found = ADDRESS.match(text.strip())
    if not found or set(found[2]) <= {"."}:
        raise Refused(422, "bad_address", "Paste the address of a pull request, for example https://github.com/owner/name/pull/12.")
    return f"{found[1]}/{found[2]}", int(found[3])


def added(patch: str) -> list[tuple[int, str]]:
    """The new lines of one file, with their numbers in the new version."""
    out, at = [], 0
    for x in patch.split("\n"):
        if start := HUNK.match(x):
            at = int(start[1])
        elif x.startswith("+"):
            out.append((at, x[1:]))
            at += 1
        elif not x.startswith(("-", "\\")):
            at += 1
    return out


def fetch(repository: str, number: int, token: str | None) -> dict:
    """The title, the description and the new lines. Only GET, and only from GitHub itself."""
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "atoll"} | ({"Authorization": f"Bearer {token}"} if token else {})

    def get(web, path: str):
        reply = web.get(f"https://api.github.com/repos/{repository}/pulls/{number}{path}")
        if reply.status_code in (301, 302, 307, 404):
            raise Refused(422, "no_pull", "GitHub shows no such pull request. Check the address. If the repository is private, the server needs a token for it.")
        if reply.status_code in (401, 403, 429):
            raise Refused(424, "github_limit", "GitHub refused for now, often because of too many requests. Try again in an hour.")
        try:
            if reply.status_code != 200 or len(reply.content) > MOST_BYTES:
                raise ValueError
            return reply.json()
        except ValueError:
            raise Refused(424, "github", "GitHub did not answer properly. Try again later.") from None
    try:
        with httpx.Client(headers=headers, timeout=10, follow_redirects=False) as web:
            about, files = get(web, ""), get(web, f"/files?per_page={MOST_FILES}")
    except httpx.HTTPError:
        raise Refused(424, "github", "GitHub did not answer. Try again in a minute.") from None
    if not isinstance(about, dict) or not isinstance(files, list):
        raise Refused(424, "github", "GitHub did not answer properly. Try again later.")
    base = about.get("base") if isinstance(about.get("base"), dict) else {}
    repo = base.get("repo") if isinstance(base.get("repo"), dict) else {}
    files = [f for f in files if isinstance(f, dict) and isinstance(f.get("filename"), str)]
    return {"title": str(about.get("title") or ""), "body": str(about.get("body") or ""), "private": repo.get("private") is not False,
            "files": [(f["filename"], added(f["patch"]) if isinstance(f.get("patch"), str) else []) for f in files],
            "unread": sum(not isinstance(f.get("patch"), str) and f.get("status") != "removed" for f in files), "more": len(files) >= MOST_FILES}


def lines(pull: dict) -> list[tuple[str, int, str]]:
    """(file, line, words) with secrets removed. The title and the description come first, as line 0 of no file."""
    out = [("", 0, x) for x in (pull["title"], redact(pull["body"][:20_000])[:1500]) if x.strip()]
    for path, new in pull["files"]:
        room = MOST_LINES + 1 - len(out)  # one more than is read, to know that there was more
        if room <= 0:
            break
        new = [(n, x[:LONGEST_READ]) for n, x in islice(((n, x) for n, x in new if x.strip()), room + 60)]  # some lines more, for a key that goes on
        clean = redact("\n".join(x for _, x in new)).split("\n")  # as a whole, so that a key over several lines is seen too
        if len(clean) != len(new):
            clean = [redact(x) for _, x in new]
        out += [(path, n, words) for (n, _), words in zip(new, clean) if words.strip()]
    return [(p, n, redact(w)[:LINE] if p else redact(w)) for p, n, w in out[:MOST_LINES + 1]]


def compare(new: list[tuple[str, int, str]], may: list, ask) -> tuple[list[tuple[str, int, str]], str, bool]:
    """((file, line, card ID), who helped, whether that was complete). On practice data the plain rules were wrong about code
    more often than right (4 against 11), so without the model Atoll claims nothing here."""
    found, helped, whole = [], "", True
    short = {f"k{n}": r.id for n, r in enumerate(may, 1)}
    told = "\n".join(hosted._inside({"id": s, "type": r.type, "subject": r.subject, "choice": r.value, "text": r.text}) for s, r in zip(short, may))
    for start in range(0, len(new), AT_ONCE):
        part = {f"n{n}": x for n, x in enumerate(new[start:start + AT_ONCE], 1)}
        shown = "\n".join(hosted._inside({"id": s, "file": p or "about the change", "line": w}) for s, (p, _, w) in part.items())
        try:
            said = ask(TOUCHED_RULES, f"<cards>\n{told}\n</cards>\n<lines>\n{shown}\n</lines>", TOUCHED, 1200).get("touched")
            if not isinstance(said, list):
                raise hosted.Failed("another shape")
        except hosted.Failed:
            whole = False
            continue
        helped = hosted.COMPANY
        found += [(*part[x["line"]][:2], short[x["card"]]) for x in said if isinstance(x, dict) and x.get("does") == "against" and str(x.get("line")) in part and str(x.get("card")) in short]
    return list(dict.fromkeys(found)), helped, whole


def check(store, viewer: Viewer, text: str, token: str | None) -> dict:
    repository, number = address(text)
    v, k, e = db.review.c, db.card.c, db.event.c
    with db.reading(store.engine) as c:  # from the log, so that deleting a check gives none back
        if c.scalar(select(func.count()).select_from(db.event).where(e.team_id == viewer.team_id, e.kind == "pull_checked", e.actor_id == viewer.person_id, e.at > store.clock() - DAY)) >= A_DAY:
            raise Refused(429, "budget", f"You checked {A_DAY} pull requests in a day. That is the most.")
    pull = fetch(repository, number, token)
    every = lines(pull)
    new = every[:MOST_LINES]
    with db.reading(store.engine) as c:
        # a disputed decision forbids nothing until it is settled, unless it is in force
        rows = guard.by_words(" ".join(x for *_, x in new)[:20_000], c.execute(access.cards(viewer, k.type.in_(("decision", "limit", "fact")), or_(
            k.in_force.is_(True), and_(k.type != "decision", k.status.in_(LIVE)))).order_by(k.changed_at.desc()).limit(guard.READ)).all())
        may = helper.may_send(c, viewer, rows)[:guard.SENT] if rows and helper.on(store, c, viewer) else []
    if pull["private"] and may and not helper.own_text(store, viewer):
        may = []  # its code is not public, so its reader must allow it too
    found, helped, whole = compare(new, may, helper.of(store).asker(viewer, 20)) if may else ([], "", True)
    closest = [] if helped else [r.id for r in rows[:5]]
    notes = [f"Only the first {MOST_LINES} new lines were read."] * (len(every) > MOST_LINES or pull["more"]) \
        + [f"{pull['unread']} files were not read, because GitHub shows no lines for them."] * bool(pull["unread"]) \
        + ["The hosted model did not answer for a part, so those lines were not checked."] * (not whole)
    row = {"team_id": viewer.team_id, "id": new_id(), "owner_id": viewer.person_id, "repository": repository, "number": number, "at": 0, "lines": len(new), "cards": len(rows),
           "helped": helped, "notes": json.dumps(notes), "found": json.dumps([{"path": redact(p)[:300], "line": n, "card": x} for p, n, x in found[:100]] + [{"path": "", "line": 0, "card": x, "closest": True} for x in closest])}
    with change(store, viewer.team_id, viewer) as w:
        w.c.execute(insert(db.review).values(row | {"at": w.now}))
        old = w.c.scalars(select(v.id).where(v.owner_id == viewer.person_id).order_by(v.at.desc(), v.id).offset(KEPT)).all()
        w.c.execute(delete(db.review).where(v.id.in_(old)))
        w.event("pull_checked", viewer.actor, viewer.person_id, detail=str(len(found[:100])))
    return next(x for x in listed(store, viewer) if x["id"] == row["id"])


def listed(store, viewer: Viewer) -> list[dict]:
    """One's own checks, and those that others shared. A finding shows only with a card that this reader may see."""
    v, k = db.review.c, db.card.c
    with db.reading(store.engine) as c:
        rows = c.execute(select(db.review).where(v.team_id == viewer.team_id, or_(v.owner_id == viewer.person_id, v.shared_at.is_not(None))).order_by(v.at.desc()).limit(KEPT)).all()
        found = {r.id: json.loads(r.found) for r in rows}
        cards = {r.id: r for r in c.execute(access.cards(viewer, k.id.in_({x["card"] for all_ in found.values() for x in all_}), k.status != "deleted"))}
        people = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all())
        out = []
        for r in rows:
            mine = r.owner_id == viewer.person_id
            # to others nothing says that a card of somebody else is left out
            out.append({"id": r.id, "repository": r.repository, "number": r.number, "address": f"https://github.com/{r.repository}/pull/{r.number}", "mine": mine, "by": people.get(r.owner_id),
                        "at": r.at if mine else r.shared_at, "shared": r.shared_at is not None, "lines": r.lines, "cards": r.cards if mine else None, "helped": r.helped, "notes": json.loads(r.notes),
                        "found": [{"path": x["path"], "line": x["line"], "card_id": x["card"], "subject": cards[x["card"]].subject, "value": cards[x["card"]].value, "text": cards[x["card"]].text, "closest": x.get("closest", False),
                                   "shared": cards[x["card"]].shared_at is not None, "in_force": cards[x["card"]].in_force or cards[x["card"]].type != "decision" and cards[x["card"]].status in LIVE}
                                  for x in found[r.id] if x["card"] in cards]})
        return out


def _own(w, viewer: Viewer, review_id: str):
    v = db.review.c
    row = w.c.execute(select(db.review).where(v.team_id == w.team.id, v.owner_id == viewer.person_id, v.id == review_id[:16].replace("\0", ""))).first()
    if not row:
        raise access.missing()
    return row


def share(store, viewer: Viewer, review_id: str) -> None:
    with change(store, viewer.team_id, viewer) as w:
        row = _own(w, viewer, review_id)
        if row.shared_at is None:
            w.c.execute(update(db.review).where(db.review.c.id == row.id).values(shared_at=w.now))
            w.event("pull_check_shared", viewer.actor, other_id=row.id)


def forget(store, viewer: Viewer, review_id: str) -> None:
    with change(store, viewer.team_id, viewer) as w:
        row = _own(w, viewer, review_id)
        w.c.execute(delete(db.review).where(db.review.c.id == row.id))
        w.event("pull_check_deleted", viewer.actor, None if row.shared_at else viewer.person_id, other_id=row.id)
