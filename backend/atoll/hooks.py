"""Where AI tools report that something happened, and the setup script that connects them.

Only the kind of activity is kept.
"""

import json
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from . import access, db, record, ripple
from .access import Refused
from .mcp_server import bearer

router = APIRouter()
SETUP = Path(__file__).with_name("connect.ps1").read_text(encoding="utf-8")
REMINDER = ("This project uses Atoll, the team's shared record of decisions. The Atoll tools are get_brief (what the "
            "team decided), find_decision (look one up), share_card (record a decision, fact, task, question or limit "
            "from this chat) and update_status (what you are working on, visible to the team). Decisions made in this "
            "chat reach teammates only through share_card.")

CHANGED = " A team decision that this work relies on has changed. Call the Atoll tool get_brief before you go on."


@router.get("/connect.ps1", response_class=PlainTextResponse)
def setup() -> str:
    """The same for everyone. It holds no key: the line on the page gives it one."""
    return SETUP


@router.get("/api/connected")
def is_connected(request: Request) -> dict:
    """For the setup script, with an AI's key. Asking does not count as the AI's first message."""
    store = request.app.state.store
    with store.engine.connect() as c:
        agent = access.agent(c, bearer(request.headers), store.clock())
        if agent is None:
            raise Refused(401, "bad_key", "This key does not work.")
        team = c.scalar(select(db.team.c.name).where(db.team.c.id == agent.team_id))
        e = db.event.c
        active = c.scalar(select(e.id).where(e.team_id == agent.team_id, e.actor_id == agent.id, e.kind == "activity").limit(1))
    return {"id": agent.id, "name": agent.name, "team": team, "connected": agent.connected_at is not None,
            "active": active is not None}


@router.post("/hook")
async def hook(request: Request) -> dict:
    store = request.app.state.store

    def who():
        with store.engine.connect() as c:
            return access.agent(c, bearer(request.headers), store.clock())

    agent = await run_in_threadpool(who)
    if agent is None:
        raise Refused(401, "bad_key", "This key does not work.")
    if agent.demo_until is not None:
        return {}  # the demo offers no hooks, and keeps nothing if somebody adds one
    # The body holds the prompt, file contents or command output. Read the event name and let the rest go.
    try:
        name = json.loads(await request.body()).get("hook_event_name")
    except (ValueError, AttributeError, RecursionError):
        return {}
    kind = record.ACTIVITIES.get(name) if isinstance(name, str) else None
    if kind is None:
        return {}

    try:
        store.limits.use("hook " + agent.id)
    except Refused:
        return {}  # far too many at once: keep quiet and keep nothing

    def save() -> bool:
        record.connected(store, agent)
        record.activity(store, agent, kind)
        return name in ("SessionStart", "UserPromptSubmit") and ripple.unseen(store, agent)

    waiting = await run_in_threadpool(save)
    say = (REMINDER if name == "SessionStart" else "") + (CHANGED if waiting else "")
    if say:
        return {"hookSpecificOutput": {"hookEventName": name, "additionalContext": say.strip()}}
    return {}
