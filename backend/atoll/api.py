"""The web server. It serves the browser's API, the AI tools, the hooks and the built web page."""

import asyncio
import logging
import os
import time
import traceback
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as PoolTimeout
from starlette.datastructures import Headers, MutableHeaders

from . import access, demo, handoff, hooks, imports, mcp_server, record, ripple, settings, talk, web
from .access import Refused
from .record import Store

log = logging.getLogger("uvicorn.error")  # the log that is always shown
NOT_ANSWERING = (OperationalError, InterfaceError, PoolTimeout)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
SAFE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"}


STARTED = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
BODY_LIMIT = 1_000_000
IMPORT_BODY_LIMIT = 11_000_000  # 5 MB of text, which can double inside JSON. imports.py checks the real size
HOOK_BODY_LIMIT = 20_000_000  # hooks send whole tool outputs, which are read past and thrown away


def _too_big(headers: Headers, path: str) -> bool:
    size = headers.get("content-length", "")
    if "transfer-encoding" in headers:
        return True  # nothing that talks to Atoll needs to hide how much it sends
    return bool(size) and (not size.isdecimal() or int(size) > (
        HOOK_BODY_LIMIT if path == "/hook" else IMPORT_BODY_LIMIT if path in ("/api/imports/text", "/api/imports/file") else BODY_LIMIT))


def _from_our_page(headers: Headers) -> bool:
    try:
        origin = urlsplit(headers.get("origin", ""))
    except ValueError:
        return False
    return origin.scheme in ("http", "https") and origin.netloc == headers.get("host")


def _refusal(refused: Refused) -> JSONResponse:
    body = {"code": refused.code, "message": refused.message}
    if refused.card:
        body["card"] = refused.card
    return JSONResponse(body, refused.status)


def _waking() -> Refused:
    return Refused(503, "waking", "Atoll is waking up. This can take about a minute.")


class Files(StaticFiles):
    """Built files have their content in their name, so a browser may keep them. The free host sends only 5 GB a month."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        answer = super().file_response(full_path, stat_result, scope, status_code)
        at = scope["path"]
        answer.headers["cache-control"] = "public, max-age=31536000, immutable" if at.startswith("/assets/") else "public, max-age=86400" if at.startswith("/world/") or at == "/island.jpg" else "no-cache"
        return answer


class Gate:
    """Runs before everything else: safe headers, no requests from other sites, no AI tools without a key."""

    def __init__(self, app, api: FastAPI, tools):
        self.app, self.api, self.tools = app, api, tools

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers, path = Headers(scope=scope), scope["path"]

        async def safe_send(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                for name, value in SAFE_HEADERS.items():
                    out[name] = value
                if path.startswith("/api/"):
                    out["Cache-Control"] = "no-store"
            await send(message)

        if _too_big(headers, path):
            return await _refusal(Refused(413, "too_big", "That is too much to send at once."))(scope, receive, safe_send)

        store: Store | None = self.api.state.store
        if store is None and (path.startswith(("/api/", "/mcp", "/hook")) and path != "/api/health"):
            return await _refusal(_waking())(scope, receive, safe_send)

        if path in ("/mcp", "/mcp/"):

            def known() -> bool:
                with store.engine.connect() as c:
                    agent = access.agent(c, mcp_server.bearer(headers), store.clock())
                if agent is None:
                    return False
                try:
                    record.connected(store, agent)  # opening the tool is enough, so its person sees at once that it works
                except Refused:
                    return False
                return True

            try:
                refused = None if await run_in_threadpool(known) else Refused(401, "bad_key", "This key does not work.")
            except NOT_ANSWERING:
                refused = _waking()
            if refused:
                return await _refusal(refused)(scope, receive, safe_send)
            return await self.tools(dict(scope, path="/mcp", raw_path=b"/mcp", root_path=""), receive, safe_send)

        if path.startswith("/api/") and scope["method"] not in ("GET", "HEAD"):
            # A browser always says which page sent a POST. It must be ours.
            if not _from_our_page(headers):
                refused = _refusal(Refused(403, "other_site", "This request did not come from Atoll's own page."))
                return await refused(scope, receive, safe_send)
        await self.app(scope, receive, safe_send)


async def _open_store(app: FastAPI) -> None:
    """Keeps trying while a sleeping database wakes. Until it is open, pages are told that Atoll is waking up."""
    wait = 1
    while True:
        try:
            app.state.store = await run_in_threadpool(settings.open_store)
            await run_in_threadpool(imports.resume, app.state.store)
            await run_in_threadpool(ripple.resume, app.state.store)
            await run_in_threadpool(talk.sweep, app.state.store)  # the free host sleeps before six hours pass
            await run_in_threadpool(demo.begin, app.state.store, app.state.tools)
            return
        except NOT_ANSWERING:
            log.warning("The database is not answering, or its address or password is wrong. Trying again in %s s.", wait)
        except Exception:
            # Stay "not ready", so a host keeps the version that works instead of switching to this one.
            log.error("Atoll could not open its database. It will not start until this is fixed.\n%s",
                      settings.without_password(traceback.format_exc()))
            return
        await asyncio.sleep(wait)
        wait = min(wait * 2, 15)


async def _sweep(app: FastAPI) -> None:
    """Deletes old imported text a few times a day. More often would keep a sleeping database awake."""
    while True:
        await asyncio.sleep(6 * 3600)
        try:
            if app.state.store:
                await run_in_threadpool(imports.sweep, app.state.store)
                await run_in_threadpool(handoff.sweep, app.state.store)
                await run_in_threadpool(talk.sweep, app.state.store)
        except Exception as error:
            log.warning("Old imports could not be deleted: %s", type(error).__name__)


def _running() -> dict[str, str]:
    """On Render: which version answers, since when, and the most memory it used. Nothing about any team."""
    version = os.environ.get("RENDER_GIT_COMMIT", "")[:7]
    if not version:
        return {}
    try:
        used = Path("/proc/self/status").read_text()
        peak = int(used.split("VmHWM:")[1].split()[0]) // 1024
    except (OSError, IndexError, ValueError):
        peak = 0
    return {"version": version, "started": STARTED, "peak_memory_mb": str(peak)}


def create_app(dist: Path = DIST, engine: Engine | None = None, secret: str = "", clock=None, hosted: bool = False,
               setup_code: str = "") -> FastAPI:
    mcp = mcp_server.build(lambda: app.state.store)
    tools = mcp_server.as_app(mcp)

    @asynccontextmanager
    async def running(app: FastAPI):
        opening = None
        app.state.tools = mcp_server.door(app, asyncio.get_running_loop())
        if app.state.store is None:
            settings.check()
            app.state.hosted, app.state.setup_code = settings.hosted(), os.environ.get("ATOLL_SETUP_CODE", "").strip()
            if os.environ.get("DATABASE_URL"):
                opening = asyncio.create_task(_open_store(app))
            else:
                app.state.store = await run_in_threadpool(settings.open_store)
        if app.state.store:
            await run_in_threadpool(imports.resume, app.state.store)
            await run_in_threadpool(ripple.resume, app.state.store)
            await run_in_threadpool(talk.sweep, app.state.store)  # the free host sleeps before six hours pass
            await run_in_threadpool(demo.begin, app.state.store, app.state.tools)
        sweeping = asyncio.create_task(_sweep(app))
        async with mcp.session_manager.run():
            yield
        sweeping.cancel()
        with suppress(asyncio.CancelledError):
            await sweeping
        if stage := getattr(app.state.store, "demo", None):
            await run_in_threadpool(stage.close)
        if reader := getattr(app.state.store, "reader", None):
            await run_in_threadpool(reader.stop)
        if used := getattr(app.state.store, "helper", None):
            used.close()
        if used := getattr(app.state.store, "models", None):
            await run_in_threadpool(used.close)
        if opening:
            opening.cancel()
            with suppress(asyncio.CancelledError):
                await opening

    app = FastAPI(title="Atoll", lifespan=running, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = Store(engine, secret, clock) if engine else None
    app.state.hosted, app.state.setup_code = hosted, setup_code
    app.add_middleware(Gate, api=app, tools=tools)

    @app.exception_handler(Refused)
    async def refused(_request: Request, error: Refused):
        return _refusal(error)

    async def not_answering(_request: Request, error: Exception):
        log.warning("The database did not answer: %s", type(getattr(error, "orig", None) or error).__name__)
        return _refusal(_waking())

    for kind in NOT_ANSWERING:
        app.add_exception_handler(kind, not_answering)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, error: RequestValidationError):
        # Names the field, but never repeats what was sent.
        fields = ", ".join(sorted({str(e["loc"][-1]) for e in error.errors()}))
        return JSONResponse({"code": "invalid", "message": f"Something is missing or too long: {fields}."}, 422)

    @app.api_route("/api/health", methods=["GET", "HEAD"])  # uptime checkers often send HEAD
    async def health(response: Response) -> dict[str, str]:
        """Never touches the database, so a hosted database can rest. Not ok until it was opened once."""
        if app.state.store is None:
            response.status_code = 503
            return {"status": "starting"}
        return {"status": "ok"} | _running()

    app.include_router(web.router)
    app.include_router(hooks.router)

    if (dist / "index.html").is_file():
        app.mount("/", Files(directory=dist, html=True), name="web")
    else:

        @app.get("/", response_class=PlainTextResponse, status_code=503)
        def not_built() -> str:
            return "The web page is not built yet. Run: npm --prefix frontend run build"

    return app


app = create_app()
