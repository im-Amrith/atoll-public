"""Settings from the environment, or from .env in the project folder."""

import os
import secrets
from pathlib import Path

from . import db
from .record import Store

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> None:
    file = ROOT / ".env"
    if file.is_file():
        for line in file.read_text(encoding="utf-8").splitlines():
            name, found, value = line.partition("=")
            if found and value.strip() and not name.lstrip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip())


def hosted() -> bool:
    """The Dockerfile sets this. Files on such a server are lost on restart, so nothing may be kept in them."""
    return os.environ.get("ATOLL_HOSTED", "") not in ("", "0")


def check() -> None:
    """Stops at once when a setting is missing, before anything is opened."""
    load_env()
    if hosted():
        lost = [n for n in ("DATABASE_URL", "ATOLL_SECRET", "ATOLL_SETUP_CODE") if not os.environ.get(n)]
        if lost:
            raise SystemExit(f"This server is hosted, so it needs these settings: {', '.join(lost)}. Without them, "
                             "data would be lost on every restart. See docs/DEPLOY.md.")
        if not os.environ["DATABASE_URL"].startswith(("postgres://", "postgresql://")):
            raise SystemExit("DATABASE_URL must be a Postgres address, starting with postgresql://.")


def open_store() -> Store:
    check()
    url = os.environ.get("DATABASE_URL")
    secret = os.environ.get("ATOLL_SECRET")
    if not secret:
        if url:
            raise SystemExit("Set ATOLL_SECRET to a long random text before using DATABASE_URL. PINs depend on it, "
                             "so keep it the same from then on.")
        file = ROOT / "data" / "server-secret"
        file.parent.mkdir(exist_ok=True)
        if not file.is_file():
            file.write_text(secrets.token_hex(32), encoding="ascii")
        secret = file.read_text(encoding="ascii").strip()
    return Store(db.connect(url or f"sqlite:///{(ROOT / 'data' / 'atoll.db').as_posix()}"), secret)
