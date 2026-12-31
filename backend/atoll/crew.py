"""The crew: real AI agents that bring their own small files in line after a person changed a decision. Only in the demo's made-up team.

Each part of a change is one run of a LangGraph flow: read the brief, work, check, confirm. An agent reaches Atoll only through the same MCP
tools, address and key check as any other AI, so it can do nothing that they cannot. The planner in ripple.py still decides who may start
when. The flow is saved after every step and holds only IDs, so a restart goes on where it was.

What is a rule here, and not left to a model: no file is confirmed before the Critic passed it, a failed check goes back at most twice and then
to a person, and every run has a limit for steps, time and calls. Without the model, a script finishes the work and is labelled as simulated.
"""

import contextlib
import logging
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import insert, select, update

from . import access, crew_work, db, helper, hosted, record, ripple
from .access import Refused, Viewer, digest
from .record import new_id
from .redact import redact

log = logging.getLogger("uvicorn.error")
FILES = Path(__file__).with_name("crew_files")
TRIES = 3  # the first, and twice more after the Critic said no
TURNS = 5  # turns of one agent between two checks
ASKS = 1  # questions to other agents for one part
STEPS = 40  # of one flow, whatever happens
SECONDS = 150  # for one part, waiting for the model included
PATIENCE = 25.0  # for one answer
KEPT = 20  # calls of a copy that questions from a visitor's own AI may not use up
AGENTS = 6  # that work at the same time on this server
AWAY = 45_000  # ms without a sign of life, after which another server may go on with a run
WAITS = ("resting", "busy", "too many calls")
RISKY = re.compile(r"\b(delet\w*|drop\w*|empt(?:y|ies)|overwrit\w*|wip\w*|remov\w*|restor\w*)\b", re.I)


class Off(Exception):
    """The model cannot do this now. The script finishes."""


class Closing(Exception):
    """The server stops. The next one goes on from the saved step."""


def key_of(store, agent_id: str) -> str:
    """The key of a crew agent. It is worked out from the server's secret, so only its hash is ever stored."""
    return "a_" + record.keyed(store.secret, "crew", agent_id)


def ours(store, agent) -> bool:
    """Is this one of the made-up AIs, and not one that the visitor connected?"""
    return agent is not None and agent.key_hash == digest(key_of(store, agent.id))


def why_off(store, c, team_id: str) -> str:
    """Why no real agent can work here now. "" if they can."""
    h = helper.of(store)
    if not h.key or getattr(store, "tools", None) is None:
        return "This server has no AI model."
    if not c.scalar(select(db.team.c.helper_on).where(db.team.c.id == team_id)):
        return "You switched the AI model off."
    left, day = helper.demo_left(store, c, team_id, crew=True)
    if left <= 0:
        return "The agents used up the AI calls of this copy."
    if day <= 0:
        return "All demos together used up today's budget."
    if h.resting - time.monotonic() > 40:
        return "The AI model does not answer now."
    return ""


class Run:
    """Everything about one part, read fresh for every step."""

    def __init__(self, store, c, run_id: str):
        r, q, f, a = db.crew_run.c, db.ripple_part.c, db.workfile.c, db.agent.c
        self.row = c.execute(select(db.crew_run).where(r.id == run_id)).first()
        self.part = self.row and c.execute(select(db.ripple_part).where(q.id == self.row.part_id)).first()
        self.gone = self.part is None
        if self.gone:
            return
        self.id, self.team = run_id, self.row.team_id
        self.change = c.execute(select(db.ripple).where(db.ripple.c.id == self.part.ripple_id)).one()
        self.agent = c.execute(select(db.agent).where(a.id == self.row.agent_id)).one()
        self.viewer = Viewer(self.team, self.agent.owner_id, self.agent.id)
        self.file = c.execute(select(db.workfile).where(f.id == self.row.file_id)).first() if self.row.file_id else None
        self.open = self.row.state == "working" and not self.part.ended and not self.part.confirmed_at and self.part.note == self.row.note \
            and not self.change.paused_at and self.change.state != "taken" and self.agent.stopped_at is None

    def told(self, c) -> dict:
        """What get_brief says about this part, without marking anything as seen. Only what the decision says, not whose it is."""
        said = ripple._told(c, self.viewer, self.part)
        for k in ("decision_now", "decision_before"):
            if isinstance(said[k], list):
                said[k] = [{n: x[n] for n in ("subject", "value", "text", "reason") if x.get(n)} for x in said[k]]
        return said


def _value(cards) -> str:
    return " ".join(f"{x.get('value') or ''}" for x in cards) if isinstance(cards, list) else ""


def _since(steps: list) -> list:
    """The steps since the last start. After "try again" the old ones no longer count."""
    last = max((i for i, s in enumerate(steps) if s.kind == "again"), default=-1)
    return steps[last + 1:]


def _file_in_use(c, p, agent_id: str, but: str) -> bool:
    """Another change is being worked into the same file."""
    f, r = db.workfile.c, db.crew_run.c
    if p.item_kind != "work":
        return False
    file = c.scalar(select(f.id).where(f.work_id == p.item_id, f.agent_id == agent_id))
    return file is not None and c.scalar(select(r.id).where(r.file_id == file, r.state == "working", r.id != but).limit(1)) is not None


class Crew:
    def __init__(self, store):
        self.store, self.me = store, secrets.token_hex(8)
        self.pool = ThreadPoolExecutor(AGENTS, thread_name_prefix="crew")
        self.places, self.lock = threading.BoundedSemaphore(4), threading.Lock()
        self.busy: set[str] = set()
        self.calls: dict[str, int] = {}
        self.unanswered: set[str] = set()
        self.queued: set[str] = set()  # runs that wait for their turn with the model
        self.stopping = threading.Event()

    def close(self) -> None:
        self.stopping.set()
        self.pool.shutdown(wait=True, cancel_futures=True)

    # Starting

    def take_on(self, p, agent) -> float | None:
        """Gives a part to its agent, or goes on with it after a restart. Seconds after which to look again, or None."""
        r, now = db.crew_run.c, self.store.clock()
        with record.change(self.store, p.team_id) as w:
            row = w.c.execute(select(db.crew_run).where(r.part_id == p.id, r.note == p.note).order_by(r.started_at.desc())).first()
            if row and (row.id in self.busy or row.state in ("person", "done")):
                return None
            if row and row.state == "working" and row.server != self.me and now - row.beat_at < AWAY:
                return (AWAY - (now - row.beat_at)) / 1000 + 1  # the server before this one may still be at it
            if _file_in_use(w.c, p, agent.id, row.id if row else ""):
                return 2.0  # one after the other, or the second would write over the first
            if row is None:
                f = db.workfile.c
                file = w.c.execute(select(db.workfile).where(f.work_id == p.item_id, f.agent_id == agent.id)).first() if p.item_kind == "work" else None
                run_id = new_id()
                w.c.execute(insert(db.crew_run).values(
                    team_id=p.team_id, id=run_id, part_id=p.id, agent_id=agent.id, file_id=file.id if file else None, note=p.note, state="working", by="agents", server=self.me,
                    tries=0, calls=0, old=file.text if file else "", draft="", reason="", started_at=now, beat_at=now))
                w.event("crew_started", ("agent", agent.id), p.only_for, agent_id=agent.id, other_id=run_id)
            else:
                run_id = row.id
                fresh = {} if row.state == "working" else {"started_at": now, "tries": 0, "draft": "", "reason": "", "state": "working", "by": "agents"}
                if fresh and row.file_id:
                    fresh["old"] = w.c.scalar(select(db.workfile.c.text).where(db.workfile.c.id == row.file_id))
                w.c.execute(update(db.crew_run).where(r.id == run_id).values(server=self.me, beat_at=now, **fresh))
                if fresh:
                    n = len(w.c.execute(select(db.crew_step.c.id).where(db.crew_step.c.run_id == run_id)).all()) + 1
                    w.c.execute(insert(db.crew_step).values(team_id=p.team_id, id=new_id(), run_id=run_id, agent_id=agent.id, n=n, kind="again", why="It starts this part again.", said="", ok=True, at=now))
                    w.event("crew_started", ("agent", agent.id), p.only_for, agent_id=agent.id, other_id=run_id)
            self.busy.add(run_id)
        try:
            self.pool.submit(self._go, run_id, p.team_id)
        except RuntimeError:  # the server stops
            self.busy.discard(run_id)
        return None

    def _go(self, run_id: str, team_id: str) -> None:
        settings = {"configurable": {"thread_id": "crew-" + run_id}, "recursion_limit": STEPS}
        try:
            for tries in range(6):
                try:
                    with ripple._saver(self.store) as saver:
                        graph = _graph(self, saver)
                        start = None if graph.get_state(settings).next else {"run": run_id, "go": "brief"}
                        for _ in graph.stream(start, settings, stream_mode="values", durability="sync"):
                            if self.stopping.is_set():
                                raise Closing
                        saver.delete_thread("crew-" + run_id)
                    return
                except Closing:
                    return
                except Refused as refused:
                    if refused.status in (401, 404):  # the copy ended, or its AI was disconnected
                        with ripple._saver(self.store) as saver:
                            saver.delete_thread("crew-" + run_id)
                        with contextlib.suppress(Refused):  # the copy itself may be gone
                            self.end(run_id, "stopped", "This AI was disconnected.")
                        return
                    log.warning("The crew was refused: %s", refused.code)
                except Exception as error:  # a lost connection, most of all. The saved step is still there
                    log.warning("A step of the crew failed: %s", type(error).__name__)
                if self.stopping.wait(min(20, 1.5 * 2 ** tries)):
                    return
            self.end(run_id, "person", "Something went wrong on this server, and it did not get better. Let the agent try again.")
            with ripple._saver(self.store) as saver:
                saver.delete_thread("crew-" + run_id)
        except Exception as error:
            log.warning("The crew gave up on a part: %s", type(error).__name__)
        finally:
            self.calls.pop(run_id, None)
            self.queued.discard(run_id)
            self.busy.discard(run_id)
            if getattr(self.store, "demo", None):
                self.store.demo.wake(team_id, 1)

    def letters(self, team_id: str) -> None:
        """An AI that the visitor connected may ask the crew's agents something. They answer from their own files."""
        m, a, f = db.message.c, db.agent.c, db.workfile.c
        with db.reading(self.store.engine) as c:
            agents = {x.id: x for x in c.execute(select(db.agent).where(a.team_id == team_id, a.stopped_at.is_(None)))}
            files = {x.agent_id: x for x in c.execute(select(db.workfile).where(f.team_id == team_id))}
            rows = c.execute(select(db.message).where(m.team_id == team_id, m.kind.in_(("ask", "reply")), m.state == "sent").order_by(m.created_at)).all()
            answered = {(x.thread, x.from_agent) for x in rows if x.kind == "reply"}
            todo = [x for x in rows if x.kind == "ask" and x.to_agent in files and ours(self.store, agents.get(x.to_agent)) and x.from_agent in agents
                    and not ours(self.store, agents[x.from_agent]) and (x.thread, x.to_agent) not in answered and x.id not in self.busy and x.id not in self.unanswered]
            k = db.card.c
            known = [f"{r.subject}: {r.value or r.text}"[:120] for r in c.execute(select(db.card).where(k.team_id == team_id, k.in_force.is_(True), k.shared_at.is_not(None)).limit(25))] if todo else []
        for x in todo:
            self.busy.add(x.id)
            self.pool.submit(self._letter, x, agents[x.to_agent], files[x.to_agent].text, known)

    def _letter(self, x, agent, text: str, known: list[str]) -> None:
        h, until = helper.of(self.store), time.monotonic() + SECONDS
        try:
            ask = h.asker(Viewer(x.team_id, agent.owner_id, agent.id), PATIENCE, crew=True)
            while True:
                with self.store.engine.connect() as c:
                    if helper.demo_left(self.store, c, x.team_id, crew=True)[0] <= KEPT:
                        return  # what is left is for the agents' own work. The stand-in has answered already
                if self.stopping.is_set() or time.monotonic() > until:
                    return
                if wait := h.turn():
                    self.stopping.wait(min(wait, 2))
                    continue
                try:
                    said = crew_work.answer(ask, agent.name, {"decisions_in_force": known}, text, x.text)
                    break
                except hosted.Failed as error:
                    if str(error) not in WAITS:
                        raise
                    self.stopping.wait(min(3, error.wait or 1))
            self.tool(agent, "get_brief")
            self.tool(agent, "reply", message=x.id, answer=said)
        except (hosted.Failed, Refused, ConnectionError) as error:
            log.info("A question to the crew was not answered: %s", error)
        finally:
            self.unanswered.add(x.id)  # once is enough: it never tries for ever
            self.busy.discard(x.id)

    # What every step needs

    def load(self, run_id: str) -> Run:
        with db.reading(self.store.engine) as c:
            x = Run(self.store, c, run_id)
            if not x.gone:
                x.brief = x.told(c)
                x.others = self._others(c, x)
                k = db.card.c
                x.decisions = [f"{r.subject}: {r.value or r.text}"[:120] for r in c.execute(access.cards(x.viewer, k.in_force.is_(True)).order_by(k.agreed_at.desc()).limit(25))]
        return x

    def _others(self, c, x: Run) -> list[dict]:
        a, f = db.agent.c, db.workfile.c
        return [{"name": r.name, "keeps": r.file, "about": r.about} for r in c.execute(
            select(a.name, f.name.label("file"), f.about).join(db.workfile, f.agent_id == a.id).where(a.team_id == x.team, a.id != x.agent.id, a.stopped_at.is_(None)))]

    def step(self, x: Run, kind: str, why: str = "", said: str = "", ok: bool = True, agent=None, **values) -> None:
        """Writes down one thing that really happened, for the page and for the agent's next turn."""
        agent, s = agent or x.agent, db.crew_step.c
        with record.change(self.store, x.team) as w:
            server = w.c.scalar(select(db.crew_run.c.server).where(db.crew_run.c.id == x.id))
            if server is None:
                raise access.missing()
            if server != self.me:
                raise Closing  # another server took this over
            n = len(w.c.execute(select(s.id).where(s.run_id == x.id)).all()) + 1
            w.c.execute(insert(db.crew_step).values(team_id=x.team, id=new_id(), run_id=x.id, agent_id=agent.id, n=n, kind=kind, why=redact(why)[:300], said=redact(said)[:1500], ok=ok, at=w.now))
            w.c.execute(update(db.crew_run).where(db.crew_run.c.id == x.id).values(beat_at=w.now, calls=db.crew_run.c.calls + self.calls.pop(x.id, 0), **values))
            w.event("crew_step", ("agent", agent.id), x.part.only_for, agent_id=agent.id, other_id=x.id, detail=kind)

    def end(self, run_id: str, state: str, reason: str = "", by: str | None = None) -> None:
        with record.change(self.store, self._team(run_id)) as w:
            r = db.crew_run.c
            row = w.c.execute(select(db.crew_run).where(r.id == run_id)).first()
            if row is None or row.state == state or row.server != self.me:
                return
            w.c.execute(update(db.crew_run).where(r.id == run_id).values(state=state, reason=reason[:600], ended_at=w.now, **({"by": by} if by else {})))
            only = w.c.scalar(select(db.ripple_part.c.only_for).where(db.ripple_part.c.id == row.part_id))
            w.event("crew_ended", ("agent", row.agent_id), only, agent_id=row.agent_id, other_id=run_id, detail=state)

    def _team(self, run_id: str) -> str:
        with self.store.engine.connect() as c:
            return c.scalar(select(db.crew_run.c.team_id).where(db.crew_run.c.id == run_id)) or ""

    def tool(self, agent, name: str, **arguments) -> dict:
        """Calls one of Atoll's MCP tools with this agent's own key, through the same door as every other AI."""
        return self.store.tools(key_of(self.store, agent.id), name, arguments)

    def think(self, x: Run, work):
        """Asks the model, and waits its turn: the company allows 25 calls a minute for everybody together. Two bad answers are tried again."""
        h, bad, beat = helper.of(self.store), 0, time.monotonic()
        ask = h.asker(x.viewer, PATIENCE, crew=True)

        def counted(rules, words, *rest):
            self.calls[x.id] = self.calls.get(x.id, 0) + 1
            return ask(rules, words + ("\n<note>Your last answer was not usable JSON. Write it on one line, without empty lines.</note>" if bad else ""), *rest)
        while True:
            if self.stopping.is_set():
                raise Closing
            if self.store.clock() - x.row.started_at > SECONDS * 1000:
                raise Off("It took too long.")
            with self.store.engine.connect() as c:
                if why := why_off(self.store, c, x.team):
                    raise Off(why)
            if time.monotonic() - beat > 10:
                beat = time.monotonic()
                with db.writing(self.store.engine) as c:
                    c.execute(update(db.crew_run).where(db.crew_run.c.id == x.id, db.crew_run.c.server == self.me).values(beat_at=self.store.clock()))
            if wait := h.turn():
                self.queued.add(x.id)
                self.stopping.wait(min(wait, 2))
                continue
            self.queued.discard(x.id)
            try:
                with self.places:
                    return work(counted)
            except hosted.Failed as error:
                why = str(error)
                if why == "a limit is reached":
                    raise Off("A limit for AI calls is reached.") from None
                if why in WAITS:
                    self.queued.add(x.id)
                    self.stopping.wait(min(3, error.wait or 3))
                    continue
                bad += 1
                log.warning("The crew's model gave no usable answer: %s", why)
                self.step(x, "model_failed", "The AI model did not answer properly." if bad < 3 else "The AI model failed three times.", ok=False)
                if bad >= 3:
                    raise Off("The AI model failed three times.") from None

    # The steps

    def brief(self, x: Run) -> str:
        got = self.tool(x.agent, "get_brief")
        mine = next((n for n in got.get("changes_for_you", ()) if n["change"] == x.part.id), None)
        now = mine and mine["decision_now"]
        self.step(x, "get_brief", "A decision that its work relies on changed.", " ".join(f"{n['subject']}: {n.get('value') or n.get('text')}." for n in now) if isinstance(now, list) else now or got.get("refused", ""))
        if x.part.note == "back" and x.file:
            return "undo"
        return "work" if x.file else "card"

    def _was(self, x: Run):
        """The run that changed this file for the change that is now turned back."""
        r = db.crew_run.c
        with self.store.engine.connect() as c:
            return c.execute(select(db.crew_run).where(r.part_id == x.part.id, r.note != "back", r.file_id == x.file.id, r.draft != "").order_by(r.started_at.desc())).first()

    def undo(self, x: Run) -> str:
        """Putting a file back needs no model."""
        was = self._was(x)
        if was and x.file.text == was.draft:
            self.step(x, "undo", "The change was turned down, so it puts its file back.", f"{x.file.name} is as it was before.", draft=was.old, by="code")
            return "confirm"
        if not was:
            self.step(x, "undo", "The change was turned down. This file was not changed for it.", draft=x.file.text, by="code")
            return "confirm"
        return "work"  # somebody changed it since

    def work(self, x: Run) -> str:
        with self.store.engine.connect() as c:
            s = db.crew_step.c
            done = _since(c.execute(select(db.crew_step).where(s.run_id == x.id).order_by(s.n)).all())
        turns = 0
        for d in done:
            turns = 0 if d.kind in ("critic_code", "critic_model") else turns + (d.kind == "plan")
        if turns >= TURNS:
            self.end(x.id, "person", f"It did not finish in {TURNS} turns.")
            return "end"
        before = [{"tool": d.kind, "why": d.why, "result": d.said[:700]} for d in done if d.kind not in ("get_brief", "found", "plan", "model_failed")][-10:]
        text = x.row.draft or x.file.text
        brief = {"your_task": x.brief["your_part"], "what_to_do": x.brief["what_to_do"], "decision_now": x.brief["decision_now"], "decision_before": x.brief["decision_before"],
                 "other_decisions_in_force": x.decisions, "other_agents": x.others, "names_to_keep": dict(zip(("server", "database"), crew_work.addresses(x.row.old))) | {"user": "none, leave it out"}, **({"sentences_to_keep": keep} if (keep := crew_work.still_said(x.file.name, x.row.old, _value(x.brief["decision_before"]), _value(x.brief["decision_now"]))) else {}), **({"usual_forms": form} if (form := crew_work.HINTS.get(crew_work.product(_value(x.brief["decision_now"])))) else {}),
                 "turns_left": TURNS - turns, "questions_left": max(0, ASKS - sum(d.kind == "ask_agent" for d in done))}
        said = self.think(x, lambda ask: crew_work.work(ask, x.agent.name, x.file.name, text, brief, before))
        lines = text.split("\n")
        if said["out_of_date"]:
            self.step(x, "found", "It read its file and looked for what no longer fits.", "\n".join(f"Line {f['line']}: {lines[f['line'] - 1].strip()[:90]}\n→ {f['why']}" for f in said["out_of_date"][:8]))
        self.step(x, "plan", "Its plan for this turn.", "\n".join(f"{n}. {p}" for n, p in enumerate(said["plan"], 1)))
        again = finished = False
        x.asked = sum(d.kind == "ask_agent" and d.ok for d in done)
        draft, tried = x.row.draft, any(d.kind == "try_action" for d in done)
        for call in said["calls"]:
            tool, why, words = call["tool"], call["why"], call["text"]
            if tool == "edit_file" and redact(words) != words:
                return self._no(x, "critic_code", ["The new file holds something that looks like a password or a key. It was not saved."])
            if tool == "edit_file":
                draft = words
                record.activity(self.store, x.agent, "using_tool")
                self.step(x, tool, why, f"Wrote a new version of {x.file.name}. It counts only after the check.", draft=draft)
            elif tool == "find_decision":
                got = self.tool(x.agent, tool, question=words[:600])
                self.step(x, tool, why, f"“{words[:200]}” " + (got.get("refused") or " ".join(f"{k['subject']}: {k.get('value') or k.get('text')}." for k in got.get("found", ())[:4]) or got.get("message", "")), not got.get("refused"))
                again = True
            elif tool == "try_action":
                again |= self._try(x, why, words)
                tried = True
            elif tool == "ask_agent":
                again |= self._ask(x, call)
            elif tool == "ask_person" and x.file.name.endswith(".md") and RISKY.search(words) and not any(d.kind == "ask_person" for d in done):
                # The agent only writes a guide. Whoever follows it later needs the yes, not the agent now.
                self.step(x, tool, why, f"“{words[:300]}” Atoll: You are not doing this step, you only describe it. Write in the file that a person must agree before this step, and go on. If you still cannot, ask again.", False)
                again = True
            elif tool == "ask_person":
                self.step(x, tool, why, words[:600])
                self.end(x.id, "person", words)
                record.activity(self.store, x.agent, "waiting")
                return "end"
            elif tool == "confirm_change":
                finished = True
        if again or not finished:
            return "work"
        was = x.row.old.split("\n")
        risk = [n.strip() for n in draft.split("\n") if n not in was and RISKY.search(n)] if x.file.name.endswith(".md") else []
        if risk and not tried and self._try(x, "Its file tells people to do something that is hard to undo, so a rule asks for this check.", risk[0].lstrip("0123456789.-* ")[:500]):
            return "work"
        return "check"

    def _try(self, x: Run, why: str, words: str) -> bool:
        """True: Atoll says to ask a person first, so the agent has to look at its file again."""
        got = self.tool(x.agent, "try_action", step=words[:600])
        self.step(x, "try_action", why, f"“{words[:300]}” Atoll: " + (got.get("refused") or got.get("message", ""))[:700], got.get("answer") != "ask" and not got.get("refused"))
        return got.get("answer") == "ask"

    def _ask(self, x: Run, call: dict) -> bool:
        """One agent asks another one with the real tool, and that one answers from its own file, also with the real tool."""
        name = next((o["name"] for o in x.others if o["name"].casefold().replace("'", "’") == call["to"].casefold().replace("'", "’")), None)
        if name is None:
            self.step(x, "ask_agent", call["why"], f"There is no agent “{call['to']}” that keeps a file.", False)
            return True
        if x.asked >= ASKS:
            self.step(x, "ask_agent", call["why"], f"To {name}: “{call['text'][:200]}” Not sent: it has no question left, and has to work with what it knows.", False)
            return True
        x.asked += 1
        got = self.tool(x.agent, "ask_agent", to=name, question=call["text"][:600])
        self.step(x, "ask_agent", call["why"], f"To {name}: “{call['text'][:400]}”" + (f" {got['refused']}" if got.get("refused") else ""), not got.get("refused"))
        if not got.get("message"):
            return True
        with db.reading(self.store.engine) as c:
            a, f = db.agent.c, db.workfile.c
            other = c.execute(select(db.agent).where(a.team_id == x.team, a.name == name, a.stopped_at.is_(None))).first()
            file = other and c.execute(select(db.workfile).where(f.agent_id == other.id)).first()
        if other is None or file is None or not ours(self.store, other):
            return True
        said = self.think(x, lambda ask: crew_work.answer(ask, name, {"other_decisions_in_force": x.decisions, "decision_now": x.brief["decision_now"]}, file.text, call["text"][:600]))
        sent = self.tool(other, "reply", message=got["message"], answer=said)
        self.step(x, "reply", f"{x.agent.name} asked it.", f"{name}: “{said}”" + (f" {sent['refused']}" if sent.get("refused") else ""), not sent.get("refused"), agent=other)
        return True

    def check(self, x: Run) -> str:
        """The Critic. Code first, because it cannot be talked into anything. Then the model."""
        old, new = x.row.old, x.row.draft or x.file.text
        before, now = _value(x.brief["decision_before"]), _value(x.brief["decision_now"])
        s = db.crew_step.c
        with self.store.engine.connect() as c:
            warned = any(d.kind == "try_action" and not d.ok for d in _since(c.execute(select(db.crew_step).where(s.run_id == x.id).order_by(s.n)).all()))
        found = crew_work.check_with_code(x.file.name, old, new, before, now)
        if warned and x.file.name.endswith(".md") and not crew_work.asks_first(old, new):
            found.append("Atoll said to ask a person before the risky step, and the new file does not say that a person must agree first.")
        if found:
            return self._no(x, "critic_code", found)
        why = crew_work.cannot_check(x.file.name, old, new, before, now)
        if why and crew_work.product(now) and "moves money" not in why:  # a database that Atoll knows, so the agent can do it in a way that can be checked
            return self._no(x, "critic_code", [why + " Use the plain commands and the usual library, without extras."])
        if why:
            self.step(x, "critic_code", "No AI may confirm what code cannot check. This goes to a person.", why, False)
            self.end(x.id, "person", f"{why} So no AI may confirm this version of {x.file.name}. Look at it below. The file itself stays as it was, until a person changes it.")
            record.activity(self.store, x.agent, "waiting")
            return "end"
        self.step(x, "critic_code", "Plain code looked for the old choice, lost parts and broken code.", "Nothing found.")
        found = self.think(x, lambda ask: crew_work.check_file(ask, x.brief["decision_before"], x.brief["decision_now"], old, new, warned))
        if found:
            return self._no(x, "critic_model", found)
        self.step(x, "critic_model", "The Critic's model compared the file before and after with the decision.", "It passed.")
        return "confirm"

    def _no(self, x: Run, kind: str, found: list[str]) -> str:
        tries = x.row.tries + 1
        broken = tries < TRIES and kind == "critic_code" and any(n in " ".join(found) for n in ("not valid Python", "is empty", "much shorter"))
        if broken:
            found = [*found, "It starts again from the old file."]  # repairing a broken version went wrong more often
        self.step(x, kind, "The Critic refused this version." + (" The agent gets the reason and tries again." if tries < TRIES else ""), "\n".join(found), False, tries=tries, **({"draft": ""} if broken else {}))
        if tries < TRIES:
            return "work"
        self.end(x.id, "person", "The Critic refused its work three times. The last reason: " + " ".join(found))
        record.activity(self.store, x.agent, "waiting")
        return "end"

    def card(self, x: Run) -> str:
        """Another decision that was built on the old one. An AI may not change it. It checks whether its words still hold."""
        row, told = self._card_of(x)
        before, now = x.brief["decision_before"], x.brief["decision_now"]
        holds, why = self.think(x, lambda ask: crew_work.holds(ask, x.agent.name, told, before, now))
        what = f"“{row.subject}: {row.value}”" if row else f"“{x.brief['your_part']}”"
        self.step(x, "looked", f"Can {what} stay as it is?", ("Yes. " if holds else "No. ") + why, holds)
        if not holds:
            self.end(x.id, "person", f"{what} may no longer be right: {why} Only a person can change a decision. If it can stay, go on without this part.")
            record.activity(self.store, x.agent, "waiting")
            return "end"
        words = " ".join(told.values())
        found = [f"“{m.group(0)}” is still in its words." for p in crew_work.marks(_value(before), _value(now)) if (m := p.search(words))]
        kind = "critic_code"
        if not found:
            kind, found = "critic_model", self.think(x, lambda ask: crew_work.check_card(ask, before, now, told))
        if found:
            self.step(x, kind, "The Critic does not agree.", "\n".join(found), False, tries=x.row.tries + 1)
            self.end(x.id, "person", f"The agent says that {what} can stay, and the Critic does not agree: " + " ".join(found))
            record.activity(self.store, x.agent, "waiting")
            return "end"
        self.step(x, "critic_model", "Code and the Critic's model looked for something that is wrong now.", "It passed.")
        return "confirm"

    def _card_of(self, x: Run) -> tuple:
        with db.reading(self.store.engine) as c:
            k = db.card.c
            row = c.execute(access.cards(x.viewer, k.id == x.part.item_id)).first() if x.part.item_kind == "card" else None
        return row, {"subject": row.subject, "value": row.value, "text": row.text} if row else {"task": x.brief["your_part"]}

    def _write(self, x: Run, was: str, text: str) -> bool:
        """False: somebody else changed the file since, so this version does not fit any more."""
        with record.change(self.store, x.team) as w:
            f = db.workfile.c
            there = w.c.scalar(select(f.text).where(f.id == x.file.id))
            if there not in (was, text):
                return False
            if there != text:
                w.c.execute(update(db.workfile).where(f.id == x.file.id).values(text=text, changed_at=w.now))
                w.event("file_changed", ("agent", x.agent.id), x.part.only_for, agent_id=x.agent.id, other_id=x.file.id)
            return True

    def _word(self, x: Run, changed: bool, direct: bool) -> dict:
        result = "changed" if changed else "unchanged"
        if not direct:
            return self.tool(x.agent, "confirm_change", change=x.part.id, result=result)
        try:
            ripple.confirm(self.store, x.viewer, x.part.id, result)
            return {"message": "Confirmed."}
        except Refused as refused:
            return {"refused": refused.message}

    def confirm(self, x: Run, direct: bool = False) -> str:
        """First the file, then the word. If Atoll does not take the word, the file goes back."""
        changed = bool(x.file) and bool(x.row.draft) and x.row.draft != x.row.old
        if x.file and x.row.draft and not self._write(x, x.row.old, x.row.draft):
            with self.store.engine.connect() as c:
                now = c.scalar(select(db.workfile.c.text).where(db.workfile.c.id == x.file.id))
            self.step(x, "again", "Somebody changed the file in the meantime, so it starts from the new one.", old=now, draft="")
            return "work"
        try:
            got = self._word(x, changed, direct)
        except Refused:  # it was disconnected at this moment
            if x.file and x.row.draft:
                self._write(x, x.row.draft, x.row.old)
            raise
        if got.get("refused"):
            if x.file and x.row.draft:
                self._write(x, x.row.draft, x.row.old)
            self.step(x, "confirm_change", "Atoll did not take its word.", got["refused"], False)
            self.end(x.id, "stopped", got["refused"])
            return "end"
        self.step(x, "confirm_change", "Its work is in line." if changed else "Nothing had to change.", "Atoll: " + got.get("message", ""))
        self.end(x.id, "done")
        return "end"

    def script(self, x: Run, why: str) -> str:
        """No model. A script does the part that was written for this story, and says that it is one. It never claims more than code can see."""
        before, now = _value(x.brief["decision_before"]), _value(x.brief["decision_now"])
        known, text = before.strip() == "MongoDB" and now.strip() == "Postgres", None
        old = x.file and any(m.search(x.row.old) for m in crew_work.marks(before, now))
        if x.file and known and x.row.old == (FILES / x.file.name).read_text(encoding="utf-8"):
            text = (FILES / "after" / x.file.name).read_text(encoding="utf-8")
        elif x.file:  # also when the file does not name the old choice: the new one may ask for something that is missing
            self.step(x, "script", why, "The script has no text for this change, " + ("and the file still says the old thing." if old else "and cannot judge whether the file fits it."), False)
            self.end(x.id, "person", f"{why} {x.file.name} " + (f"still says “{before}”." if old else "was not checked.") + " Let the agent try again later, or go on without it.", "script")
            return "end"
        elif not known or any(m.search(" ".join(str(v) for v in self._card_of(x)[1].values())) for m in crew_work.marks(before, now)):
            self.step(x, "script", why, "A script cannot judge whether these words still fit.", False)
            self.end(x.id, "person", f"{why} “{x.brief['your_part']}” was not checked. Look at it yourself, or go on without it.", "script")
            return "end"
        self.step(x, "script", why, "A script finished this part. No AI did this work." + (f" It wrote {x.file.name}." if text else ""), draft=text or x.row.old, by="script")
        return "confirm"


def _graph(crew: Crew, saver):
    from typing import TypedDict

    from langgraph.graph import END, START, StateGraph

    class State(TypedDict):
        run: str
        go: str

    def node(work):
        def one(state: State) -> dict:
            if crew.stopping.is_set():
                raise Closing
            x = crew.load(state["run"])
            if x.gone:
                raise access.missing()
            if x.row.server != crew.me:
                raise Closing
            if not x.open:
                if x.row.state == "working":  # an objection, a newer change, or a person who went on without it
                    crew.end(x.id, "done" if x.part.confirmed_at else "stopped", "This part was put on hold or is no longer needed.")
                return {"go": "end"}
            try:
                return {"go": work(x)}
            except Off as off:
                return {"go": crew.script(x, str(off))}
        return one
    steps = {"brief": crew.brief, "undo": crew.undo, "work": crew.work, "card": crew.card, "check": crew.check, "confirm": crew.confirm}
    graph = StateGraph(State)
    for name, work in steps.items():
        graph.add_node(name, node(work))
        graph.add_conditional_edges(name, lambda s: s["go"], {**{x: x for x in steps}, "end": END})
    graph.add_edge(START, "brief")
    return graph.compile(checkpointer=saver)


def waits(store, p) -> bool:
    """This part needs a person, or an agent is still at it."""
    r = db.crew_run.c
    with store.engine.connect() as c:
        row = c.execute(select(db.crew_run).where(r.part_id == p.id, r.note == p.note).order_by(r.started_at.desc())).first()
        keeper = ripple._keeper(c, p)[0]
        if keeper and _file_in_use(c, p, keeper, row.id if row else ""):
            return True
    return row is not None and (row.state in ("person", "done") or row.id in store.crew.busy)


def by_script(store, p, agent) -> None:
    """The whole part without a model, for a server that has none."""
    crew = store.crew
    r = db.crew_run.c
    with record.change(store, p.team_id) as w:
        there = w.c.execute(select(db.crew_run).where(r.part_id == p.id, r.note == p.note).order_by(r.started_at.desc())).first()
        if there and (there.state in ("person", "done") or there.id in crew.busy):
            return
        run_id = there.id if there else new_id()
        if there:
            w.c.execute(update(db.crew_run).where(r.id == run_id).values(server=crew.me, state="working"))
        if there is None:
            f = db.workfile.c
            file = w.c.execute(select(db.workfile).where(f.work_id == p.item_id, f.agent_id == agent.id)).first() if p.item_kind == "work" else None
            w.c.execute(insert(db.crew_run).values(
                team_id=p.team_id, id=run_id, part_id=p.id, agent_id=agent.id, file_id=file.id if file else None, note=p.note, state="working", by="script", server=crew.me, tries=0, calls=0,
                old=file.text if file else "", draft="", reason="", started_at=w.now, beat_at=w.now))
            w.event("crew_started", ("agent", agent.id), p.only_for, agent_id=agent.id, other_id=run_id)
        with_why = why_off(store, w.c, p.team_id) or "The AI model is off."
    x = crew.load(run_id)
    if not x.open:
        return
    go = crew.undo(x) if p.note == "back" and x.file else "work"
    if go == "work":
        go = crew.script(crew.load(run_id), with_why)
    if go == "confirm":
        crew.confirm(crew.load(run_id), direct=True)


def again(store, viewer: Viewer, run_id: str) -> None:
    """A person lets the agent try once more, after it asked."""
    r = db.crew_run.c
    with record.change(store, viewer.team_id, viewer) as w:
        row = access._first(w.c, select(db.crew_run).where(r.id == run_id, r.team_id == viewer.team_id), run_id)
        if row is None:
            raise access.missing()
        p = w.c.execute(select(db.ripple_part).where(db.ripple_part.c.id == row.part_id)).one()
        if viewer.person_id not in (p.only_for,) if p.only_for else viewer.person_id not in (p.person_id, w.team.owner_id):
            raise access.missing()
        if row.state != "person" or p.ended or p.confirmed_at:
            raise Refused(409, "closed", "This agent does not wait for you any more.")
        if why := why_off(store, w.c, viewer.team_id):
            raise Refused(409, "crew_off", why + " So the agent cannot try again now. You can go on without this part.")
        w.c.execute(update(db.crew_run).where(r.id == run_id).values(state="stopped", reason=""))
        w.event("crew_again", viewer.actor, p.only_for, agent_id=row.agent_id, other_id=run_id)


def listed(store, viewer: Viewer) -> dict:
    """The files of the crew and what its agents really did, for the page."""
    f, r, s, q = db.workfile.c, db.crew_run.c, db.crew_step.c, db.ripple_part.c
    with db.reading(store.engine) as c:
        names = dict(c.execute(select(db.agent.c.id, db.agent.c.name).where(db.agent.c.team_id == viewer.team_id)).all())
        files = c.execute(select(db.workfile).where(f.team_id == viewer.team_id).order_by(f.name)).all()
        runs = c.execute(select(db.crew_run, q.item_id, q.ripple_id, q.ended.label("part_ended"), q.confirmed_at).join(db.ripple_part, q.id == r.part_id)
                         .where(r.team_id == viewer.team_id, (q.only_for.is_(None)) | (q.only_for == viewer.person_id)).order_by(r.started_at.desc()).limit(30)).all()
        steps = {}
        for x in c.execute(select(db.crew_step).where(s.run_id.in_([x.id for x in runs])).order_by(s.n)):
            steps.setdefault(x.run_id, []).append({"id": x.id, "agent": names.get(x.agent_id), "agent_id": x.agent_id, "kind": x.kind, "why": x.why, "said": x.said, "ok": x.ok, "at": x.at})
        title = {x.id: x.name for x in files}
        why = why_off(store, c, viewer.team_id)
        return {"on": not why, "why_off": why, "model": helper.of(store).crew_model,
                "files": [{"id": x.id, "name": x.name, "about": x.about, "agent_id": x.agent_id, "agent": names.get(x.agent_id), "text": x.text} for x in files],
                "runs": [{"id": x.id, "part": x.part_id, "item": x.item_id, "ripple": x.ripple_id, "agent_id": x.agent_id, "agent": names.get(x.agent_id), "file": title.get(x.file_id), "state": x.state,
                          "by": x.by, "note": x.note, "reason": x.reason, "tries": x.tries, "calls": x.calls, "before": x.old if x.file_id else None, "after": (x.draft or x.old) if x.file_id else None,
                          "queued": x.state == "working" and x.id in store.crew.queued,
                          "waits": x.state == "person" and not x.part_ended and x.confirmed_at is None, "started_at": x.started_at, "ended_at": x.ended_at, "steps": steps.get(x.id, [])} for x in runs]}


def saved(c) -> set[str]:
    """The flows that must survive a restart."""
    return {"crew-" + x for x in c.scalars(select(db.crew_run.c.id).where(db.crew_run.c.state == "working"))}


def begin(store) -> None:
    store.crew = Crew(store)
