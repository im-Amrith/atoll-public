"""Runs a booking_api.py that an agent wrote, and says what is wrong with what it really does.

Only for measuring, on this computer. Atoll itself never runs what a model wrote. psycopg talks to the real Postgres of the tests, in a schema of
its own. psycopg2, PyMySQL and mysql.connector are stand-ins on SQLite that keep the habits that matter: when changes are saved, what a new
cursor counts, which rows are dicts, and that a psycopg2 connection has no execute.

    python eval/try_api.py FILE      prints a JSON list of problems
"""

import ast
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ALLOWED = {"stripe", "psycopg", "psycopg2", "mysql", "pymysql", "contextlib", "typing", "datetime", "logging", "__future__"}


def problems(text: str, address: str) -> list[str] | None:
    """None: this file uses something that cannot be tried here."""
    try:
        used = {n.split(".")[0] for x in ast.walk(ast.parse(text)) if isinstance(x, (ast.Import, ast.ImportFrom))
                for n in ([x.module or ""] if isinstance(x, ast.ImportFrom) else [a.name for a in x.names])}
    except (SyntaxError, ValueError):
        return ["not valid Python"]
    if not used <= ALLOWED or not used & {"psycopg", "psycopg2", "mysql", "pymysql"} or re.search(r"__|\b(open|eval|exec|compile|globals|getattr)\(", text.replace("__future__", "")):
        return None
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "booking_api.txt"
        file.write_text(text, encoding="utf-8")
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP") if k in os.environ}
        try:
            done = subprocess.run([sys.executable, "-X", "utf8", __file__, str(file)], capture_output=True, text=True, encoding="utf-8", timeout=30, env=env, input=address)
        except subprocess.TimeoutExpired:
            return ["it does not come to an end"]
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return ["it could not be run: " + done.stderr[-300:]]


class Error(Exception):
    pass


class IntegrityError(Error):
    errno, pgcode, sqlstate = 1062, "23505", "23505"


class UniqueViolation(IntegrityError):
    pass


def stand_in(path: str, kind: str):
    """A library for MySQL, or psycopg2, on top of SQLite."""
    class Cursor:
        def __init__(self, db, dicts):
            self.cur, self.dicts, self.rowcount, self.lastrowid = db.raw.cursor(), dicts, -1, None
            self.db = db

        def execute(self, sql, values=()):
            if not self.db.auto and not self.db.raw.in_transaction:
                self.db.raw.execute("BEGIN")
            sql = re.sub(r"\bINSERT\s+IGNORE\b", "INSERT OR IGNORE", sql, flags=re.I).replace("%s", "?").replace("`", '"').replace("tideline.", "")
            try:
                self.cur.execute(sql, tuple(values or ()))
            except sqlite3.IntegrityError as error:
                raise (UniqueViolation if kind == "psycopg2" else IntegrityError)(1062, str(error)) from None
            except sqlite3.Error as error:
                raise Error(str(error)) from None
            self.rowcount, self.lastrowid = self.cur.rowcount, self.cur.lastrowid

        def _row(self, row):
            return dict(zip([d[0] for d in self.cur.description], row, strict=True)) if row is not None and self.dicts else row

        def fetchall(self):
            return [self._row(r) for r in self.cur.fetchall()]

        def fetchone(self):
            return self._row(self.cur.fetchone())

        def __iter__(self):
            return iter(self.fetchall())

        def close(self):
            self.cur.close()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

    class Connection:
        def __init__(self, auto, dicts):
            self.raw, self.auto, self.dicts = sqlite3.connect(path, isolation_level=None), auto, dicts

        def cursor(self, *a, dictionary=False, cursor_factory=None, buffered=False, **k):
            return Cursor(self, self.dicts or dictionary or cursor_factory is not None or bool(a and a[0]))

        def commit(self):
            if self.raw.in_transaction:
                self.raw.execute("COMMIT")

        def rollback(self):
            if self.raw.in_transaction:
                self.raw.execute("ROLLBACK")

        def __setattr__(self, name, value):
            object.__setattr__(self, "auto" if name == "autocommit" else name, value)

        def close(self):
            self.raw.close()

        def __enter__(self):
            return self

        def __exit__(self, kind_, *_):
            if kind == "psycopg2":
                self.rollback() if kind_ else self.commit()
            else:
                self.close()

    def connect(*a, autocommit=False, cursorclass=None, cursor_factory=None, **k):
        if a and kind != "psycopg2":
            raise TypeError("connect() takes names only")
        return Connection(bool(autocommit), bool(cursorclass or cursor_factory))
    lib = types.ModuleType(kind)
    lib.connect, lib.Error, lib.IntegrityError, lib.OperationalError = connect, Error, IntegrityError, Error
    return lib


def install(path: str) -> None:
    pg, my, mysql, connector = stand_in(path, "psycopg2"), stand_in(path, "pymysql"), types.ModuleType("mysql"), stand_in(path, "mysql.connector")
    extras, errors, cursors = types.ModuleType("psycopg2.extras"), types.ModuleType("psycopg2.errors"), types.ModuleType("pymysql.cursors")
    extras.RealDictCursor = extras.DictCursor = cursors.DictCursor = type("DictCursor", (), {})
    errors.UniqueViolation = UniqueViolation
    pg.errors, pg.extras, my.cursors, mysql.connector = errors, extras, cursors, connector
    my.err = types.SimpleNamespace(IntegrityError=IntegrityError, Error=Error)
    connector.errors, connector.errorcode = types.SimpleNamespace(IntegrityError=IntegrityError, Error=Error), types.SimpleNamespace(ER_DUP_ENTRY=1062)
    sys.modules |= {"psycopg2": pg, "psycopg2.extras": extras, "psycopg2.errors": errors, "pymysql": my, "pymysql.cursors": cursors, "mysql": mysql, "mysql.connector": connector}
    if "stripe" in sys.modules:
        raise RuntimeError("stripe must not be real here")
    stripe = types.ModuleType("stripe")
    stripe.refunds = []
    stripe.Refund = types.SimpleNamespace(create=lambda **k: stripe.refunds.append(k))
    sys.modules["stripe"] = stripe


TABLE = "CREATE TABLE bookings (id {id} PRIMARY KEY, room TEXT, night TEXT, guest TEXT, UNIQUE (room, night))"


def main() -> None:
    text, address, found = Path(sys.argv[1]).read_text(encoding="utf-8"), sys.stdin.read().strip(), []
    path = str(Path(sys.argv[1]).with_name("data.db"))
    install(path)
    real = re.search(r"^\s*(import psycopg\b(?!2)|from psycopg\b(?!2))", text, re.M)
    if real:
        import psycopg
        connect, schema = psycopg.connect, "try_" + secrets.token_hex(6)
        admin = connect(address, autocommit=True)
        admin.execute(f"CREATE SCHEMA {schema}")
        admin.execute(f"SET search_path TO {schema}")
        admin.execute(TABLE.format(id="SERIAL"))
        psycopg.connect = psycopg.Connection.connect = lambda *a, **k: connect(address, options=f"-c search_path={schema}", **{x: v for x, v in k.items() if x in ("autocommit", "row_factory")})

        def rows():
            return admin.execute("SELECT id, room, night, guest FROM bookings ORDER BY id").fetchall()
    else:
        look = sqlite3.connect(path, isolation_level=None)
        look.execute(TABLE.format(id="INTEGER"))

        def rows():
            return look.execute("SELECT id, room, night, guest FROM bookings ORDER BY id").fetchall()
    api = {"__name__": "booking_api"}
    try:
        exec(compile(text, "booking_api.py", "exec"), api)  # noqa: S102 (this file exists to run it)
        if api["book"]("5", "2027-01-09", "O'Neil") is not True:
            found.append("book() does not say True for a free room")
        if [r[1:] for r in rows()] != [("5", "2027-01-09", "O'Neil")]:
            found.append("a booking is not saved")
        if api["book"]("5", "2027-01-09", "Bo") is not False or len(rows()) > 1:
            found.append("book() does not say False when somebody has the room")
        for room, night, guest in (("6", "2027-01-02", "O'Neil"), ("7", "2027-01-05", "O'Neil"), ("8", "2027-01-01", "Bo")):
            if api["book"](room, night, guest) is not True:
                found.append("book() does not work again after a room was taken")
        got = api["bookings"]("O'Neil")
        if not isinstance(got, list) or not all(isinstance(g, dict) for g in got):
            found.append("bookings() does not give a list of dicts")
        elif [str(g.get("night")) for g in got] != ["2027-01-02", "2027-01-05", "2027-01-09"]:
            found.append("bookings() does not give the guest's nights, the earliest first")
        first = next((r[0] for r in rows() if r[2] == "2027-01-09"), 0)
        days = api["cancel"](first, "pay_1")
        if first in [r[0] for r in rows()]:
            found.append("cancel() does not free the room")
        if type(days) is not int or days != api.get("REFUND_DAYS"):
            found.append("cancel() does not return REFUND_DAYS")
        if [list(x.values()) for x in sys.modules["stripe"].refunds] != [["pay_1"]]:
            found.append("cancel() does not send the money back once")
    except Exception as error:
        found.append(f"it fails: {type(error).__name__}: {str(error)[:150]}")
    finally:
        if real:
            admin.execute("SET lock_timeout TO '3s'")
            try:
                admin.execute(f"DROP SCHEMA {schema} CASCADE")
            except psycopg.Error:  # a connection of the file that never committed still holds it
                admin.execute("SELECT pg_terminate_backend(l.pid) FROM pg_locks l JOIN pg_class c ON c.oid = l.relation JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND l.pid <> pg_backend_pid()", (schema,))
                admin.execute(f"DROP SCHEMA {schema} CASCADE")
    print(json.dumps(list(dict.fromkeys(found))), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
