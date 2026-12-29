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


def open_store() -> Store:
    load_env()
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
