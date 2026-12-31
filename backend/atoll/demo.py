"""The demo: every visitor gets their own copy of a made-up team, without signing up.

The visitor is Asha, the team's owner, and needs no PIN there. Only start() can make such a team, and nothing turns a real
team into one. A copy ends after 2 hours and is deleted then. Its teammates and AIs are simulated by a script: they use the
same functions as real ones, so whatever the island shows is a real event of that copy.
"""

import heapq
import json
import logging
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path

from sqlalchemy import delete, func, insert, select

from . import access, crew, db, handoff, helper, keys, pack, record, ripple
from .access import Refused, Viewer

log = logging.getLogger("uvicorn.error")
TEMPLATE = Path(__file__).with_name("demo.json")  # made by scripts/make_demo.py from demo_story.py
MINUTE, HOUR = 60_000, 3_600_000
LIFE = 2 * HOUR
COPIES = 30  # at once
EACH = 10  # new copies an hour for one address. Judges may share one
CHANGES = 60  # a minute, for one copy
MOST_EVENTS = 2000
MOST_IMPORT = 100_000  # bytes
MOST_IMPORTS = 10
OWN = 2  # AIs that a visitor can connect at once
MOST_OWN = 5  # in one copy, disconnected ones too
OWN_CALLS = 30  # a minute, for each of them
JUDGED = 2  # pairs that the model compares by itself, so that most calls are left for what the visitor does
PACE = 1.3  # seconds between two steps of the simulated team


def shut() -> Refused:
    return Refused(403, "demo", "This is switched off in the demo, because it would reach real people, tools or accounts. In a real team it works.")


# Copying the made-up team

_MARK = re.compile(r"(?<![0-9a-f])(?:[0-9a-f]{64}|[0-9a-f]{32}|[0-9a-f]{16})(?![0-9a-f])")
_TIME = re.compile(r"(?<![0-9a-f])1[0-9]{12}(?![0-9a-f])")


def _copy(now: int) -> tuple[str, dict[str, list[dict]]]:
    """The made-up team with new IDs, salts and hashes, moved so that it ends now."""
    text, new = TEMPLATE.read_text(encoding="utf-8"), {}
    whole = json.loads(text)
    later = now - whole["end"]

    def other(found) -> str:
        return new.setdefault(found[0], secrets.token_hex(len(found[0]) // 2))
    tables = json.loads(_TIME.sub(lambda t: str(int(t[0]) + later), _MARK.sub(other, json.dumps(whole["tables"], ensure_ascii=False))))
    before = ""
    for row in sorted(tables["event"], key=lambda r: r["seq"]):
        said = row.pop("said")  # a card's links and objections are hashed in the order of their IDs, which are new
        row["item_hash"], row["prev_hash"] = record._digest(*(sorted(x) if isinstance(x, list) else x for x in said)) if said else None, before
        before = row["hash"] = record._event_hash(row)
    tables["team"][0]["last_hash"] = before
    return new[whole["team"]], tables


# Who may start one

class Often:
    """At most EACH new copies an hour for one address. Kept in memory, as a hash that is useless after a restart."""

    def __init__(self, clock):
        self.clock, self.salt, self.lock, self.when = clock, secrets.token_hex(16), threading.Lock(), {}

    def use(self, address: str) -> None:
        now, who = self.clock(), access.digest(self.salt + address)
        with self.lock:
            self.when = {k: v for k, v in self.when.items() if v[-1] > now - HOUR}
            mine = self.when.setdefault(who, deque())
            while mine and mine[0] <= now - HOUR:
                mine.popleft()
            if len(mine) >= EACH:
                raise Refused(429, "demo_often", f"{EACH} copies were started from your network in the last hour. The next one can start in {_minutes(mine[0] + HOUR - now)}.")
            mine.append(now)


def _minutes(ms: int) -> str:
    n = max(1, -(-ms // MINUTE))
    return f"{n} minute{'s' * (n > 1)}"


_making = threading.Lock()


def start(store, address: str, request: str, token: str = "", fresh: bool = False) -> str:
    """A session in a copy of one's own. The same request, or a visitor who has one already, gets the same copy again."""
    if getattr(store, "demo", None) is None:
        raise Refused(503, "waking", "Atoll is waking up. This can take about a minute.")
    t, k, now = db.team.c, db.request_key.c, store.clock()
    with store.engine.connect() as c:
        have = access.session(c, token, now)
    if have and have.demo_until is None:
        raise Refused(409, "signed_in", "You are signed in to a team in this browser. Sign out there first, or open the demo in a private window.")
    if have and not fresh:
        return token
    gone = Refused(409, "demo_again", "This copy has ended, or another tab replaced it.")
    if fresh and token and not have:  # the page then loads again, and shows the new copy or offers one
        raise gone
    key = record.keyed(store.secret, request)
    with _making:
        with db.writing(store.engine) as c:
            made = c.execute(select(db.team).join(db.request_key, k.team_id == t.id).where(k.actor_id == "new demo", k.key == key, t.demo_until > now)).first()
            if made:  # its answer was lost on the way
                s = db.session.c
                old = c.scalars(select(s.token_hash).where(s.team_id == made.id).order_by(s.expires_at.desc(), s.token_hash).offset(4)).all()
                c.execute(delete(db.session).where(s.token_hash.in_(old)))
                return keys._start_session(c, made.id, made.owner_id, now, made.demo_until - now)
        if have:
            with store.engine.connect() as c:
                if access.session(c, token, now) is None:
                    raise gone
        sweep(store)
        with store.engine.connect() as c:
            there, first = c.execute(select(func.count(), func.min(t.demo_until)).where(t.demo_until > now, t.id != (have.team_id if have else ""))).one()
        if there >= COPIES:
            raise Refused(429, "demo_full", f"All {COPIES} demo copies are in use. The next one is free in {_minutes(first - now)}.")
        store.demo.often.use(address)
        if have:  # only now, so that a refused visitor keeps the copy they have
            keys.wipe(store, have.team_id)
        team_id, tables = _copy(now)
        until = now + LIFE
        tables["team"][0] |= {"demo_until": until, "helper_on": bool(helper.of(store).key)}
        owner = tables["team"][0]["owner_id"]
        for a in tables["agent"]:  # only the made-up AIs have a key that this server can work out
            a["key_hash"] = access.digest(crew.key_of(store, a["id"]))
        for p in tables["person"]:
            p["helper_private"] = p["id"] == owner  # the page says that what the visitor types goes to the model
        with db.writing(store.engine) as c:
            for table in db.metadata.sorted_tables:
                if tables.get(table.name):
                    c.execute(insert(table), tables[table.name])
            c.execute(insert(db.request_key).values(team_id=team_id, actor_id="new demo", key=key, action="new_demo", result_id=team_id, at=now))
            token = keys._start_session(c, team_id, owner, now, LIFE)
    store.demo.know(team_id, until)
    return token


def sweep(store) -> None:
    """Deletes the copies that ended."""
    with store.engine.connect() as c:
        gone = list(c.scalars(select(db.team.c.id).where(db.team.c.demo_until <= store.clock())))
    for team_id in gone:
        try:
            keys.wipe(store, team_id)
        except Refused:
            pass  # somebody else was quicker


def remember(store, team_id: str, until: int) -> None:
    """While the host swaps servers, both run for a moment. So a copy that the old one made must become known here, too."""
    stage = getattr(store, "demo", None)
    if stage and team_id not in stage.until:
        stage.know(team_id, until)


def may_change(store, team_id: str, events: int) -> None:
    """A stranger must not fill the database."""
    store.demo.changes.use(team_id)
    if events >= MOST_EVENTS:
        raise Refused(429, "demo_used_up", "This copy is full. Start a new one with the button at the top.")


def may_call(store, agent) -> None:
    """The visitor's own AI. The crew's agents have limits of their own."""
    if crew.ours(store, agent):
        return
    remember(store, agent.team_id, agent.demo_until)
    store.demo.calls.use(agent.id)
    if agent.events >= MOST_EVENTS:
        raise Refused(429, "demo_used_up", "This demo copy is full. Your person can start a new one.")


def own_ai(store, viewer: Viewer, tool: str, request: str) -> tuple[str, str]:
    """A key for the visitor's real AI tool. It opens only this copy and ends with it. Like every AI, it can only propose."""
    with _connecting:  # counted and added in one step
        return _own_ai(store, viewer, tool, request)


_connecting = threading.Lock()


def _own_ai(store, viewer: Viewer, tool: str, request: str) -> tuple[str, str]:
    a = db.agent.c
    with store.engine.connect() as c:
        own = [x for x in c.execute(select(db.agent).where(a.team_id == viewer.team_id)) if not crew.ours(store, x)]
    if sum(x.stopped_at is None for x in own) >= OWN or len(own) >= MOST_OWN:
        raise Refused(429, "demo_used_up", f"You can connect {OWN} AIs at once here, and {MOST_OWN} in all. Disconnect one, or start a new copy.")
    return keys.new_agent(store, viewer, "Your Claude Code" if tool == "claude-code" else "Your AI", tool, request)


def may_import(store, viewer: Viewer, size: int) -> None:
    if size > MOST_IMPORT:
        raise Refused(413, "too_big", "In the demo an import can have at most 100,000 characters. Send a smaller part of it.")
    with store.engine.connect() as c:
        if c.scalar(select(func.count()).select_from(db.import_job).where(db.import_job.c.team_id == viewer.team_id)) >= MOST_IMPORTS:
            raise Refused(429, "demo_used_up", f"In the demo you can import {MOST_IMPORTS} times. Start a new copy to go on.")


def shown(store, c, team) -> dict | None:
    """For the page of a demo copy. None in a real team."""
    if team.demo_until is None:
        return None
    left, day = helper.demo_left(store, c, team.id)
    return {"until": team.demo_until, "calls": helper.of(store).demo_calls, "left": left, "day_over": day <= 0, "crew_off": crew.why_off(store, c, team.id),
            "own": [x.id for x in c.execute(select(db.agent).where(db.agent.c.team_id == team.id)) if not crew.ours(store, x)]}


# The simulated team

def tick(store, team_id: str) -> bool:
    """One step of one teammate or AI, if anything waits for them. Never for the visitor. False: nothing to do."""
    q, r, h, a = db.ripple_part.c, db.ripple.c, db.handoff.c, db.agent.c
    with db.reading(store.engine) as c:
        team = c.execute(select(db.team).where(db.team.c.id == team_id)).first()
        if team is None or team.demo_until is None or team.demo_until <= store.clock():
            return False
        moving = c.execute(select(db.handoff).where(h.team_id == team_id, h.state == "running")).first()
        parts = c.execute(select(db.ripple_part).join(db.ripple, r.id == q.ripple_id).where(
            q.team_id == team_id, q.note != "", q.ended == "", r.state != "taken").order_by(q.place, q.note_at)).all()
        todo = []
        for p in parts:
            agent, person = ripple._keeper(c, p)
            if agent or person != team.owner_id:
                todo.append((p, Viewer(team_id, person, agent)))
        agents = {x.id: x for x in c.execute(select(db.agent).where(a.team_id == team_id))}
        todo = [(p, who) for p, who in todo if who.agent_id is None or crew.ours(store, agents[who.agent_id])]  # never for an AI that the visitor connected
        own = any(not crew.ours(store, x) for x in agents.values())
        real = getattr(store, "crew", None) is not None and not crew.why_off(store, c, team_id)
    if real:  # its agents work by themselves, several at the same time
        if own:
            store.crew.letters(team_id)
        for p, who in [x for x in todo if x[1].agent_id]:
            if p.note in ("go", "back") and p.confirmed_at is None:
                if later := store.crew.take_on(p, agents[who.agent_id]):
                    store.demo.wake(team_id, later)
        started = {p.id for p, who in todo if who.agent_id and p.note in ("go", "back")}
        todo = [x for x in todo if x[0].id not in started]
    for p, who in todo:  # first everybody looks
        if p.seen_at is None and (p.confirmed_at is None or p.note != "go"):
            if who.agent_id:
                record.activity(store, agents[who.agent_id], "reading")
            ripple.notes_for(store, who)
            return True
    for p, who in todo:  # then whoever may go does the work, one after the other
        if p.note in ("go", "back") and p.confirmed_at is None:
            if who.agent_id:
                if crew.waits(store, p):
                    continue
                record.activity(store, agents[who.agent_id], "using_tool")
                crew.by_script(store, p, agents[who.agent_id])
            else:
                ripple.confirm(store, who, p.id)
            return True
    if moving and moving.agent_id in agents and agents[moving.agent_id].stopped_at is None and crew.ours(store, agents[moving.agent_id]):
        return _quiz(store, moving, Viewer(team_id, moving.owner_id, moving.agent_id))
    return False


def _quiz(store, row, who: Viewer) -> bool:
    """No model answers here. The script copies the answers from the pack, and leaves two out in the first round."""
    with db.reading(store.engine) as c:
        asked = pack.questions(handoff._pack(c, who, row))
    said = asked[:-2] if row.round == 1 and len(asked) > 3 else asked
    handoff.answer(store, who, row.id, row.round, {q.card_id: q.answer for q in said})
    return True


def take(store, viewer: Viewer, handoff_id: str) -> None:
    """The visitor hands a chat to their newest simulated AI."""
    a = db.agent.c
    with store.engine.connect() as c:
        agent = next((x for x in c.execute(select(db.agent).where(a.team_id == viewer.team_id, a.owner_id == viewer.person_id, a.stopped_at.is_(None)).order_by(a.created_at.desc())).all()
                      if crew.ours(store, x)), None)
    if agent is None:
        raise Refused(409, "no_ai", "You disconnected all your AIs in this copy. Start a new copy to try this.")
    record.activity(store, agent, "reading")
    handoff.take(store, Viewer(viewer.team_id, viewer.person_id, agent.id), "", known=handoff_id)


class Stage:
    """Runs the simulated teams, one step at a time, on one thread. It rests until something changes in a demo copy."""

    def __init__(self, store, pace: float = PACE):
        self.store, self.pace = store, pace
        self.often, self.changes = Often(store.clock), access.Limits(store.clock, CHANGES)
        self.calls = access.Limits(store.clock, OWN_CALLS)
        self.until: dict[str, int] = {}
        self.due: list[tuple[float, str]] = []
        self.waiting: set[str] = set()
        self.failed: dict[str, int] = {}  # how often in a row
        self.bell, self.closed, self.thread = threading.Condition(), False, None
        store.live.also = self.wake

    def know(self, team_id: str, until: int) -> None:
        with self.bell:
            self.until[team_id] = until
        self.wake(team_id)

    def wake(self, team_id: str, later: float = 0) -> None:
        """Something changed there. Look again in a moment."""
        if team_id not in self.until:  # a real team
            return
        with self.bell:
            if self.closed or team_id not in self.until or team_id in self.waiting:
                return
            self.waiting.add(team_id)
            heapq.heappush(self.due, (time.monotonic() + self.pace + later, team_id))
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="demo", daemon=True)
                self.thread.start()
            self.bell.notify()

    def _next(self) -> str | None:
        """The team whose turn it is. "" when a copy ended."""
        with self.bell:
            while not self.closed:
                now = self.store.clock()
                if any(x <= now for x in self.until.values()):
                    self.until = {k: x for k, x in self.until.items() if x > now}
                    return ""
                if self.due and self.due[0][0] <= time.monotonic():
                    team_id = heapq.heappop(self.due)[1]
                    self.waiting.discard(team_id)
                    return team_id
                ends = (min(self.until.values()) - now) / 1000 + 1 if self.until else 3600
                self.bell.wait(min(ends, self.due[0][0] - time.monotonic() if self.due else ends, 3600))
        return None

    def _run(self) -> None:
        while (team_id := self._next()) is not None:
            try:
                if team_id == "":
                    sweep(self.store)
                elif team_id in self.until:
                    more = tick(self.store, team_id)
                    self.failed.pop(team_id, None)
                    if more:
                        self.wake(team_id)
            except Refused:
                pass  # the visitor changed something at the same moment. That change wakes this again
            except Exception as error:
                log.warning("A step of the demo failed: %s", type(error).__name__)
                if team_id:  # a database that blinked is soon back. After about 2 minutes only a change wakes it
                    self.failed[team_id] = times = self.failed.get(team_id, 0) + 1
                    if times <= 6:
                        self.wake(team_id, 2.0 ** times)

    def close(self) -> None:
        with self.bell:
            self.closed = True
            self.bell.notify()
        if self.thread:
            self.thread.join(5)
        if getattr(self.store, "crew", None):
            self.store.crew.close()


def begin(store, tools=None) -> None:
    """When the server starts: what ended is deleted, and the other copies go on where they were."""
    store.tools = tools
    crew.begin(store)
    store.demo = Stage(store)
    sweep(store)
    with store.engine.connect() as c:
        there = c.execute(select(db.team.c.id, db.team.c.demo_until).where(db.team.c.demo_until.is_not(None))).all()
    for team_id, until in there:
        store.demo.know(team_id, until)
    # The first ripple or import after a start loads LangGraph, which takes 5 seconds on the free host. Better now than while somebody waits.
    ripple.warm()
