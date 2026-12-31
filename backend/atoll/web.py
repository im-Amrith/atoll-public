"""The browser's API. Every address here needs a signed-in person. An AI's key never works."""

import asyncio
import hmac
import ipaddress
import os
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from . import access, ask, clash, crew, critic, db, demo, guard, handoff, harbour, helper, imports, joins, keys, record, replay, ripple, talk, views
from .access import Refused, Viewer
from .record import Store

COOKIE = "atoll_session"
HEARTBEAT = 15
router = APIRouter(prefix="/api")


def _store(request: Request) -> Store:
    return request.app.state.store


StoreIn = Annotated[Store, Depends(_store)]


class Person:
    """The signed-in person behind this request."""

    def __init__(self, request: Request, store: StoreIn):
        self.token = request.cookies.get(COOKIE, "")
        with store.engine.connect() as c:
            session = access.session(c, self.token, store.clock())
        if session is None:
            raise Refused(401, "signed_out", "You are signed out. Sign in with your personal key.")
        self.viewer = Viewer(session.team_id, session.person_id, session=session.token_hash)
        self.demo = session.demo_until is not None  # a visitor in their own copy of the made-up team
        if self.demo:
            demo.remember(store, session.team_id, session.demo_until)
        # leaving and switching the model off always work
        if self.demo and request.method not in ("GET", "HEAD") and not request.url.path.startswith(("/api/signout", "/api/helper")):
            demo.may_change(store, session.team_id, session.events)
        self.until = session.expires_at
        self.events = session.events
        self.has_pin = session.pin_hash is not None
        self.pin_fresh = keys.pin_is_fresh(session, store.clock())


PersonIn = Annotated[Person, Depends(Person)]


def _with_pin(person: PersonIn) -> Person:
    """The person entered their PIN here in the last 30 minutes. A demo visitor has none: the one exception."""
    if person.demo:
        return person
    if not person.has_pin:
        raise Refused(403, "no_pin", "Choose a PIN first.")
    if not person.pin_fresh:
        raise Refused(403, "pin_needed", "Enter your PIN to show that it is you.")
    return person


PinnedIn = Annotated[Person, Depends(_with_pin)]


def _real(person: PersonIn) -> None:
    """Not from a demo copy: this reaches real people, tools or accounts."""
    if person.demo:
        raise demo.shut()


Real = [Depends(_real)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=80)]
Text = Annotated[str, Field(max_length=record.RAW_LIMIT)]
Id = Annotated[str, Field(max_length=32)]


class NewTeam(BaseModel):
    team: Text
    name: Text
    code: Text = ""


class Invite(BaseModel):
    invite: Text


class SignIn(BaseModel):
    key: Text


class Pin(BaseModel):
    pin: Annotated[str, Field(max_length=200)]


class Name(BaseModel):
    name: Text


class NewAgent(BaseModel):
    name: Text
    tool: Annotated[str, Field(max_length=20)]
    again: Id | None = None


class Allowed(BaseModel):
    allowed: bool


class NewCard(BaseModel):
    type: Literal["decision", "fact", "task", "question", "limit"]
    subject: Text
    text: Text
    value: Text = ""
    reason: Text = ""
    proof: Text = ""
    source: Text = ""
    shared: bool = False
    relies_on: Annotated[list[Id], Field(max_length=50)] = []
    replaces: Id | None = None


class Seen(BaseModel):
    """Which version of the card the person was looking at."""
    version: Id


class Replaced(BaseModel):
    id: Id
    version: Id


class Agree(Seen):
    replacing: Annotated[list[Replaced], Field(max_length=100)]


class Objection(Seen):
    reason: Text


class Settle(Seen):
    keep: bool


class Edit(Seen):
    subject: Text | None = None
    value: Text | None = None
    text: Text | None = None
    reason: Text | None = None
    proof: Text | None = None
    source: Text | None = None


def _set_cookie(request: Request, response: Response, token: str, life: int = keys.SESSION_LIFE) -> None:
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto", ""))
    response.set_cookie(COOKIE, token, max_age=life // 1000, httponly=True, samesite="strict",
                        secure=https, path="/")


# Signing in

def _on_this_computer(request: Request) -> bool:
    """Both ends are this computer, and no proxy or tunnel passed the request on."""
    here = ("127.0.0.1", "::1", "localhost")
    passed_on = any(name.startswith(("x-forwarded", "x-real", "x-client", "x-original", "forwarded", "via", "cf-"))
                    for name in request.headers)
    return bool(request.client) and request.client.host in here and request.url.hostname in here and not passed_on


def _may_start_team(request: Request, store: Store, code: str) -> None:
    app = request.app.state
    if not app.hosted and _on_this_computer(request):
        return
    if not app.setup_code:
        raise Refused(403, "code_needed", "New teams are turned off here. Whoever runs this server can turn them on by "
                                          "setting ATOLL_SETUP_CODE.")
    if len(app.setup_code) < 20:  # a long random code cannot be guessed, and a stranger must not block it
        store.code_tries.use("everyone")
    if not hmac.compare_digest(code.strip().encode(), app.setup_code.encode()):
        raise Refused(403, "code_needed", "That setup code is not right. Whoever runs this server has it." if code.strip()
                      else "Starting a team here needs the setup code. Whoever runs this server has it.")


@router.post("/teams")
def new_team(body: NewTeam, request: Request, response: Response, store: StoreIn, key: Key) -> dict:
    _may_start_team(request, store, body.code)
    personal, token = keys.new_team(store, body.team, body.name, key)
    _set_cookie(request, response, token)
    return {"key": personal}


@router.post("/join")
def join(body: Invite, request: Request, response: Response, store: StoreIn,
         key: Annotated[str, Header(alias="Idempotency-Key", max_length=80)] = "") -> dict:
    personal, token = keys.join(store, body.invite.strip(), key)
    _set_cookie(request, response, token)
    return {"key": personal}


@router.post("/signin")
def sign_in(body: SignIn, request: Request, response: Response, store: StoreIn) -> dict:
    _set_cookie(request, response, keys.sign_in(store, body.key.strip()))
    return {}


def _address(request: Request) -> str:
    """Whose computer it is, for the limit on new demo copies. Behind Render every request comes from its proxy. Cloudflare,
    which stands before that, writes the visitor's address into CF-Connecting-IP itself, whatever the visitor sent."""
    said = request.headers.get("cf-connecting-ip", "") if request.app.state.hosted else ""
    try:
        address = ipaddress.ip_address(said.strip() or (request.client.host if request.client else ""))
    except ValueError:
        return "unknown"
    # one home or office has a whole block of the long addresses
    return str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else str(address)


class Demo(BaseModel):
    fresh: bool = False


@router.post("/demo")
def start_demo(body: Demo, request: Request, response: Response, store: StoreIn, key: Annotated[str, Header(alias="Idempotency-Key", min_length=20, max_length=80)]) -> dict:
    """A visitor's own copy of a made-up team. No key, no PIN, no sign-up."""
    _set_cookie(request, response, demo.start(store, _address(request), key, request.cookies.get(COOKIE, ""), body.fresh), demo.LIFE)
    return {}


class OwnAi(BaseModel):
    tool: Literal["claude-code", "other"] = "claude-code"
    share: bool = False


@router.post("/demo/agent")
def demo_agent(person: PersonIn, body: OwnAi, store: StoreIn, key: Key) -> dict:
    """The visitor connects their own AI to their own copy."""
    if not person.demo:
        raise access.missing()
    agent_id, secret = demo.own_ai(store, person.viewer, body.tool, key)
    if body.share:
        keys.allow_sharing(store, person.viewer, agent_id, True)
    return {"agent": {"id": agent_id}, "key": secret}


@router.get("/crew")
def crew_list(person: PersonIn, store: StoreIn) -> dict:
    """The agents of the demo, their files and every step they took. A real team has no crew."""
    return crew.listed(store, person.viewer) if person.demo else {"on": False, "why_off": "", "model": "", "files": [], "runs": []}


@router.post("/crew/{run_id}/again")
def crew_again(run_id: str, person: PersonIn, store: StoreIn) -> dict:
    if not person.demo:
        raise access.missing()
    crew.again(store, person.viewer, run_id)
    return {}


@router.post("/demo/take/{handoff_id}")
def demo_take(handoff_id: str, person: PersonIn, store: StoreIn) -> dict:
    """A simulated AI goes on with a moved chat."""
    if not person.demo:
        raise access.missing()
    demo.take(store, person.viewer, handoff_id)
    return {}


@router.post("/signout")
def sign_out(person: PersonIn, response: Response, store: StoreIn) -> dict:
    if person.demo:
        keys.wipe(store, person.viewer.team_id)  # nobody can come back to it, and somebody else may need the place
    else:
        keys.sign_out(store, person.token)
    response.delete_cookie(COOKIE, path="/")
    return {}


@router.post("/pin", dependencies=Real)
def set_pin(person: PersonIn, body: Pin, store: StoreIn) -> dict:
    keys.set_pin(store, person.viewer, person.token, body.pin)
    return {}


@router.post("/pin/check", dependencies=Real)
def check_pin(person: PersonIn, body: Pin, store: StoreIn) -> dict:
    keys.check_pin(store, person.viewer, person.token, body.pin)
    return {}


# Reading

@router.get("/state")
def state(person: PersonIn, store: StoreIn) -> dict:
    return views.page(store, person.viewer, person.pin_fresh)


@router.get("/cards/{card_id}")
def card(card_id: str, person: PersonIn, store: StoreIn) -> dict:
    with db.reading(store.engine) as c:
        return {"card": record.show_one(c, person.viewer, card_id)}


@router.get("/history/{kind}/{item_id}")
def history(kind: Literal["card", "agent", "person"], item_id: str, person: PersonIn, store: StoreIn, until: Annotated[int | None, Query(ge=0, le=2**53)] = None) -> dict:
    return {"events": views.history(store, person.viewer, kind, item_id, until)}


@router.get("/log/check")
def check_log(person: PersonIn, store: StoreIn) -> dict:
    return {"intact": record.intact(store, person.viewer.team_id)}


@router.get("/live")
async def live(person: PersonIn, store: StoreIn) -> StreamingResponse:
    """Says "changed" when something this person can see has changed. Nothing else.

    An idle page never touches the database, so a hosted database can rest.
    """
    def still_signed_in() -> bool:
        with store.engine.connect() as c:
            return access.session(c, person.token, store.clock()) is not None

    async def stream():
        loop, changed = asyncio.get_running_loop(), asyncio.Event()

        def wake(_message: str) -> None:
            try:
                loop.call_soon_threadsafe(changed.set)
            except RuntimeError:
                pass  # the server is closing

        stop = store.live.listen(person.viewer.team_id, person.viewer.person_id, wake)
        try:
            yield ": open\n\n"
            while True:
                try:
                    await asyncio.wait_for(changed.wait(), HEARTBEAT)
                except TimeoutError:
                    if store.clock() >= person.until:
                        return
                    yield ": still here\n\n"
                    continue
                changed.clear()
                try:
                    if not await run_in_threadpool(still_signed_in):
                        return
                except SQLAlchemyError:
                    return  # the page connects again by itself
                yield "data: changed\n\n"
        finally:
            stop()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# Cards

@router.post("/cards")
def new_card(person: PersonIn, body: NewCard, store: StoreIn, key: Key) -> dict:
    return {"card": record.add_card(store, person.viewer, body.model_dump(exclude={"shared"}), body.shared, key)[0]}


@router.post("/cards/{card_id}/share")
def share(card_id: str, person: PersonIn, body: Seen, store: StoreIn, key: Key) -> dict:
    return {"card": record.share(store, person.viewer, card_id, body.version, key)}


@router.post("/cards/{card_id}/edit")
def edit(card_id: str, person: PersonIn, body: Edit, store: StoreIn, key: Key) -> dict:
    given = {k: v for k, v in body.model_dump(exclude={"version"}).items() if v is not None}
    return {"card": record.edit(store, person.viewer, card_id, body.version, key, given)}


@router.post("/cards/{card_id}/object")
def object_to(card_id: str, person: PersonIn, body: Objection, store: StoreIn, key: Key) -> dict:
    return {"card": record.object_to(store, person.viewer, card_id, body.version, key, body.reason)}


@router.post("/cards/{card_id}/delete")
def delete(card_id: str, person: PersonIn, body: Seen, store: StoreIn, key: Key) -> dict:
    return {"card": record.delete(store, person.viewer, card_id, body.version, key)}


@router.post("/cards/{card_id}/agree")
def agree(card_id: str, person: PinnedIn, body: Agree, store: StoreIn, key: Key) -> dict:
    replacing = [r.model_dump() for r in body.replacing]
    return {"card": record.agree(store, person.viewer, card_id, body.version, key, replacing)}


@router.get("/cards/{card_id}/touches")
def touches(card_id: str, person: PersonIn, store: StoreIn) -> dict:
    """What agreeing this proposal, or dropping this decision, would affect."""
    with db.reading(store.engine) as c:
        return ripple.preview(c, person.viewer, card_id)


class Tell(BaseModel):
    seen: Id
    include: Annotated[list[Id], Field(max_length=500)] = []


class Caught(BaseModel):
    result: Literal["changed", "unchanged"] = "changed"


@router.get("/ripples")
def ripples(person: PersonIn, store: StoreIn) -> dict:
    with db.reading(store.engine) as c:
        return {"ripples": ripple.listed(c, person.viewer)}


@router.post("/ripples/{ripple_id}/tell")
def tell(ripple_id: str, person: PinnedIn, body: Tell, store: StoreIn, key: Key) -> dict:
    ripple.tell(store, person.viewer, ripple_id, body.seen, body.include, key)
    return {}


@router.post("/ripples/seen")
def ripples_seen(person: PersonIn, store: StoreIn) -> dict:
    """The person opened the page that shows their own parts."""
    ripple.notes_for(store, person.viewer)
    return {}


@router.post("/changes/{part_id}/confirm")
def confirm_part(part_id: str, person: PersonIn, body: Caught, store: StoreIn) -> dict:
    return ripple.confirm(store, person.viewer, part_id, body.result)


@router.post("/changes/{part_id}/skip")
def skip_part(part_id: str, person: PersonIn, store: StoreIn) -> dict:
    ripple.go_on_without(store, person.viewer, part_id)
    return {}


@router.post("/cards/{card_id}/settle")
def settle(card_id: str, person: PinnedIn, body: Settle, store: StoreIn, key: Key) -> dict:
    return {"card": record.settle(store, person.viewer, card_id, body.version, key, body.keep)}


@router.post("/cards/{card_id}/drop")
def drop(card_id: str, person: PinnedIn, body: Seen, store: StoreIn, key: Key) -> dict:
    return {"card": record.drop(store, person.viewer, card_id, body.version, key)}


# Asking, and lists

class Question(BaseModel):
    question: Annotated[str, Field(min_length=1, max_length=500)]
    zone: Annotated[str, Field(max_length=64)] = ""


class Pair(BaseModel):
    a: Id
    b: Id
    same: bool


Zone = Annotated[str, Field(max_length=64)]


@router.post("/ask")
def ask_question(person: PersonIn, body: Question, store: StoreIn) -> dict:
    """A POST, because a question can be private and addresses end up in logs. Nothing is saved but the time zone."""
    keys.remember_zone(store, person.viewer, body.zone)
    return ask.find(store, person.viewer, body.question, body.zone)


@router.get("/week")
def week(person: PersonIn, store: StoreIn, zone: Zone = "", back: Annotated[int, Field(ge=0, le=520)] = 1) -> dict:
    return ask.week(store, person.viewer, zone, back)


@router.get("/people/{person_id}/leaving")
def leaving(person_id: str, person: PersonIn, store: StoreIn) -> dict:
    return ask.leaving(store, person.viewer, person_id)


@router.get("/subjects")
def subjects(person: PersonIn, store: StoreIn) -> dict:
    """Pairs that look like the same subject, and what people joined or kept apart."""
    with db.reading(store.engine) as c:
        return {"suggested": joins.suggested(c, person.viewer), "made": joins.made(c, person.viewer)}


@router.post("/subjects")
def join_subjects(person: PersonIn, body: Pair, store: StoreIn, key: Key) -> dict:
    record.join(store, person.viewer, body.a, body.b, body.same, key)
    return {}


@router.post("/subjects/{match_id}/undo")
def undo_join(match_id: str, person: PersonIn, store: StoreIn) -> dict:
    record.undo_join(store, person.viewer, match_id)
    return {}


@router.get("/doubts")
def doubts(person: PersonIn, store: StoreIn) -> dict:
    """What only a person can say: do these two disagree, and does this rely on that?"""
    helper.judge_later(store, person.viewer)
    with db.reading(store.engine) as c:
        return {"disagree": clash.asked(c, person.viewer), "links": record.suggested_links(c, person.viewer)}


class Disagree(BaseModel):
    a: Id
    b: Id
    disagree: bool


@router.post("/disagree")
def say_disagree(person: PersonIn, body: Disagree, store: StoreIn, key: Key) -> dict:
    record.say_disagree(store, person.viewer, body.a, body.b, body.disagree, key)
    return {}


class Right(BaseModel):
    right: bool


@router.post("/links/{link_id}")
def answer_link(link_id: str, person: PersonIn, body: Right, store: StoreIn) -> dict:
    record.answer_link(store, person.viewer, link_id, body.right)
    return {}


# Imports. Only the person who started one can see it

class Pasted(BaseModel):
    text: Annotated[str, Field(min_length=1, max_length=imports.MOST_BYTES)]
    name: Annotated[str, Field(max_length=200)] = "Pasted text"
    again: bool = False


class Repository(BaseModel):
    repository: Annotated[str, Field(min_length=3, max_length=150)]
    again: bool = False


class Kept(BaseModel):
    type: Literal["decision", "fact", "task", "question", "limit"] = "decision"
    subject: Text
    value: Text = ""
    text: Text
    reason: Text = ""
    proof: Text = ""
    shared: bool = False


class Finished(BaseModel):
    keep_text: bool = False


@router.get("/imports")
def import_list(person: PersonIn, store: StoreIn) -> dict:
    return {"imports": imports.listed(store, person.viewer), "github_token": _github_token(person.viewer) is not None}


@router.post("/imports/text")
def import_text(person: PersonIn, body: Pasted, store: StoreIn) -> dict:
    data = body.text.encode("utf-8", "replace")
    if person.demo:
        demo.may_import(store, person.viewer, len(data))
    return imports.start(store, person.viewer, body.name, data, again=body.again)


@router.post("/imports/file")
async def import_file(person: PersonIn, request: Request, store: StoreIn, again: bool = False,
                      name: Annotated[str, Header(alias="X-File-Name", max_length=1000)] = "File") -> dict:
    """The file itself is the body. Its name is in a header, because addresses end up in logs."""
    data = await request.body()
    if person.demo:
        await run_in_threadpool(demo.may_import, store, person.viewer, len(data))
    return await run_in_threadpool(imports.start, store, person.viewer, unquote(name), data, "", again)


def _github_token(viewer: Viewer) -> str | None:
    """The server's own token. It belongs to one team, so no other team can read private code with it."""
    return os.environ.get("ATOLL_GITHUB_TOKEN") or None if os.environ.get("ATOLL_GITHUB_TEAM") == viewer.team_id else None


@router.post("/imports/github", dependencies=Real)
def import_github(person: PersonIn, body: Repository, store: StoreIn) -> dict:
    return imports.start(store, person.viewer, "", None, body.repository, body.again, _github_token(person.viewer))


@router.get("/imports/{job_id}")
def import_shown(job_id: str, person: PersonIn, store: StoreIn) -> dict:
    return imports.shown(store, person.viewer, job_id)


@router.get("/imports/{job_id}/text/{number}")
def import_words(job_id: str, number: Annotated[int, Path(ge=0, le=100_000)], person: PersonIn, store: StoreIn) -> dict:
    return imports.text_of(store, person.viewer, job_id, number)


@router.post("/imports/{job_id}/finds/{find_id}/keep")
def import_keep(job_id: str, find_id: str, person: PersonIn, body: Kept, store: StoreIn) -> dict:
    return {"card": imports.keep(store, person.viewer, job_id, find_id, body.model_dump(exclude={"shared"}), body.shared)}


@router.post("/imports/{job_id}/finds/{find_id}/skip")
def import_skip(job_id: str, find_id: str, person: PersonIn, store: StoreIn, back: bool = False) -> dict:
    imports.skip(store, person.viewer, job_id, find_id, back)
    return {}


@router.post("/imports/{job_id}/finish")
def import_finish(job_id: str, person: PersonIn, body: Finished, store: StoreIn) -> dict:
    return {"move": imports.finish(store, person.viewer, job_id, body.keep_text)}


# AIs

@router.post("/agents", dependencies=Real)
def new_agent(person: PersonIn, body: NewAgent, store: StoreIn, key: Key) -> dict:
    agent_id, secret = keys.new_agent(store, person.viewer, body.name, body.tool, key, body.again)
    return {"agent": {"id": agent_id}, "key": secret}


@router.post("/agents/{agent_id}/stop")
def stop_agent(agent_id: str, person: PersonIn, store: StoreIn) -> dict:
    keys.stop_agent(store, person.viewer, agent_id)
    return {}


@router.post("/agents/{agent_id}/leave")
def leave_disconnected(agent_id: str, person: PersonIn, store: StoreIn) -> dict:
    keys.leave_disconnected(store, person.viewer, agent_id)
    return {}


class Limits(BaseModel):
    goal: Annotated[str, Field(max_length=200)] = ""
    budget: Annotated[int | None, Field(ge=1, le=guard.MOST_CALLS)] = None
    zone: Annotated[str, Field(max_length=64)] = ""  # so that its day ends at this person's midnight


@router.post("/agents/{agent_id}/limits")
def agent_limits(agent_id: str, person: PersonIn, body: Limits, store: StoreIn) -> dict:
    guard.set_limits(store, person.viewer, agent_id, body.goal, body.budget)
    keys.remember_zone(store, person.viewer, body.zone)
    return {}


@router.post("/agents/{agent_id}/go-on")
def agent_go_on(agent_id: str, person: PersonIn, store: StoreIn) -> dict:
    guard.go_on(store, person.viewer, agent_id)
    return {}


class Fact(BaseModel):
    fact: Annotated[str, Field(max_length=16)]


@router.post("/cards/{card_id}/still-holds")
def still_holds(card_id: str, person: PinnedIn, body: Fact, store: StoreIn) -> dict:
    guard.keep(store, person.viewer, card_id, body.fact)
    return {}


@router.post("/agents/{agent_id}/sharing")
def allow_sharing(agent_id: str, person: PersonIn, body: Allowed, store: StoreIn) -> dict:
    keys.allow_sharing(store, person.viewer, agent_id, body.allowed)
    return {}


Pet = Literal["fox", "cat", "panda", "penguin", "bunny", "koala", "beaver", "parrot", "tiger", "deer", "pig", "lion", "monkey", "polar", "raccoon", "mouse"]
Face = Literal["female-a", "female-b", "female-c", "female-d", "female-e", "female-f", "male-a", "male-b", "male-c", "male-d", "male-e", "male-f"]


class PetLook(BaseModel):
    look: Pet | None


class OwnLook(BaseModel):
    look: Face | None


@router.post("/agents/{agent_id}/look")
def choose_pet(agent_id: str, person: PersonIn, body: PetLook, store: StoreIn) -> dict:
    keys.choose_look(store, person.viewer, body.look, agent_id)
    return {}


@router.post("/me/look")
def choose_own(person: PersonIn, body: OwnLook, store: StoreIn) -> dict:
    keys.choose_look(store, person.viewer, body.look)
    return {}


# People and the team

@router.post("/invites", dependencies=Real)
def invite(person: PersonIn, body: Name, store: StoreIn, key: Key) -> dict:
    return {"invite": keys.invite(store, person.viewer, body.name, key)}


@router.post("/people/{person_id}/invite", dependencies=Real)
def invite_again(person_id: str, person: PinnedIn, store: StoreIn, key: Key) -> dict:
    return {"invite": keys.invite_again(store, person.viewer, person_id, key)}


@router.post("/people/{person_id}/remove")
def remove_person(person_id: str, person: PinnedIn, store: StoreIn) -> dict:
    keys.remove_person(store, person.viewer, person_id)
    return {}


# Moving a chat

class Move(BaseModel):
    goal: Text
    next_step: Text
    cards: Annotated[list[Id], Field(max_length=200)]
    open: Annotated[list[tuple[Id, Id]], Field(max_length=50)] = []
    summary: Text = ""
    merged: bool = False
    chats: Annotated[list[Id], Field(max_length=10)] = []


class Sides(BaseModel):
    first: Annotated[list[Id], Field(min_length=1, max_length=100)]
    second: Annotated[list[Id], Field(min_length=1, max_length=100)]


class Answers(BaseModel):
    round: Annotated[int, Field(ge=1, le=100)]
    answers: Annotated[dict[Id, Annotated[str, Field(max_length=2000)]], Field(max_length=20)]


@router.get("/replay")
def replay_of(person: PersonIn, store: StoreIn, hours: Literal["24", "168"] = "24") -> dict:
    """The last day or week, as this person was allowed to see it at each moment."""
    return replay.past(store, person.viewer, int(hours))


@router.get("/messages")
def messages(person: PersonIn, store: StoreIn) -> dict:
    """What this person's own AIs wrote and got, their drafts, and reminders for this person."""
    return talk.page(store, person.viewer)


@router.post("/messages/{message_id}/send")
def send_draft(message_id: str, person: PersonIn, store: StoreIn) -> dict:
    talk.send_draft(store, person.viewer, message_id)
    return {}


@router.post("/messages/{message_id}/delete")
def throw_away(message_id: str, person: PersonIn, store: StoreIn) -> dict:
    talk.throw_away(store, person.viewer, message_id)
    return {}


@router.post("/agents/{agent_id}/remind")
def remind(agent_id: str, person: PersonIn, store: StoreIn) -> dict:
    talk.remind(store, person.viewer, agent_id)
    return {}


@router.post("/reminders/{reminder_id}/seen")
def reminder_seen(reminder_id: str, person: PersonIn, store: StoreIn) -> dict:
    talk.reminder_seen(store, person.viewer, reminder_id)
    return {}


class Pull(BaseModel):
    address: Annotated[str, Field(max_length=400)]


@router.get("/reviews")
def reviews(person: PersonIn, store: StoreIn) -> dict:
    return {"reviews": critic.listed(store, person.viewer)}


@router.post("/reviews", dependencies=Real)
def review(person: PersonIn, body: Pull, store: StoreIn) -> dict:
    """Reads one pull request. It writes nothing to GitHub."""
    return {"review": critic.check(store, person.viewer, body.address, _github_token(person.viewer))}


@router.post("/reviews/{review_id}/share")
def review_share(review_id: str, person: PersonIn, store: StoreIn) -> dict:
    critic.share(store, person.viewer, review_id)
    return {}


@router.post("/reviews/{review_id}/delete")
def review_delete(review_id: str, person: PersonIn, store: StoreIn) -> dict:
    critic.forget(store, person.viewer, review_id)
    return {}


@router.post("/same-work/{overlap_id}/close")
def not_the_same_work(overlap_id: str, person: PersonIn, store: StoreIn) -> dict:
    guard.not_same(store, person.viewer, overlap_id)
    return {}


@router.get("/harbour")
def harbour_list(person: PersonIn, store: StoreIn) -> dict:
    """For the ships on the island. Only the person's own imports and moves."""
    return harbour.listed(store, person.viewer)


@router.get("/handoffs")
def handoffs(person: PersonIn, store: StoreIn) -> dict:
    return {"handoffs": handoff.listed(store, person.viewer)}


@router.post("/handoffs")
def make_handoff(person: PersonIn, body: Move, store: StoreIn, key: Key) -> dict:
    return handoff.make(store, person.viewer, body.goal, body.next_step, body.cards, key, body.open, body.summary, body.merged, body.chats)


@router.post("/handoffs/compare")
def compare_chats(person: PersonIn, body: Sides, store: StoreIn) -> dict:
    """A POST only because the list can be long. It changes nothing."""
    return {"pairs": handoff.side_by_side(store, person.viewer, body.first, body.second)}


@router.post("/handoffs/{handoff_id}/answer")
def answer_handoff(handoff_id: str, person: PersonIn, body: Answers, store: StoreIn) -> dict:
    """The person pasted what the new chat answered."""
    return handoff.answer(store, person.viewer, handoff_id, body.round, body.answers)


@router.post("/handoffs/{handoff_id}/end")
def end_handoff(handoff_id: str, person: PersonIn, store: StoreIn) -> dict:
    handoff.end(store, person.viewer, handoff_id)
    return {}


class Allow(BaseModel):
    allowed: bool


@router.post("/helper")
def allow_helper(person: PinnedIn, body: Allow, store: StoreIn) -> dict:
    if person.demo and body.allowed:  # only switching off works in a full copy
        demo.may_change(store, person.viewer.team_id, person.events)
    helper.allow(store, person.viewer, body.allowed)
    return {}


@router.post("/helper/private")
def allow_helper_private(person: PinnedIn, body: Allow, store: StoreIn) -> dict:
    if person.demo and body.allowed:  # only switching off works in a full copy
        demo.may_change(store, person.viewer.team_id, person.events)
    helper.allow_private(store, person.viewer, body.allowed)
    return {}


@router.post("/team/delete")
def delete_team(person: PinnedIn, body: Name, response: Response, store: StoreIn) -> dict:
    keys.delete_team(store, person.viewer, body.name)
    response.delete_cookie(COOKIE, path="/")
    return {}
