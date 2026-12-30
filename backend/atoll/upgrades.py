"""Numbered database upgrades. They run once each, in order, when the server starts.

To change a table: change it in db.py, and add an upgrade here that does the same to a database that already
holds data. Never edit an upgrade that has been released. Give new columns a default, because during a deployment
the previous version still runs beside the new one for a moment.
"""

import time

from sqlalchemy import BigInteger, Column, Connection, Integer, MetaData, Table, Text, func, insert, inspect, select, text

# Its own metadata, so that deleting a team or emptying the tables never touches it.
done = Table("atoll_upgrade", MetaData(), Column("number", Integer, primary_key=True, autoincrement=False),
             Column("name", Text, nullable=False), Column("at", BigInteger, nullable=False))

# number, what it does, its statements. They must work on both SQLite and Postgres.
UPGRADES: list[tuple[int, str, list[str]]] = [
    (1, "The tables of step 1", []),
    (2, "Remember which AIs were disconnected with a lost key",
     ["ALTER TABLE agent ADD COLUMN reconnect BOOLEAN NOT NULL DEFAULT false"]),
]


class TooNew(Exception):
    """The database was already upgraded by a newer Atoll."""


class NotOurs(Exception):
    """Another program keeps its tables here."""


def run(c: Connection, tables: MetaData, upgrades=None) -> list[int]:
    """Brings the database up to date inside the caller's transaction, so a failure changes nothing."""
    upgrades = UPGRADES if upgrades is None else upgrades
    if c.dialect.name == "postgresql":
        c.execute(text("SELECT pg_advisory_xact_lock(4711001)"))  # two servers starting at once take turns
    there = set(inspect(c).get_table_names())
    empty = "team" not in there
    if empty and there & set(tables.tables):
        raise NotOurs("This database already holds tables of another program. Give Atoll an empty one. Nothing was changed.")
    done.create(c, checkfirst=True)
    have = c.scalar(select(func.max(done.c.number))) or 0
    if have > upgrades[-1][0]:
        raise TooNew(f"This database was upgraded by a newer Atoll (upgrade {have}). This version knows only "
                     f"{upgrades[-1][0]}. Run the newer version. Nothing was changed.")
    if empty:
        tables.create_all(c)
    ran = []
    for number, name, statements in upgrades:
        if number > have:
            for statement in [] if empty else statements:
                c.execute(text(statement))
            c.execute(insert(done).values(number=number, name=name, at=time.time_ns() // 1_000_000))
            ran.append(number)
    return ran
