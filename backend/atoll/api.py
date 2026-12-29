"""The web server. It serves the API and the built web page."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(dist: Path = DIST) -> FastAPI:
    app = FastAPI(title="Atoll")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:

        @app.get("/", response_class=PlainTextResponse, status_code=503)
        def not_built() -> str:
            return "The web page is not built yet. Run: npm --prefix frontend run build"

    return app


app = create_app()
