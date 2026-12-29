"""Where Claude Code and Codex report that something happened. Only the kind of activity is kept."""

import json

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool

from . import access, record
from .access import Refused
from .mcp_server import bearer

router = APIRouter()
REMINDER = ("This project uses Atoll, the team's shared record of decisions. The Atoll tools are get_brief (what the "
            "team decided), find_decision (look one up), share_card (record a decision, fact, task, question or limit "
            "from this chat) and update_status (what you are working on, visible to the team). Decisions made in this "
            "chat reach teammates only through share_card.")


@router.post("/hook")
async def hook(request: Request) -> dict:
    store = request.app.state.store

    def who():
        with store.engine.connect() as c:
            return access.agent(c, bearer(request.headers))

    agent = await run_in_threadpool(who)
    if agent is None:
        raise Refused(401, "bad_key", "This key does not work.")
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

    def save() -> None:
        record.connected(store, agent)
        record.activity(store, agent, kind)

    await run_in_threadpool(save)
    if name == "SessionStart":
        return {"hookSpecificOutput": {"hookEventName": name, "additionalContext": REMINDER}}
    return {}
