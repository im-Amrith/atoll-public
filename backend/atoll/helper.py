"""Who may use the hosted model, for what, and how much of it.

It is off until this server has a key, and then until the owner of a team turns it on for that team. A private card is
sent only if its owner allows that. Every call is paid for from a small daily and total budget, and each person has a
number of calls for a day. Without permission, budget or a good answer, the plain rules do the work alone.
"""

import logging
import os
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
from sqlalchemy import delete, func, insert, select, update

from . import access, clash, db, hosted
from .access import Refused, Viewer

log = logging.getLogger("uvicorn.error")
MODEL = "gemma-4-26b-a4b-it"  # chosen on practice data, see eval/hosted.py
CALLS = 60  # for each person and day
DAY, TOTAL = 1.0, 10.0  # dollars, for the whole server
DEMO_CALLS, DEMO_DAY = 20, 1.0  # calls for each demo copy, and dollars a day for all of them. Apart from the limits above
PATIENCE = 6.0
REST = 120.0  # seconds without it, after three failures in a row
AT_ONCE = 4
CREW_MODEL = "gemma-4-31b-it"  # writes whole files. The smaller one sometimes never ended a long answer, see docs/EVALUATION.md
CREW_CALLS = 30  # for the agents of one demo copy, apart from the visitor's own. Both come out of the same dollar a day
A_MINUTE = 20  # calls that the crew may bring the last minute to. The company allows 25, and the rest is for questions
BILLION = 1_000_000_000  # money is counted in billionths of a dollar, as whole numbers


def _number(name: str, usual: float) -> float:
    try:
        return max(0.0, float(os.environ.get(name, "") or usual))
    except ValueError:
        return 0.0  # a limit that cannot be read allows nothing


class Helper:
    def __init__(self, store, web: httpx.Client | None = None):
        named = {x.strip().lower() for x in os.environ.get("ATOLL_HOSTED_MODELS", "").split(",")}
        self.key = os.environ.get("ADAPTION_API_KEY", "").strip() if "adaption" in named else ""
        self.model = os.environ.get("ATOLL_ADAPTION_MODEL", "").strip() or MODEL
        self.calls, self.day, self.total = (_number("ATOLL_HELPER_CALLS", CALLS), _number("ATOLL_HELPER_DAY_DOLLARS", DAY),
                                            _number("ATOLL_HELPER_TOTAL_DOLLARS", TOTAL))
        self.demo_calls, self.demo_day = int(_number("ATOLL_DEMO_CALLS", DEMO_CALLS)), _number("ATOLL_DEMO_DAY_DOLLARS", DEMO_DAY)
        self.crew_model = os.environ.get("ATOLL_CREW_MODEL", "").strip() or CREW_MODEL
        self.crew_calls = int(_number("ATOLL_CREW_CALLS", CREW_CALLS))
        self.sent: deque[float] = deque(maxlen=200)  # when the last calls were made
        self.store, self.web, self.lock = store, web, threading.Lock()
        self.places, self.failures, self.resting = threading.BoundedSemaphore(AT_ONCE), 0, 0.0
        self.crew_places = threading.BoundedSemaphore(AT_ONCE)
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="helper")
        self.judging: set[str] = set()  # teams whose pairs are being looked at

    def turn(self) -> float:
        """Seconds until the crew may ask the model again. A place that is free is taken at once."""
        with self.lock:
            now = time.monotonic()
            last = [t for t in self.sent if t > now - 60]
            if len(last) < A_MINUTE:
                self.sent.append(now)
                return 0.0
            return last[-A_MINUTE] + 60 - now

    def _reserve(self, viewer: Viewer, limit: int) -> tuple[str, str] | None:
        """Sets the most that this call can cost aside, before it is made. None: a limit is reached.

        A demo copy has its own number of calls and all copies share their own money, so no visitor can use up what a real team has."""
        from .record import keyed
        day = datetime.fromtimestamp(self.store.clock() / 1000, UTC).strftime("%Y-%m-%d")
        mine, all_, whose, dollars, calls = keyed(self.store.secret, "helper", viewer.person_id, day)[:16], f"all {day}", "", self.day, self.calls
        with self.store.engine.connect() as c:
            team = c.execute(select(db.team.c.demo_until).where(db.team.c.id == viewer.team_id)).first()
        demo = team is not None and team.demo_until is not None
        if demo:
            crew = _in_crew(self.store, viewer)
            mine, all_, whose = _demo_row(self.store, viewer.team_id, crew), f"demo {day}", "demo"
            dollars, calls = self.demo_day, self.crew_calls if crew else self.demo_calls
        u, engine = db.helper_use.c, self.store.engine
        if engine.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as add
        else:
            from sqlalchemy.dialects.sqlite import insert as add
        try:
            with db.writing(engine) as c:
                # held until this is saved, so that a team cannot be deleted in between and leave a row
                if c.execute(select(db.team.c.id).where(db.team.c.id == viewer.team_id).with_for_update(read=True)).first() is None:
                    raise _Full
                for team_id, row_id in ((whose, all_), (viewer.team_id, mine)):
                    c.execute(add(db.helper_use).values(team_id=team_id, id=row_id, calls=0, cost=0).on_conflict_do_nothing())
                room = c.execute(update(db.helper_use).where(u.id == all_, u.cost + limit <= int(dollars * BILLION))
                                 .values(calls=u.calls + 1, cost=u.cost + limit)).rowcount
                used = c.scalar(select(func.sum(u.cost)).where(u.team_id == ""))
                place = c.execute(update(db.helper_use).where(u.id == mine, u.calls < int(calls))
                                  .values(calls=u.calls + 1, cost=u.cost + limit)).rowcount
                if not room or not place or not demo and int(used or 0) > int(self.total * BILLION):
                    raise _Full
        except _Full:
            return None
        return all_, mine

    def _settle(self, rows: tuple[str, str], too_much: int) -> None:
        with db.writing(self.store.engine) as c:
            for row_id in rows:  # in the same order as _reserve, or two calls at once wait for each other for ever
                c.execute(update(db.helper_use).where(db.helper_use.c.id == row_id).values(cost=db.helper_use.c.cost - too_much))

    def asker(self, viewer: Viewer, patience: float = PATIENCE, crew: bool = False):
        """What hosted.py calls to ask the model, for one person. Raises hosted.Failed when the rules must do it alone.
        crew: an agent of the demo. It has its own model, waits its turn before, and tries again itself."""
        model, places = self.crew_model if crew else self.model, self.crew_places if crew else self.places

        def ask(rules: str, words: str, shape: dict, tokens: int) -> dict:
            if self.resting > time.monotonic():
                raise hosted.Failed("resting")
            if not places.acquire(blocking=False):
                raise hosted.Failed("busy")
            try:
                limit = int(hosted.most(model, rules + words, tokens) * BILLION) + 1
                rows = self._reserve(viewer, limit)
                if rows is None:
                    raise hosted.Failed("a limit is reached")
                with self.lock:
                    self.web = self.web or httpx.Client()
                    if not crew:
                        self.sent.append(time.monotonic())
                cost, why = limit / BILLION, "stopped"  # if anything goes wrong here, it counts as if it was paid in full
                try:
                    found, cost = hosted.call(self.web, self.key, model, rules, words, shape, tokens, patience)
                    self.failures = 0
                    return found
                except hosted.Failed as error:
                    cost, why = error.cost, str(error)
                    if error.wait:  # nothing is wrong. The company allows only so many calls a minute
                        self.resting = time.monotonic() + error.wait
                        raise
                    self.failures += not crew
                    if self.failures >= 3:
                        self.failures, self.resting = 0, time.monotonic() + REST
                        log.warning("The hosted model failed three times (%s) and is left alone for 2 minutes.", why)
                    raise
                finally:
                    self._settle(rows, limit - round(cost * BILLION))
            finally:
                places.release()
        return ask

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
        if self.web:
            self.web.close()


class _Full(Exception):
    """A limit is reached. Leaving the change this way takes back what it wrote."""


def of(store) -> Helper:
    if getattr(store, "helper", None) is None:
        store.helper = Helper(store)
    return store.helper


def is_demo(c, team_id: str) -> bool:
    return c.scalar(select(db.team.c.demo_until).where(db.team.c.id == team_id)) is not None


def _in_crew(store, viewer: Viewer) -> bool:
    from . import crew
    if not viewer.agent_id:
        return False
    with store.engine.connect() as c:
        return crew.ours(store, c.execute(select(db.agent).where(db.agent.c.id == viewer.agent_id)).first())


def _demo_row(store, team_id: str, crew: bool = False) -> str:
    from .record import keyed
    return keyed(store.secret, "helper crew" if crew else "helper demo", team_id)[:16]


def demo_left(store, c, team_id: str, crew: bool = False) -> tuple[int, float]:
    """The calls that this copy has left, and the dollars that all copies have left today."""
    u, day = db.helper_use.c, datetime.fromtimestamp(store.clock() / 1000, UTC).strftime("%Y-%m-%d")
    used = dict(c.execute(select(u.id, u.calls).where(u.id == _demo_row(store, team_id, crew))).all())
    spent = c.scalar(select(u.cost).where(u.id == f"demo {day}")) or 0
    # a call sets the most it can cost aside first, so the last cent cannot be used
    return max(0, (of(store).crew_calls if crew else of(store).demo_calls) - next(iter(used.values()), 0)), of(store).demo_day - spent / BILLION - 0.01


def on(store, c, viewer: Viewer) -> bool:
    """This server has the model, and the team's owner allows it."""
    return bool(of(store).key) and bool(c.scalar(select(db.team.c.helper_on).where(db.team.c.id == viewer.team_id)))


def may_send(c, viewer: Viewer, rows) -> list:
    """Shared cards, and private ones only of people who allow it. A viewer's rows hold no private cards of others."""
    p = db.person.c
    allowed = set(c.scalars(select(p.id).where(p.team_id == viewer.team_id, p.helper_private.is_(True))))
    return [r for r in rows if r.shared_at is not None or r.owner_id in allowed]


def allow(store, viewer: Viewer, on_: bool) -> None:
    """The team's owner lets text go to the hosted model, or stops it."""
    from .record import change
    with change(store, viewer.team_id, viewer) as w:
        if w.team.owner_id != viewer.person_id:
            raise Refused(403, "not_owner", "Only the team owner can do this.")
        if on_ and not of(store).key:
            raise Refused(409, "no_helper", "This server has no hosted model. Nothing was changed.")
        if w.team.helper_on != on_:
            w.c.execute(update(db.team).where(db.team.c.id == w.team.id).values(helper_on=on_))
            w.event("helper_on" if on_ else "helper_off", viewer.actor)


def allow_private(store, viewer: Viewer, on_: bool) -> None:
    """A person lets their own private cards and imports go there too. Nobody else is told."""
    from .record import change
    with change(store, viewer.team_id, viewer) as w:
        p = db.person.c
        if w.c.scalar(select(p.helper_private).where(p.id == viewer.person_id)) != on_:
            w.c.execute(update(db.person).where(p.id == viewer.person_id).values(helper_private=on_))
            w.event("helper_private_on" if on_ else "helper_private_off", viewer.actor, viewer.person_id)


def own_text(store, viewer: Viewer) -> bool:
    """May the text that this person imports go there? It is private, so both the team's owner and the person must allow it."""
    with store.engine.connect() as c:
        return on(store, c, viewer) and bool(c.scalar(select(db.person.c.helper_private).where(db.person.c.id == viewer.person_id)))


def judge_later(store, viewer: Viewer, most: int = 8) -> None:
    """Asks about pairs that the rules are unsure about, without making anybody wait. A person still decides."""
    with db.reading(store.engine) as c:
        if not on(store, c, viewer):
            return
        known, most = clash.guesses(c, viewer.team_id), _few(c, viewer, most)
        if is_demo(c, viewer.team_id):
            most = max(0, most - len(known))  # once for a copy, however often somebody looks
        pairs = [(a, b) for a, b in clash.unsure(c, viewer) if clash.pair_id(a, b) not in known and len(may_send(c, viewer, [a, b])) == 2][:most]
    helper = of(store)
    with helper.lock:
        if not pairs or viewer.team_id in helper.judging:
            return
        helper.judging.add(viewer.team_id)

    def work() -> None:
        try:
            if _judge(store, viewer, pairs):
                store.live.tell(viewer.team_id, [viewer.person_id])
        except Exception as error:  # never more than a missing guess
            log.warning("Pairs could not be judged: %s", type(error).__name__)
        finally:
            with helper.lock:
                helper.judging.discard(viewer.team_id)
    helper.pool.submit(work)


def _few(c, viewer: Viewer, most: int) -> int:
    """A demo copy has few calls. Most of them are for what the visitor does."""
    from .demo import JUDGED
    return min(most, JUDGED) if is_demo(c, viewer.team_id) else most


def _judge(store, viewer: Viewer, pairs: list[tuple]) -> set[str | None]:
    """Asks about each pair and keeps the answer. Gives back who should hear of it: None is the whole team."""
    ask, hear, g = of(store).asker(viewer, 20), set(), db.clash_guess.c
    for a, b in pairs:
        try:
            said = hosted.judge(ask, *({k: getattr(x, k) for k in ("type", "subject", "value", "text")} for x in (a, b)))
        except hosted.Failed:
            break
        row_id, versions = clash.pair_id(a, b)
        with db.writing(store.engine) as c:
            if c.scalar(select(func.count()).select_from(db.card).where(access.visible_cards(viewer), db.card.c.id.in_((a.id, b.id)))) == 2:
                c.execute(delete(db.clash_guess).where(g.id == row_id))
                c.execute(insert(db.clash_guess).values(team_id=viewer.team_id, id=row_id, versions=versions, said=said, at=store.clock(),
                                                        card_a=a.id, card_b=b.id))
                hear.add(None if a.shared_at is not None and b.shared_at is not None else viewer.person_id)
    return hear


def check_related(store, viewer: Viewer, card_ids: list[str]) -> None:
    """A card was shared or changed. Asks about the 8 nearest cards of which the rules say nothing, so that a person can be asked."""
    if not of(store).key:
        return

    def work() -> None:
        try:
            for card_id in card_ids:
                with db.reading(store.engine) as c:
                    if not on(store, c, viewer):
                        return
                    known = clash.guesses(c, viewer.team_id)
                    pairs = [x for x in clash.related(c, viewer, card_id) if clash.pair_id(*x) not in known and len(may_send(c, viewer, x)) == 2][:_few(c, viewer, 8)]
                hear = _judge(store, viewer, pairs)
                if hear:
                    store.live.tell(viewer.team_id, hear)
        except Exception as error:  # never more than a missing question
            log.warning("Related cards could not be checked: %s", type(error).__name__)
    of(store).pool.submit(work)
