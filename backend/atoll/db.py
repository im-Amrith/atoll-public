"""Tables and connections. The same tables work on SQLite and Postgres."""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import (URL, BigInteger, Boolean, Column, Connection, Engine, Index, Integer, MetaData, String,
                        Table, Text, create_engine, event as on, false, make_url)

from . import upgrades

metadata = MetaData()


def _table(name: str, *columns, **options) -> Table:
    """Every table has a team, so deleting a team can remove all of it."""
    key = [] if name == "team" else [Column("team_id", String(16), nullable=False, index=True)]
    return Table(name, metadata, *key, *columns, **options)


def _id() -> Column:
    return Column("id", String(16), primary_key=True)


def _time(name: str, **options) -> Column:
    return Column(name, BigInteger, **options)  # milliseconds since 1970


team = _table("team", _id(), Column("name", Text, nullable=False), Column("owner_id", String(16), nullable=False),
              _time("created_at"), Column("events", Integer, nullable=False), Column("last_hash", String(64)),
              # The owner allows that text goes to a hosted model.
              Column("helper_on", Boolean, nullable=False, default=False, server_default=false()),
              # Only demo.py sets this, when it makes a visitor's own copy of the made-up team. Such a team needs no PIN and ends at this time.
              _time("demo_until"))

person = _table("person", _id(), Column("name", Text, nullable=False), Column("key_hash", String(64), unique=True),
                Column("pin_hash", Text), Column("pin_tries", Integer, nullable=False, default=0),
                _time("pin_locked_until"), _time("joined_at"), _time("left_at"),
                Column("zone", String(64)),  # such as Asia/Kolkata, for "last week"
                # Their private cards may go to the hosted model too.
                Column("helper_private", Boolean, nullable=False, default=False, server_default=false()),
                Column("look", String(16)))  # their character on the island, if they chose one

# Calls to the hosted model and what they cost, by day. Never what was asked. The rows without a team are the server's own
# totals. They stay when a team is deleted, so that nobody gets a new budget by making a new team.
helper_use = _table("helper_use", _id(), Column("calls", Integer, nullable=False), Column("cost", BigInteger, nullable=False))

invite = _table("invite", _id(), Column("token_hash", String(64), unique=True, nullable=False),
                Column("name", Text, nullable=False), Column("person_id", String(16)),
                _time("expires_at", nullable=False), _time("used_at"))

session = _table("session", Column("token_hash", String(64), primary_key=True),
                 Column("person_id", String(16), nullable=False), _time("expires_at", nullable=False), _time("pin_at"))

agent = _table("agent", _id(), Column("owner_id", String(16), nullable=False), Column("name", Text, nullable=False),
               Column("tool", String(20), nullable=False), Column("key_hash", String(64), unique=True, nullable=False),
               Column("may_share", Boolean, nullable=False, default=False), _time("connected_at"),
               _time("stopped_at"), _time("created_at"),
               # Disconnected because its person's key was replaced, and not yet connected again.
               Column("reconnect", Boolean, nullable=False, default=False, server_default=false()),
               Column("look", String(16)),  # its character on the island, if its owner chose one
               # Set by its owner, who alone sees them: what it is for, and how many tool calls a day.
               Column("goal", Text), Column("budget", Integer), _time("goal_from"), _time("paused_at"), Column("paused_why", String(8)))
agent_use = _table("agent_use", _id(), Column("day", String(10), nullable=False), Column("calls", Integer, nullable=False))  # one row for each AI with a budget
kept_reason = _table("kept_reason", _id(), Column("card_id", String(16), nullable=False), Column("fact_id", String(16), nullable=False),
                     Column("person_id", String(16), nullable=False), _time("at", nullable=False))  # "this decision still holds", said by a person

card = _table(
    "card", _id(), Column("owner_id", String(16), nullable=False), Column("agent_id", String(16)),
    Column("type", String(10), nullable=False), Column("subject", Text, nullable=False),
    Column("subject_key", Text, nullable=False), Column("value", Text, nullable=False),
    Column("value_key", Text, nullable=False), Column("text", Text, nullable=False),
    Column("reason", Text, nullable=False), Column("proof", Text, nullable=False),
    Column("source", Text, nullable=False), Column("salt", String(32), nullable=False),
    Column("search", Text, nullable=False, default=""),  # every word of the card, tidied for finding
    # A random mark that changes with the card. A number would show how often it changed.
    Column("version", String(16), nullable=False),
    Column("status", String(12), nullable=False), Column("in_force", Boolean, nullable=False, default=False),
    Column("agreed_by", String(16)), _time("agreed_at"), _time("created_at"), _time("shared_at"), _time("changed_at"),
    Index("card_subject", "team_id", "subject_key"))

link = _table("link", _id(), Column("from_kind", String(4), nullable=False),  # card or work
              Column("from_id", String(16), nullable=False, index=True),
              Column("to_card", String(16), nullable=False, index=True),
              Column("kind", String(12), nullable=False), Column("confirmed", Boolean, nullable=False))

work = _table("work", _id(), Column("agent_id", String(16), nullable=False, index=True),
              Column("text", Text, nullable=False), Column("salt", String(32), nullable=False),
              Column("state", String(10), nullable=False), _time("created_at"), _time("changed_at"))

objection = _table("objection", _id(), Column("card_id", String(16), nullable=False, index=True),
                   Column("person_id", String(16), nullable=False), Column("reason", Text, nullable=False),
                   _time("created_at"), _time("settled_at"))

# A person said that two cards are about the same subject, or are not. It holds no words, because they can be private.
subject_match = _table("subject_match", _id(), Column("card_a", String(16), nullable=False, index=True),
                       Column("card_b", String(16), nullable=False, index=True), Column("same", Boolean, nullable=False),
                       Column("person_id", String(16), nullable=False), _time("at", nullable=False),
                       _time("undone_at"))

# A changed decision and what happens because of it. ripple.py has the states and the notes.
ripple = _table("ripple", _id(), Column("card_id", String(16), nullable=False, index=True), Column("kind", String(10), nullable=False),
                Column("person_id", String(16), nullable=False), Column("state", String(10), nullable=False),
                _time("opened_at", nullable=False), _time("told_at"), _time("paused_at"), _time("done_at"), Column("untouched", Integer))

ripple_part = _table("ripple_part", _id(), Column("ripple_id", String(16), nullable=False, index=True),
                     Column("item_kind", String(4), nullable=False), Column("item_id", String(16), nullable=False),
                     Column("agent_id", String(16)), Column("person_id", String(16), nullable=False),
                     Column("only_for", String(16)),  # the owner of the private card that this part comes from
                     Column("grp", String(6), nullable=False), Column("why", String(10), nullable=False), Column("via", String(16)),
                     Column("place", Integer, nullable=False), Column("after", Text, nullable=False),  # item IDs
                     Column("circle", Boolean, nullable=False, default=False, server_default=false()),
                     Column("note", String(6), nullable=False), _time("note_at"), _time("told_at"), _time("seen_at"),
                     _time("confirmed_at"), Column("ended", String(8), nullable=False))

# A person said that two cards do disagree, or do not. The newest answer counts.
clash_answer = _table("clash_answer", _id(), Column("card_a", String(16), nullable=False, index=True),
                      Column("card_b", String(16), nullable=False), Column("disagree", Boolean, nullable=False),
                      Column("person_id", String(16), nullable=False), _time("at", nullable=False))

# What the hosted model said about a pair that the rules were unsure about. Only IDs. Another version of a card asks again.
clash_guess = _table("clash_guess", _id(), Column("versions", String(40), nullable=False), Column("said", String(8), nullable=False),
                     _time("at", nullable=False), Column("card_a", String(16)), Column("card_b", String(16)))

# Imports. Only their owner can see them. Secrets are removed before anything is saved here.
import_job = _table("import_job", _id(), Column("owner_id", String(16), nullable=False),
                    Column("kind", String(10), nullable=False), Column("name", Text, nullable=False),
                    Column("fingerprint", String(64), nullable=False), Column("state", String(10), nullable=False),
                    Column("keep", Boolean, nullable=False), Column("parts", Integer, nullable=False),
                    Column("problem", Text, nullable=False), Column("kept", Integer, nullable=False), Column("used_model", String(40), nullable=False),
                    _time("created_at", nullable=False), _time("delete_at"), _time("finished_at"),
                    Column("summary", Text, nullable=False, default="", server_default=""))  # goes with the text
import_part = _table("import_part", _id(), Column("job_id", String(16), nullable=False, index=True),
                     Column("number", Integer, nullable=False), Column("text", Text, nullable=False),
                     Column("source", Text, nullable=False),
                     Column("hidden", Text, nullable=False),  # encrypted: what might be a secret, until the review ends
                     _time("read_at"))
import_find = _table("import_find", _id(), Column("job_id", String(16), nullable=False, index=True),
                     Column("part", Integer, nullable=False), Column("place", Integer, nullable=False),
                     Column("type", String(10), nullable=False), Column("subject", Text, nullable=False),
                     Column("value", Text, nullable=False), Column("text", Text, nullable=False),
                     Column("reason", Text, nullable=False), Column("proof", Text, nullable=False),
                     Column("source", Text, nullable=False), Column("said_by", Text, nullable=False),
                     Column("said_at", String(20), nullable=False), Column("maybe", Boolean, nullable=False, default=False, server_default=false()),  # less sure
                     Column("state", String(10), nullable=False),
                     Column("card_id", String(16)))

# Moving a chat. Only its owner can see it. The goal and the next step are the only words, and they go after 7 days.
handoff = _table("handoff", _id(), Column("owner_id", String(16), nullable=False), Column("agent_id", String(16)),
                 Column("code_hash", String(64), unique=True, nullable=False), Column("goal", Text, nullable=False), Column("next_step", Text, nullable=False),
                 Column("cards", Text, nullable=False),  # their IDs
                 Column("state", String(10), nullable=False), Column("round", Integer, nullable=False), Column("questions", Integer, nullable=False),
                 _time("created_at", nullable=False), Column("summary", Text, nullable=False, default="", server_default=""))
handoff_answer = _table("handoff_answer", _id(), Column("handoff_id", String(16), nullable=False, index=True),
                        Column("item", String(16), nullable=False), Column("round", Integer, nullable=False))  # a question that was answered right

# Messages between AIs. Their two owners can read them, a draft only the owner of the AI that wrote it. talk.py has the rule.
message = _table("message", _id(), Column("thread", String(16), nullable=False, index=True), Column("turn", Integer, nullable=False),
                 Column("kind", String(8), nullable=False), Column("from_agent", String(16), nullable=False, index=True), Column("to_agent", String(16), nullable=False, index=True),
                 Column("from_person", String(16), nullable=False), Column("to_person", String(16), nullable=False), Column("text", Text, nullable=False),
                 Column("salt", String(32), nullable=False), Column("cards", Text, nullable=False),  # what a stand-in quoted. Only IDs
                 Column("state", String(8), nullable=False), _time("created_at", nullable=False), _time("sent_at"), _time("seen_at"))
overlap = _table("overlap", _id(), Column("work_a", String(16), nullable=False), Column("work_b", String(16), nullable=False),
                 Column("person_a", String(16), nullable=False), Column("person_b", String(16), nullable=False), _time("at", nullable=False), _time("closed_at"))
review = _table("review", _id(), Column("owner_id", String(16), nullable=False, index=True), Column("repository", Text, nullable=False), Column("number", Integer, nullable=False),
                _time("at", nullable=False), _time("shared_at"), Column("lines", Integer, nullable=False), Column("cards", Integer, nullable=False), Column("helped", String(20), nullable=False),
                Column("notes", Text, nullable=False), Column("found", Text, nullable=False))  # card, file and line. Never the code
reminder = _table("reminder", _id(), Column("from_person", String(16), nullable=False), Column("to_person", String(16), nullable=False, index=True),
                  Column("agent_id", String(16), nullable=False), _time("at", nullable=False), _time("seen_at"))

event = _table(
    "event", Column("seq", Integer, nullable=False), _id(), Column("kind", String(24), nullable=False),
    Column("actor_kind", String(8), nullable=False), Column("actor_id", String(16), nullable=False),
    Column("card_id", String(16), index=True), Column("other_id", String(16)), Column("work_id", String(16)),
    Column("person_id", String(16)), Column("agent_id", String(16)), Column("detail", String(16)),
    Column("only_for", String(16)),  # the one person who may see it, or nobody named: the whole team
    _time("at", nullable=False), Column("item_hash", String(64)),
    Column("prev_hash", String(64), nullable=False), Column("hash", String(64), nullable=False),
    Index("event_order", "team_id", "seq", unique=True), Index("event_actor", "team_id", "actor_id", "seq"))

request_key = _table("request_key", Column("actor_id", String(16), primary_key=True),
                     Column("key", String(64), primary_key=True), Column("action", String(40), nullable=False),
                     Column("body", String(64), nullable=False, default=""),  # keyed hashes, never the text
                     Column("result_id", String(16)), _time("at", nullable=False))


def connect(url: str | URL) -> Engine:
    if isinstance(url, str) and url.startswith("postgres://"):
        url = "postgresql://" + url.removeprefix("postgres://")
    url = make_url(url)
    if url.get_backend_name() == "sqlite":
        if url.database:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"timeout": 30})

        @on.listens_for(engine, "connect")
        def setup(connection, _):
            connection.isolation_level = None  # we send BEGIN ourselves, below
            for pragma in ("synchronous=NORMAL", "secure_delete=ON"):
                connection.execute(f"PRAGMA {pragma}")
            for wait in range(200):  # SQLite does not wait by itself when two programs do this at the same moment
                try:
                    connection.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError:
                    if wait == 199:
                        raise
                    time.sleep(0.05)

        @on.listens_for(engine, "begin")
        def begin(connection):
            # Without IMMEDIATE, two writers could both read the same last event.
            writing = connection.get_execution_options().get("atoll_write")
            connection.exec_driver_sql("BEGIN IMMEDIATE" if writing else "BEGIN")
    else:
        engine = create_engine(url.set(drivername="postgresql+psycopg"), pool_pre_ping=True,
                               connect_args={"connect_timeout": 10})
    try:
        with writing(engine) as c:
            upgrades.run(c, metadata)
    except BaseException:
        engine.dispose()
        raise
    return engine


@contextmanager
def reading(engine: Engine) -> Iterator[Connection]:
    """Every query inside sees the same moment. SQLite does this by itself."""
    connection = engine.connect()
    if engine.dialect.name != "sqlite":
        connection = connection.execution_options(isolation_level="REPEATABLE READ")
    with connection:
        yield connection


@contextmanager
def writing(engine: Engine) -> Iterator[Connection]:
    with engine.connect().execution_options(atoll_write=True) as connection, connection.begin():
        yield connection

# The crew of the demo: AI agents that keep one small made-up file each, and bring it in line after a change. crew.py has the flow.
workfile = _table("workfile", _id(), Column("agent_id", String(16), nullable=False), Column("work_id", String(16), nullable=False), Column("name", String(80), nullable=False),
                  Column("about", Text, nullable=False), Column("text", Text, nullable=False), _time("changed_at", nullable=False))
crew_run = _table("crew_run", _id(), Column("part_id", String(16), nullable=False, index=True), Column("agent_id", String(16), nullable=False), Column("file_id", String(16)),
                  Column("note", String(8), nullable=False), Column("state", String(8), nullable=False), Column("by", String(8), nullable=False), Column("server", String(16), nullable=False),
                  Column("tries", Integer, nullable=False), Column("calls", Integer, nullable=False), Column("old", Text, nullable=False), Column("draft", Text, nullable=False),
                  Column("reason", Text, nullable=False), _time("started_at", nullable=False), _time("beat_at", nullable=False), _time("ended_at"))
crew_step = _table("crew_step", _id(), Column("run_id", String(16), nullable=False, index=True), Column("agent_id", String(16), nullable=False), Column("n", Integer, nullable=False),
                   Column("kind", String(20), nullable=False), Column("why", Text, nullable=False), Column("said", Text, nullable=False), Column("ok", Boolean, nullable=False), _time("at", nullable=False))


def tidy(engine: Engine) -> None:
    """After private text was deleted: SQLite still holds it in its second file until that is written back and emptied."""
    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
