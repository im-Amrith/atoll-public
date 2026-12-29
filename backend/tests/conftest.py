import os
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine, make_url
from sqlalchemy.exc import OperationalError

NAME = "ATOLL_TEST_DATABASE_URL"
ENV = Path(__file__).resolve().parents[2] / ".env"


def _find_url() -> URL | None:
    value = os.environ.get(NAME, "")
    if not value and ENV.is_file():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith(NAME + "="):
                value = line.split("=", 1)[1].strip()
    # A URL object hides its password when pytest prints it. A plain string would not.
    return make_url(value).set(drivername="postgresql+psycopg") if value else None


@pytest.fixture(scope="session")
def postgres():
    """An engine for the project's own Postgres test server."""
    url = _find_url()
    if url is None:
        pytest.skip(f"Postgres not tested: {NAME} is not set. Run scripts/testdb.py setup")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        engine.connect().close()
    except OperationalError:
        pytest.fail("The Postgres test server is not answering. Run: "
                    r".venv\Scripts\python scripts\testdb.py start", pytrace=False)
    yield engine
    engine.dispose()
