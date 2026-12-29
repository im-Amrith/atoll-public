"""A private Postgres server for Atoll's tests. It never touches any other server.

    python scripts/testdb.py setup    create it once, and start it
    python scripts/testdb.py start
    python scripts/testdb.py stop

The data is in .pgtest/ and the address, with its random password, is in .env.
Both stay out of git. The password is never printed.
"""

import os
import re
import secrets
import socket
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".pgtest"
DATA = HOME / "data"
ENV = ROOT / ".env"
NAME = "ATOLL_TEST_DATABASE_URL"
BIN = Path(os.environ.get("ATOLL_PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))


def run(program: str, *args: str) -> int:
    # The server inherits our output pipes on Windows, so capturing them would hang.
    return subprocess.run(
        [str(BIN / program), *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode


def free_port() -> int:
    for port in range(5433, 5500):
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                continue
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    sys.exit("No free port between 5433 and 5499.")


def running() -> bool:
    return run("pg_ctl", "status", "-D", str(DATA)) == 0


def start() -> None:
    if not (DATA / "PG_VERSION").is_file():
        sys.exit("The test database does not exist yet. Run: python scripts/testdb.py setup")
    if running():
        print("The test database is already running.")
        return
    if run("pg_ctl", "start", "-w", "-t", "30", "-D", str(DATA), "-l", str(HOME / "server.log")):
        sys.exit("The test database did not start. See .pgtest/server.log")
    print("The test database is running.")


def stop() -> None:
    if not running():
        print("The test database is not running.")
        return
    if run("pg_ctl", "stop", "-w", "-m", "fast", "-D", str(DATA)):
        sys.exit("The test database did not stop. See .pgtest/server.log")
    print("The test database is stopped.")


def setup() -> None:
    if DATA.exists():
        sys.exit("The test database already exists. Run: python scripts/testdb.py start")
    old = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    if re.search(rf"(?m)^{NAME}=.", old):
        sys.exit(f"{NAME} is already set in .env. Remove that line first.")

    HOME.mkdir(exist_ok=True)
    password, port = secrets.token_urlsafe(32), free_port()
    password_file = HOME / "pw.tmp"
    try:
        password_file.write_text(password, encoding="ascii")
        code = run("initdb", "-D", str(DATA), "-U", "atoll", "-E", "UTF8", "--locale=C",
                   "--auth=scram-sha-256", f"--pwfile={password_file}")
    finally:
        password_file.unlink(missing_ok=True)
    if code:
        sys.exit("Postgres could not create the data folder.")

    with (DATA / "postgresql.conf").open("a", encoding="utf-8") as f:
        f.write(f"\n# Atoll tests\nlisten_addresses = '127.0.0.1'\nport = {port}\n")
    start()
    with psycopg.connect(host="127.0.0.1", port=port, user="atoll", password=password,
                         dbname="postgres", autocommit=True) as db:
        db.execute("CREATE DATABASE atoll_test")

    if old and not old.endswith("\n"):
        old += "\n"
    ENV.write_text(f"{old}{NAME}=postgresql://atoll:{password}@127.0.0.1:{port}/atoll_test\n",
                   encoding="utf-8")
    print(f"Ready on 127.0.0.1:{port}. The address is in .env as {NAME}.")


if __name__ == "__main__":
    commands = {"setup": setup, "start": start, "stop": stop}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()
