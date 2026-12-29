"""The web server. It serves the browser's API, the AI tools, the hooks and the built web page."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine
from starlette.datastructures import Headers, MutableHeaders

from . import access, hooks, mcp_server, settings, web
from .access import Refused
from .record import Store

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
SAFE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"}


BODY_LIMIT = 1_000_000
HOOK_BODY_LIMIT = 20_000_000  # hooks send whole tool outputs, which are read past and thrown away


def _too_big(headers: Headers, path: str) -> bool:
    size = headers.get("content-length", "")
    if "transfer-encoding" in headers:
        return True  # nothing that talks to Atoll needs to hide how much it sends
    return bool(size) and (not size.isdecimal() or int(size) > (HOOK_BODY_LIMIT if path == "/hook" else BODY_LIMIT))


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

        if path in ("/mcp", "/mcp/"):
            store: Store = self.api.state.store

            def known() -> bool:
                with store.engine.connect() as c:
                    return access.agent(c, mcp_server.bearer(headers)) is not None

            if not await run_in_threadpool(known):
                refused = _refusal(Refused(401, "bad_key", "This key does not work."))
                return await refused(scope, receive, safe_send)
            return await self.tools(dict(scope, path="/mcp", raw_path=b"/mcp", root_path=""), receive, safe_send)

        if path.startswith("/api/") and scope["method"] not in ("GET", "HEAD"):
            # A browser always says which page sent a POST. It must be ours.
            if not _from_our_page(headers):
                refused = _refusal(Refused(403, "other_site", "This request did not come from Atoll's own page."))
                return await refused(scope, receive, safe_send)
        await self.app(scope, receive, safe_send)


def create_app(dist: Path = DIST, engine: Engine | None = None, secret: str = "", clock=None) -> FastAPI:
    mcp = mcp_server.build(lambda: app.state.store)
    tools = mcp_server.as_app(mcp)

    @asynccontextmanager
    async def running(app: FastAPI):
        if app.state.store is None:
            app.state.store = await run_in_threadpool(settings.open_store)
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Atoll", lifespan=running, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = Store(engine, secret, clock) if engine else None
    app.add_middleware(Gate, api=app, tools=tools)

    @app.exception_handler(Refused)
    async def refused(_request: Request, error: Refused):
        return _refusal(error)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, error: RequestValidationError):
        # Names the field, but never repeats what was sent.
        fields = ", ".join(sorted({str(e["loc"][-1]) for e in error.errors()}))
        return JSONResponse({"code": "invalid", "message": f"Something is missing or too long: {fields}."}, 422)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(web.router)
    app.include_router(hooks.router)

    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:

        @app.get("/", response_class=PlainTextResponse, status_code=503)
        def not_built() -> str:
            return "The web page is not built yet. Run: npm --prefix frontend run build"

    return app


app = create_app()
