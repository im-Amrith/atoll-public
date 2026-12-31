"""Reads a chat, notes, a Slack export or a GitHub repository, and proposes cards for one person to review.

Secrets are removed before anything is saved. LangGraph runs the steps: read each part, wait for the person, tidy up.
Its checkpoints hold an ID and numbers, never text. Only the person who started an import can see it. The text is
deleted when the review ends, or after 7 days, unless that person chose to keep it.
"""

import base64
import hashlib
import io
import json
import logging
import re
import sqlite3
import threading
import time
import zipfile
import zlib
from contextlib import contextmanager
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import and_, delete, func, insert, inspect, or_, select, update
from sqlalchemy import text as sql

from . import access, clerk, db, helper, hosted, models, record, when
from .access import Refused, Viewer
from .record import Store, change, keyed, new_id
from .redact import MARK, hide, redact

log = logging.getLogger("uvicorn.error")
DAY = 86_400_000
KEEP_FOR = 7 * DAY
PART = 6_000
MOST_BYTES = 5_000_000
MOST_UNPACKED = 20_000_000
MOST_FILES = 5_000
MOST_OPEN = 10  # imports one person may have waiting
SECRETISH = re.compile(r"(?i)pass|pwd|secret|token|key|\bpin\b|otp|login|-----|पास|കീ")
REPOSITORY = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}$")
AGAIN = "The server stopped before it had cleaned this text, so nothing of it was saved. Import it again."


# Getting text out of what was sent

def as_text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    if text[:20_000].count("\0") > 2 or data[:4] == b"%PDF":
        raise Refused(422, "not_text", "Atoll cannot read this kind of file. Save it as plain text, or copy and paste the words.")
    return text.replace("\0", "").replace("\r\n", "\n").replace("\r", "\n")


class _Zip:
    """Reads a zip file by file in memory. Nothing is written to disk, and it stops at a size limit."""

    def __init__(self, data: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
            self.names = [i.filename for i in self.zip.infolist() if not i.is_dir()]
        except (zipfile.BadZipFile, ValueError, OSError, NotImplementedError, EOFError):
            raise Refused(422, "bad_zip", "This zip file is damaged. Export it again.") from None
        if len(self.names) > MOST_FILES:
            raise Refused(413, "too_big", f"This zip holds more than {MOST_FILES:,} files. Export fewer days.")
        self.left = MOST_UNPACKED

    def read(self, name: str) -> bytes:
        try:
            with self.zip.open(name) as file:
                data = file.read(self.left + 1)
        except (zipfile.BadZipFile, zlib.error, RuntimeError, OSError, EOFError, ValueError):
            raise Refused(422, "bad_zip", "This zip file is damaged or has a password. Export it again.") from None
        self.left -= len(data)
        if self.left < 0:
            raise Refused(413, "too_big", "This zip is larger than 20 MB when unpacked. Export fewer days or channels.")
        return data

    def json(self, name: str) -> list:
        """The list in a JSON file. Anything else counts as empty."""
        data = self.read(name)
        if data.count(b",") + data.count(b"[") + data.count(b"{") > 1_500_000:  # each takes 60 bytes or more in memory
            raise Refused(413, "too_big", "One file in this zip holds too many things to read at once. Export fewer days.")
        try:
            found = json.loads(data)
        except (ValueError, RecursionError):
            return []
        return found if isinstance(found, list) else []


def _slack_words(text: str, names: dict[str, str]) -> str:
    text = re.sub(r"<@(\w+)(?:\|[^>]*)?>", lambda m: "@" + names.get(m[1], "someone"), text)
    text = re.sub(r"<[#!][^>|]*\|([^>]*)>", r"\1", text)
    text = re.sub(r"<(?:https?:|mailto:)[^>|]*\|([^>]*)>", r"\1", text)
    text = re.sub(r"<([^>\s]+)>", r"\1", text)
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _slack(files: _Zip, zone) -> list[tuple[str, str]]:
    """One text for each channel, in the order people wrote it, with threads kept together."""
    names, listed = {}, next((n for n in files.names if n.rsplit("/", 1)[-1] == "users.json"), None)
    for u in files.json(listed) if listed else []:
        if isinstance(u, dict) and isinstance(u.get("id"), str):
            about = u.get("profile") if isinstance(u.get("profile"), dict) else {}
            name = str(about.get("display_name") or u.get("real_name") or about.get("real_name") or u.get("name") or "Someone")
            names[u["id"]] = f"{name} (former member)" if u.get("deleted") else name
    channels: dict[str, list] = {}
    for name in sorted(files.names):
        folder, _, file = name.rpartition("/")
        if not folder or not re.fullmatch(r"\d{4}-\d\d-\d\d\.json", file):
            continue
        for m in files.json(name):
            if not isinstance(m, dict) or m.get("type") != "message" or m.get("subtype") not in (None, "thread_broadcast", "me_message"):
                continue
            try:
                at, thread = float(m.get("ts", 0)), float(m.get("thread_ts") or m.get("ts", 0))
                stamp = datetime.fromtimestamp(at, zone).strftime("%Y-%m-%d %H:%M")
            except (ValueError, OverflowError, OSError, TypeError):
                continue
            about = m.get("user_profile") if isinstance(m.get("user_profile"), dict) else {}
            who = names.get(str(m.get("user"))) or about.get("real_name") or "Former member"
            text = _slack_words(str(m.get("text") or ""), names).strip()
            if text:
                channels.setdefault(folder.rsplit("/", 1)[-1], []).append((thread, at, f"[{stamp}] {str(who).replace(':', ' ')}: {text}"))
    return [(f"Slack #{c}", "\n".join(x[2] for x in sorted(rows, key=lambda x: x[:2]))) for c, rows in channels.items()]


def unpack(name: str, data: bytes, zone) -> tuple[str, list[tuple[str, str]]]:
    """The kind of import, and (source, text) for each thing in it."""
    if data[:2] != b"PK":
        return "chat", [(name, as_text(data))]
    files = _Zip(data)
    texts = _slack(files, zone)
    if not texts:  # not from Slack: any plain text files inside, such as a WhatsApp export
        texts = [(f"{name}: {n.rsplit('/', 1)[-1]}", as_text(files.read(n))) for n in files.names
                 if n.lower().endswith((".txt", ".md", ".markdown")) and "__MACOSX" not in n]
        return "chat", texts
    return "slack", texts


def github(repository: str, token: str | None, zone) -> list[tuple[str, str]]:
    """Issues, pull requests and their comments. Reads only, and only from GitHub itself."""
    import httpx
    if not REPOSITORY.match(repository):
        raise Refused(422, "bad_repository", "Write the repository as owner/name, for example facebook/react.")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "atoll"} | ({"Authorization": f"Bearer {token}"} if token else {})
    base = f"https://api.github.com/repos/{repository}"

    def get(web, path: str) -> list:
        reply = web.get(base + path)
        if reply.status_code in (301, 302, 307, 404):
            raise Refused(422, "no_repository", "GitHub shows no such repository. Check the name. If it is private, the server needs a token for it.")
        if reply.status_code in (401, 403, 429):
            raise Refused(424, "github_limit", "GitHub refused for now, often because of too many requests. Try again in an hour.")
        if reply.status_code != 200 or len(reply.content) > 2 * MOST_BYTES:
            raise Refused(424, "github", "GitHub did not answer properly. Try again later.")
        try:
            found = reply.json()
        except ValueError:
            raise Refused(424, "github", "GitHub did not answer properly. Try again later.") from None
        return [x for x in found if isinstance(x, dict)] if isinstance(found, list) else []

    try:
        with httpx.Client(headers=headers, timeout=10, follow_redirects=False) as web:
            items = get(web, "/issues?state=all&sort=updated&per_page=100")
            comments = get(web, "/issues/comments?sort=updated&direction=desc&per_page=100")
            comments += get(web, "/issues/comments?sort=updated&direction=desc&per_page=100&page=2") if len(comments) == 100 else []
    except httpx.HTTPError:
        raise Refused(424, "github", "GitHub did not answer. Try again in a minute.") from None

    def line(x: dict) -> tuple[str, str]:
        try:
            at = datetime.fromisoformat(str(x.get("created_at")).replace("Z", "+00:00")).astimezone(zone)
        except (ValueError, OverflowError):
            at = datetime.now(zone)
        user = x.get("user") if isinstance(x.get("user"), dict) else {}
        return at.isoformat(), f"[{at.strftime('%Y-%m-%d %H:%M')}] {user.get('login') or 'Former member'}: {as_text(str(x.get('body') or '').encode())}"

    threads: dict[str, list] = {}
    titles = {}
    for x in items:
        number = str(x.get("number"))
        titles[number] = str(x.get("title") or "")
        if x.get("body"):
            threads.setdefault(number, []).append(line(x))
    for x in comments:
        threads.setdefault(str(x.get("issue_url", "")).rsplit("/", 1)[-1], []).append(line(x))
    return [(f"GitHub {repository}#{n}" + (f" {titles[n]}" if titles.get(n) else ""), "\n".join(t for _, t in sorted(rows)))
            for n, rows in threads.items()]


def cut(text: str) -> list[str]:
    """Parts of about 6,000 characters, cut between lines, and not beside a line that talks about a secret."""
    out, at = [], 0
    while len(text) - at > PART * 1.2:
        end = at + _place(text[at:at + 2 * PART])
        out.append(text[at:end])
        at = end
    return [*out, text[at:]] if text[at:].strip() else out


def _place(text: str) -> int:
    """Where to cut. Removing secrets must give the same result with and without the cut."""
    ends = [m.end() for m in re.finditer("\n", text[:PART]) if m.end() > PART // 3][-60:]
    for e in reversed(ends):
        if not SECRETISH.search(text[max(0, e - 200):e + 200]):
            return e
    spaces = [m.end() for m in re.finditer(r"\s", text[PART // 3:])]
    for e in [*reversed(ends), *(PART // 3 + s for s in spaces[::7])][:150]:
        a, b = text[max(0, e - 300):e], text[e:e + 300]
        if redact(a) + redact(b) == redact(a + b):
            return e
    return PART


# What was hidden, until the review ends

def _lock(store: Store, team_id: str, owner_id: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(keyed(store.secret, "hidden", team_id, owner_id).encode()).digest()))


def _behind(store: Store, job, part) -> dict[str, str]:
    if not part or not part.hidden:
        return {}
    try:
        return json.loads(_lock(store, job.team_id, job.owner_id).decrypt(part.hidden.encode()))
    except InvalidToken:
        return {}  # the server's secret changed


# Starting

_preparing = threading.Semaphore(1)  # one big file in memory at a time
_queue = threading.Semaphore(4)  # who may wait for that. More would use up the server's threads


def _plain(text: str) -> str:
    """Without the null characters and half emojis that a database refuses."""
    return text.replace("\0", "").encode("utf-8", "replace").decode()


def _open_jobs(c, viewer: Viewer):
    j = db.import_job.c
    return select(db.import_job).where(j.team_id == viewer.team_id, j.owner_id == viewer.person_id)


def _mine(c, viewer: Viewer, job_id: str):
    row = None if "\0" in job_id else c.execute(_open_jobs(c, viewer).where(db.import_job.c.id == job_id)).first()
    if row is None:
        raise access.missing()
    return row


def start(store: Store, viewer: Viewer, name: str, data: bytes | None, repository: str = "", again: bool = False,
          token: str | None = None) -> dict:
    """Saves that an import began, and reads it in the background. The same text twice finds the first import."""
    name = " ".join(redact(name.replace("\0", "")).split())[:120] or "Pasted text"
    if data is not None and len(data) > MOST_BYTES:
        raise Refused(413, "too_big", "That is more than 5 MB. Send a smaller part of it.")
    if not _queue.acquire(blocking=False):
        raise Refused(429, "busy", "Other imports are being opened. Try again in a minute.")
    try:
        if not _preparing.acquire(timeout=15):
            raise Refused(429, "busy", "Another import is being opened. Try again in a minute.")
    finally:
        _queue.release()
    try:
        with store.engine.connect() as c:
            zone = when.zone(c.scalar(select(db.person.c.zone).where(db.person.c.id == viewer.person_id)))
        kind, texts = ("github", github(repository.strip(), token, zone)) if data is None else unpack(name, data, zone)
        name = f"GitHub {repository.strip()}" if data is None else name
        texts = [(_plain(source), clean) for source, text in texts if (clean := _plain(text)).strip()]
        if not texts:
            raise Refused(422, "empty", "There is nothing to read in this. For Slack, export the whole workspace and send the zip as it is.")
        print_ = keyed(store.secret, viewer.person_id, hashlib.sha256("\0".join(t for _, t in texts).encode("utf-8", "replace")).hexdigest())
        j = db.import_job.c
        with change(store, viewer.team_id, viewer) as w:
            same = w.c.execute(_open_jobs(w.c, viewer).where(j.fingerprint == print_, j.state != "failed").order_by(j.created_at.desc())).first()
            if same and (same.state in ("cleaning", "reading", "review") or not again):
                return {"id": same.id, "again": True}
            waiting = w.c.scalar(select(func.count()).select_from(_open_jobs(w.c, viewer).where(
                j.state.in_(("cleaning", "reading", "review"))).subquery()))
            if waiting >= MOST_OPEN:
                raise Refused(409, "too_many", f"You have {waiting} imports waiting. Finish one of them first.")
            job_id = new_id()
            w.c.execute(insert(db.import_job).values(
                team_id=w.team.id, id=job_id, owner_id=viewer.person_id, kind=kind, name=name, fingerprint=print_, state="cleaning",
                keep=False, parts=0, problem="", used_model="", kept=0, created_at=w.now, delete_at=w.now + KEEP_FOR))
            w.event("import_started", viewer.actor, viewer.person_id, other_id=job_id)
        _reader(store).add(job_id, texts)
        return {"id": job_id, "again": False}
    finally:
        _preparing.release()


# Reading, in the background

class Reader:
    """One quiet thread that reads one import at a time. It ends when there is nothing left to do."""

    def __init__(self, store: Store):
        self.store, self.jobs, self.lock, self.thread, self.stopping = store, [], threading.Lock(), None, False
        self.idle = threading.Event()
        self.idle.set()

    def add(self, job_id: str, texts=None) -> None:
        with self.lock:
            if self.stopping:
                return
            self.jobs.append((job_id, texts))
            self.idle.clear()
            if self.thread is None:
                self.thread = threading.Thread(target=self._work, name="imports", daemon=True)
                self.thread.start()

    def _work(self) -> None:
        while True:
            with self.lock:
                if self.stopping or not self.jobs:
                    self.thread = None
                    self.idle.set()
                    return
                job_id, texts = self.jobs.pop(0)
            try:
                if texts is not None:
                    self._clean(job_id, texts)
                    texts = None
                _run(self.store, job_id, self)
            except Exception as error:  # an import must never stop the server
                log.warning("An import stopped: %s", type(error).__name__)
                try:
                    _end(self.store, job_id, "failed", "Atoll could not read this. Nothing was added. Try again, or send a smaller part.")
                    with _saver(self.store) as saver:
                        saver.delete_thread(job_id)
                except Exception as second:
                    log.warning("Its state could not be saved: %s", type(second).__name__)

    def rest(self, worked: float) -> None:
        """Leaves half of a small server's time to everyone else."""
        time.sleep(min(worked, 1.0))

    def _clean(self, job_id: str, texts) -> None:
        """Removes secrets from each part, then saves it. Until here the text was only in memory."""
        number, job = 0, _job(self.store, job_id)
        if job is None:
            return
        lock = _lock(self.store, job.team_id, job.owner_id)
        while texts:
            source, text = texts.pop(0)
            text = re.sub(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
                          "[secret removed]", text, flags=re.S)
            for part in cut(text):
                if self.stopping:
                    return
                began = time.perf_counter()
                clean, hidden = hide(part)
                with db.writing(self.store.engine) as c:
                    if _state(c, job_id) != "cleaning":
                        return
                    c.execute(insert(db.import_part).values(
                        team_id=job.team_id, id=new_id(), job_id=job_id, number=number, text=clean, source=redact(source)[:200],
                        hidden=lock.encrypt(json.dumps(hidden).encode()).decode() if hidden else ""))
                number += 1
                self.rest(time.perf_counter() - began)
        with db.writing(self.store.engine) as c:
            c.execute(update(db.import_job).where(db.import_job.c.id == job_id, db.import_job.c.state == "cleaning")
                      .values(state="reading", parts=number))
        _tell(self.store, job)

    def stop(self) -> None:
        with self.lock:
            self.stopping, thread = True, self.thread
        if thread:
            thread.join(5)


_making = threading.Lock()


def _reader(store: Store) -> Reader:
    with _making:
        if getattr(store, "reader", None) is None:
            store.reader = Reader(store)
        return store.reader


def _job(store: Store, job_id: str):
    with store.engine.connect() as c:
        return c.execute(select(db.import_job).where(db.import_job.c.id == job_id)).first()


def _state(c, job_id: str) -> str | None:
    """Inside a change. Holds the import still, so that nobody can stop it between this answer and what is saved next."""
    return c.scalar(select(db.import_job.c.state).where(db.import_job.c.id == job_id).with_for_update())


def _tell(store: Store, job) -> None:
    store.live.tell(job.team_id, [job.owner_id])


def read_part(store: Store, job_id: str, number: int) -> None:
    """Finds decisions in one part. Doing it again changes nothing."""
    p, f = db.import_part.c, db.import_find.c
    with store.engine.connect() as c:
        job = c.execute(select(db.import_job).where(db.import_job.c.id == job_id)).first()
        near = {x.number: x for x in c.execute(select(db.import_part).where(p.job_id == job_id, p.number.in_((number - 1, number))))}
    if job is None or job.state != "reading" or number not in near:
        return
    part, before = near[number], near.get(number - 1)
    if part.read_at:
        return  # read already, and the person may have kept some of it
    context = before.text if before and before.source == part.source else ""
    whole = context + part.text
    found, taken_back = clerk.read(whole, len(context))
    found += clerk.maybe(whole, len(context), [x.quote for x in found])
    helped = ""
    viewer = Viewer(job.team_id, job.owner_id)
    if helper.own_text(store, viewer):
        try:
            ask, more = helper.of(store).asker(viewer, 40), []
            said = hosted.decisions(ask, context, part.text)
            try:
                more = hosted.around(ask, context, part.text, said)
            except hosted.Failed:
                pass  # the decisions alone are worth having
        except hosted.Failed:
            pass  # the plain rules are enough to go on
        else:
            helped, found = hosted.COMPANY, clerk.together(whole, len(context), said, found, more)
    for x in clerk.doubtful(whole, len(context))[:20] if models.of(store) and not helped else []:
        said = models.settles(models.of(store), whole[max(0, x.start - 600):x.start], x.quote, whole[x.start + len(x.quote):][:300], 30)
        if said is None:
            break  # none works now. The plain rules are enough to go on
        helped = said[0]
        if said[1] and said[2] >= models.SURE:
            found = [f for f in found if f.start != x.start] + [x]
    with db.writing(store.engine) as c:
        if _state(c, job_id) != "reading":
            return
        c.execute(delete(db.import_find).where(f.job_id == job_id, f.part == number))
        if taken_back:
            c.execute(delete(db.import_find).where(f.job_id == job_id, f.part == number - 1, f.proof.in_(taken_back)))
        for x in found:
            if x.quote not in part.text:
                continue  # never a quote that is not in its source, word for word
            c.execute(insert(db.import_find).values(
                team_id=job.team_id, id=new_id(), job_id=job_id, part=number, place=x.start - len(context), type=x.type,
                subject=x.subject[:80], value=x.value[:120], text=x.quote, reason=x.reason[:500], proof=x.quote, source=part.source,
                said_by=x.who[:120], said_at=x.at[:20], state="waiting", maybe="maybe" in x.flags))
        c.execute(update(db.import_part).where(p.id == part.id).values(read_at=store.clock()))
        if helped:
            c.execute(update(db.import_job).where(db.import_job.c.id == job_id).values(used_model=helped))
    _tell(store, job)


# LangGraph: loaded only when an import runs, because it takes 38 MB

_setup = threading.Lock()


@contextmanager
def _saver(store: Store):
    """Checkpoints in the same database, on a connection of its own that closes again."""
    url = store.engine.url
    if url.get_backend_name() == "sqlite":
        from langgraph.checkpoint.sqlite import SqliteSaver
        connection = sqlite3.connect(url.database, timeout=30, check_same_thread=False)
        connection.execute("PRAGMA secure_delete=ON")
        make = SqliteSaver
    else:
        import psycopg
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        connection = psycopg.connect(url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True,
                                     prepare_threshold=None, row_factory=dict_row, connect_timeout=10)
        make = PostgresSaver
    try:
        saver = make(connection)
        with _setup:  # it makes tables and indexes, and two at the same moment block each other
            if not getattr(store, "saver_ready", False):
                saver.setup()
                store.saver_ready = True
        if hasattr(saver, "is_setup"):  # SQLite would do it again by itself
            saver.is_setup = True
        yield saver
    finally:
        connection.close()


def _graph(store: Store, reader: Reader, saver):
    from typing import TypedDict

    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    class State(TypedDict):  # an ID and numbers. Never any text
        job: str
        part: int
        parts: int

    def read(state: State) -> dict:
        began = time.perf_counter()
        try:
            read_part(store, state["job"], state["part"])
        except Exception as error:  # LangGraph saves error messages, and they can hold text
            raise RuntimeError(type(error).__name__) from None
        reader.rest(time.perf_counter() - began)
        return {"part": state["part"] + 1}

    def ask(state: State) -> dict:
        try:
            _summarise(store, state["job"])
        except Exception as error:
            log.warning("An import has no summary: %s", type(error).__name__)
        _end(store, state["job"], "review", "")
        interrupt("review")  # waits here, for days if needed
        return {}

    graph = StateGraph(State)
    graph.add_node("read", read)
    graph.add_node("ask", ask)
    graph.add_edge(START, "read")
    graph.add_conditional_edges("read", lambda s: "read" if s["part"] < s["parts"] else "ask", ["read", "ask"])
    graph.add_edge("ask", END)
    return graph.compile(checkpointer=saver)


def _run(store: Store, job_id: str, reader: Reader) -> None:
    job = _job(store, job_id)
    if job is None or job.state == "cleaning":
        if job is None and not reader.stopping:  # its person or team was removed
            db.tidy(store.engine)
            with _saver(store) as saver:
                saver.delete_thread(job_id)
        return
    with _saver(store) as saver:
        settings = {"configurable": {"thread_id": job_id}, "recursion_limit": job.parts + 10}
        if job.state == "reading":
            graph = _graph(store, reader, saver)
            began = graph.get_state(settings).created_at is not None
            for _ in graph.stream(None if began else {"job": job_id, "part": 0, "parts": job.parts}, settings):
                if reader.stopping:
                    return
        elif job.state != "review":  # the person is done: the graph ends, and its checkpoints go
            db.tidy(store.engine)
            graph = _graph(store, reader, saver)
            if graph.get_state(settings).next:
                from langgraph.types import Command
                graph.invoke(Command(resume=True), settings)
            saver.delete_thread(job_id)


def _summarise(store: Store, job_id: str) -> None:
    """For moving this chat later. Only with the hosted model and both permissions, and it goes when the text goes."""
    job, p = _job(store, job_id), db.import_part.c
    if job is None or not helper.own_text(store, viewer := Viewer(job.team_id, job.owner_id)):
        return
    with store.engine.connect() as c:
        text = "\n".join(c.scalars(select(p.text).where(p.job_id == job_id).order_by(p.number)))
    try:
        said = redact(hosted.summary(helper.of(store).asker(viewer, 40), text))[:2000]
    except hosted.Failed:
        return
    with db.writing(store.engine) as c:
        if _state(c, job_id) == "reading":
            c.execute(update(db.import_job).where(db.import_job.c.id == job_id).values(summary=said, used_model=hosted.COMPANY))


def _end(store: Store, job_id: str, state: str, problem: str) -> None:
    """Moves an import on by itself. A person who stopped or finished it meanwhile wins."""
    j = db.import_job.c
    job = _job(store, job_id)
    if job is None:
        return
    with change(store, job.team_id) as w:
        c = w.c
        job = c.execute(select(db.import_job).where(j.id == job_id).with_for_update()).first()
        if job is None or job.state not in ("cleaning", "reading"):
            return
        c.execute(update(db.import_job).where(j.id == job_id).values(state=state, problem=problem))
        # for the replay, because what was found goes with the text. Three numbers: likely, open, maybe
        found = _groups(c, [job_id]).get(job_id, {}) if state == "review" else {}
        if state == "failed":
            _forget(c, [job_id])
        w.event("import_read" if state == "review" else "import_failed", ("server", "atoll"), job.owner_id, other_id=job_id,
                detail=" ".join(str(n) for n in found.values())[:16] or None)
    _tell(store, job)


def _groups(c, job_ids: list[str]) -> dict[str, dict[str, int]]:
    """What still waits for the review, in the three groups of the review page."""
    f, groups = db.import_find.c, {}
    for job_id, maybe, type_, n in c.execute(select(f.job_id, f.maybe, f.type, func.count()).where(
            f.job_id.in_(job_ids), f.state == "waiting").group_by(f.job_id, f.maybe, f.type)):
        name = "maybe" if maybe else "likely" if type_ == "decision" else "open"
        groups.setdefault(job_id, dict.fromkeys(("likely", "open", "maybe"), 0))[name] += n
    return groups


def _forget(c, job_ids: list[str], keep_text: bool = False) -> None:
    c.execute(delete(db.import_find).where(db.import_find.c.job_id.in_(job_ids)))
    c.execute(update(db.import_job).where(db.import_job.c.id.in_(job_ids)).values(summary=""))
    if keep_text:
        c.execute(update(db.import_part).where(db.import_part.c.job_id.in_(job_ids)).values(hidden=""))
    else:
        c.execute(delete(db.import_part).where(db.import_part.c.job_id.in_(job_ids)))


def sweep(store: Store) -> None:
    """Deletes text that is 7 days old. Runs at start, every few hours, and before anyone looks at an import."""
    j = db.import_job.c
    old = and_(j.delete_at.is_not(None), j.delete_at <= store.clock())
    with store.engine.connect() as c:
        if not c.scalar(select(func.count()).select_from(db.import_job).where(old)):
            return
    with db.writing(store.engine) as c:
        jobs = c.execute(select(db.import_job).where(old).with_for_update()).all()
        ids = [x.id for x in jobs]
        _forget(c, ids)
        c.execute(update(db.import_job).where(j.id.in_(ids)).values(delete_at=None))
        c.execute(update(db.import_job).where(j.id.in_(ids), j.state.in_(("cleaning", "reading", "review")))
                  .values(state="stopped", finished_at=store.clock(), problem="Nobody finished the review in 7 days, so the text was deleted."))
    for job in jobs:
        _reader(store).add(job.id)
        _tell(store, job)


def removed(store: Store, job_ids: list[str]) -> None:
    """The rows are gone. Their checkpoints, which hold only an ID and numbers, go now too."""
    for job_id in job_ids:
        _reader(store).add(job_id)


def resume(store: Store) -> None:
    """After a restart: carry on reading, and say what was lost."""
    sweep(store)
    j = db.import_job.c
    with store.engine.connect() as c:
        jobs = c.execute(select(j.id, j.state).where(j.state.in_(("cleaning", "reading"))).order_by(j.created_at)).all()
    _drop_flows(store, {job.id for job in jobs})
    for job in jobs:
        if job.state == "cleaning":
            _end(store, job.id, "failed", AGAIN)
        else:
            _reader(store).add(job.id)


def _drop_flows(store: Store, active: set[str]) -> None:
    """Checkpoints of imports that ended while the server was stopping."""
    from . import crew
    with store.engine.connect() as c:
        if not inspect(c).has_table("checkpoints"):
            return
        there = set(c.scalars(sql("SELECT DISTINCT thread_id FROM checkpoints")))
        there -= crew.saved(c)
        there -= {"ripple-" + x for x in c.scalars(select(db.ripple.c.id))}  # only those of teams that are gone
        there -= active | set(c.scalars(select(db.import_job.c.id).where(db.import_job.c.state == "review")))
    if there:
        with _saver(store) as saver:
            for thread_id in there:
                saver.delete_thread(thread_id)


# The review

def _view(job, counts: dict, read: int) -> dict:
    return {"id": job.id, "kind": job.kind, "name": job.name, "state": job.state, "parts": job.parts, "read": read, "problem": job.problem,
            "waiting": counts.get("waiting", 0), "kept": job.kept, "keep_text": job.keep, "created_at": job.created_at,
            "delete_at": job.delete_at, "finished_at": job.finished_at, "used_model": job.used_model}


def _views(c, jobs) -> list[dict]:
    ids, f, p = [x.id for x in jobs], db.import_find.c, db.import_part.c
    counts, read = {}, {}
    if ids:
        for job_id, state, n in c.execute(select(f.job_id, f.state, func.count()).where(f.job_id.in_(ids)).group_by(f.job_id, f.state)):
            counts.setdefault(job_id, {})[state] = n
        read = dict(c.execute(select(p.job_id, func.count(p.read_at)).where(p.job_id.in_(ids)).group_by(p.job_id)).all())
    return [_view(x, counts.get(x.id, {}), read.get(x.id, 0)) for x in jobs]


def listed(store: Store, viewer: Viewer) -> list[dict]:
    sweep(store)
    with db.reading(store.engine) as c:
        return _views(c, c.execute(_open_jobs(c, viewer).order_by(db.import_job.c.created_at.desc()).limit(50)).all())


def _marks(*texts: str) -> list[str]:
    return sorted({m[0] for t in texts for m in MARK.finditer(t) if m[0].startswith("[hidden")})


def shown(store: Store, viewer: Viewer, job_id: str) -> dict:
    """One import with everything it proposes, the words around each quote, and what was hidden near it."""
    sweep(store)
    f, p = db.import_find.c, db.import_part.c
    with db.reading(store.engine) as c:
        job = _mine(c, viewer, job_id)
        finds = [x for only in (f.state == "waiting", f.state != "waiting")
                 for x in c.execute(select(db.import_find).where(f.job_id == job.id, only).order_by(f.part, f.place, f.id).limit(500))]
        finds.sort(key=lambda x: (x.part, x.place, x.id))
        parts = {x.number: x for x in c.execute(select(db.import_part).where(p.job_id == job.id, p.number.in_({x.part for x in finds})))} if finds else {}
        out = []
        for x in finds:
            part = parts.get(x.part)
            text = part.text if part else ""
            fields = {k: getattr(x, k) for k in ("subject", "value", "text", "reason", "proof")}
            behind = _behind(store, job, part) if _marks(*fields.values()) else {}
            out.append({"id": x.id, "type": x.type, **fields, "source": _source(x), "state": x.state, "maybe": x.maybe, "card_id": x.card_id,
                        "before": text[max(0, x.place - 400):x.place], "after": text[x.place + len(x.proof):x.place + len(x.proof) + 300],
                        "hidden": {m: behind[m] for m in _marks(*fields.values()) if m in behind}})
        return {"import": _views(c, [job])[0], "finds": out}


def _source(x) -> str:
    return ", ".join(s for s in (x.source, x.said_by, x.said_at) if s)[:500]


def text_of(store: Store, viewer: Viewer, job_id: str, number: int) -> dict:
    """One part of the cleaned text, for the person who kept it."""
    sweep(store)
    with store.engine.connect() as c:
        job = _mine(c, viewer, job_id)
        p = db.import_part.c
        part = c.execute(select(db.import_part).where(p.job_id == job.id, p.number == number)).first()
        if part is None:
            raise access.missing()
        return {"text": part.text, "source": part.source, "number": number, "parts": job.parts}


def keep(store: Store, viewer: Viewer, job_id: str, find_id: str, given: dict, shared: bool) -> dict:
    """The person makes one card out of a proposal. Private unless they chose to share it. It is never agreed here."""
    f, j = db.import_find.c, db.import_job.c
    with store.engine.connect() as c:
        job = _mine(c, viewer, job_id)
        x = None if "\0" in find_id else c.execute(select(db.import_find).where(f.job_id == job.id, f.id == find_id)).first()
        if x is None:
            raise access.missing()
        p = db.import_part.c
        behind = _behind(store, job, c.execute(select(db.import_part).where(p.job_id == job.id, p.number == x.part)).first()) if _marks(x.proof) else {}

    def also(w, card_id: str) -> None:
        done = w.c.execute(update(db.import_find).where(f.id == find_id, f.state != "kept").values(state="kept", card_id=card_id)).rowcount
        if not done:
            raise Refused(409, "already", "You already kept this one.")
        w.c.execute(update(db.import_job).where(j.id == job.id).values(kept=j.kept + 1))

    if x.state == "kept":
        with store.engine.connect() as c:
            return record.show_one(c, viewer, x.card_id)
    # The quote and its source come from the import, not from the page, so nobody can invent proof by accident.
    proof = given.pop("proof", None)
    proof = proof if proof and _same_but_marks(proof, x.proof, behind) else x.proof
    if len(proof) > 300:  # a word that was put back can be longer than its mark
        proof = proof[:301].rsplit(None, 1)[0][:300]
    given |= {"proof": proof}
    return record.add_card(store, viewer, given, shared, also=also, said=_source(x))[0]


def _same_but_marks(a: str, quote: str, behind: dict[str, str] | None = None) -> bool:
    """The quote as it was, or with exactly the words put back that were hidden there."""
    pattern, at = "", 0
    for m in MARK.finditer(quote):
        real = (behind or {}).get(m[0])
        pattern += re.escape(quote[at:m.start()]) + (f"(?:{re.escape(m[0])}|{re.escape(real)})" if real else re.escape(m[0]))
        at = m.end()
    return re.fullmatch(pattern + re.escape(quote[at:]), a) is not None


def skip(store: Store, viewer: Viewer, job_id: str, find_id: str, back: bool = False) -> None:
    f = db.import_find.c
    with db.writing(store.engine) as c:
        job = _mine(c, viewer, job_id)
        found = "\0" not in find_id and c.execute(update(db.import_find).where(
            f.job_id == job.id, f.id == find_id, f.state != "kept").values(state="waiting" if back else "skipped")).rowcount
        if not found:
            raise access.missing()


def _to_move(c, job) -> dict:
    p, f, job_id = db.import_part.c, db.import_find.c, job.id
    texts = c.scalars(select(p.text).where(p.job_id == job_id).order_by(p.number)).all()
    cards = c.scalars(select(f.card_id).where(f.job_id == job_id, f.state == "kept", f.card_id.is_not(None)).order_by(f.part, f.place)).all()
    return {"goal": clerk.ends(texts[0])[0], "next_step": clerk.ends(texts[-1])[1], "cards": cards, "summary": job.summary} if texts and cards else {}


def finish(store: Store, viewer: Viewer, job_id: str, keep_text: bool) -> dict:
    """Ends the review, or stops an import that is still being read. The text goes now, unless its owner keeps it.
    Gives back what a move to a new chat could start from. That is not saved anywhere."""
    j = db.import_job.c
    with change(store, viewer.team_id, viewer) as w:
        _state(w.c, _mine(w.c, viewer, job_id).id)  # a part that is being saved right now is saved first, and then deleted
        job = _mine(w.c, viewer, job_id)
        if job.state in ("done", "stopped", "failed") and (keep_text or not job.keep):
            return {}
        stopped = job.state in ("cleaning", "reading")
        start_from = {} if stopped or job.finished_at else _to_move(w.c, job)
        keep_text = keep_text and not stopped
        if start_from and keep_text:
            start_from["chat"] = job.id
        _forget(w.c, [job.id], keep_text)
        w.c.execute(update(db.import_job).where(j.id == job.id).values(
            state="stopped" if stopped else "done", keep=keep_text, delete_at=None, finished_at=job.finished_at or w.now))
        if not job.finished_at:
            w.event("import_finished", viewer.actor, viewer.person_id, other_id=job.id)
    _reader(store).add(job_id)
    return start_from
