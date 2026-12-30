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
    (3, "Time zones, joined subjects and imports", [
      "ALTER TABLE person ADD COLUMN zone VARCHAR(64)",
      "CREATE TABLE subject_match (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL PRIMARY KEY, "
      "card_a VARCHAR(16) NOT NULL, card_b VARCHAR(16) NOT NULL, same BOOLEAN NOT NULL, person_id "
      "VARCHAR(16) NOT NULL, at BIGINT NOT NULL, undone_at BIGINT)",
      "CREATE INDEX ix_subject_match_team_id ON subject_match (team_id)",
      "CREATE INDEX ix_subject_match_card_a ON subject_match (card_a)",
      "CREATE INDEX ix_subject_match_card_b ON subject_match (card_b)",
      "CREATE TABLE import_job (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL PRIMARY KEY, owner_id "
      "VARCHAR(16) NOT NULL, kind VARCHAR(10) NOT NULL, name TEXT NOT NULL, fingerprint VARCHAR(64) NOT "
      "NULL, state VARCHAR(10) NOT NULL, keep BOOLEAN NOT NULL, parts INTEGER NOT NULL, problem TEXT NOT "
      "NULL, kept INTEGER NOT NULL, used_model VARCHAR(40) NOT NULL, created_at BIGINT NOT NULL, delete_at "
      "BIGINT, finished_at BIGINT)",
      "CREATE INDEX ix_import_job_team_id ON import_job (team_id)",
      "CREATE TABLE import_part (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL PRIMARY KEY, job_id "
      "VARCHAR(16) NOT NULL, number INTEGER NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL, hidden TEXT "
      "NOT NULL, read_at BIGINT)",
      "CREATE INDEX ix_import_part_team_id ON import_part (team_id)",
      "CREATE INDEX ix_import_part_job_id ON import_part (job_id)",
      "CREATE TABLE import_find (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL PRIMARY KEY, job_id "
      "VARCHAR(16) NOT NULL, part INTEGER NOT NULL, place INTEGER NOT NULL, type VARCHAR(10) NOT NULL, "
      "subject TEXT NOT NULL, value TEXT NOT NULL, text TEXT NOT NULL, reason TEXT NOT NULL, proof TEXT NOT "
      "NULL, source TEXT NOT NULL, said_by TEXT NOT NULL, said_at VARCHAR(20) NOT NULL, state VARCHAR(10) "
      "NOT NULL, card_id VARCHAR(16))",
      "CREATE INDEX ix_import_find_team_id ON import_find (team_id)",
      "CREATE INDEX ix_import_find_job_id ON import_find (job_id)"]),
    (4, "Ripples, answers about disagreements, and proposals that are less sure", [
      "ALTER TABLE import_find ADD COLUMN maybe BOOLEAN NOT NULL DEFAULT false",
      "CREATE TABLE ripple (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, card_id VARCHAR(16) NOT NULL,"
      " kind VARCHAR(10) NOT NULL, person_id VARCHAR(16) NOT NULL, state VARCHAR(10) NOT NULL, opened_at BIGINT "
      "NOT NULL, told_at BIGINT, paused_at BIGINT, done_at BIGINT, untouched INTEGER, PRIMARY KEY (id))",
      "CREATE INDEX ix_ripple_card_id ON ripple (card_id)",
      "CREATE INDEX ix_ripple_team_id ON ripple (team_id)",
      "CREATE TABLE ripple_part (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, ripple_id VARCHAR(16) "
      "NOT NULL, item_kind VARCHAR(4) NOT NULL, item_id VARCHAR(16) NOT NULL, agent_id VARCHAR(16), person_id "
      "VARCHAR(16) NOT NULL, only_for VARCHAR(16), grp VARCHAR(6) NOT NULL, why VARCHAR(10) NOT NULL, via "
      "VARCHAR(16), place INTEGER NOT NULL, after TEXT NOT NULL, circle BOOLEAN DEFAULT false NOT NULL, note "
      "VARCHAR(6) NOT NULL, note_at BIGINT, told_at BIGINT, seen_at BIGINT, confirmed_at BIGINT, ended "
      "VARCHAR(8) NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_ripple_part_ripple_id ON ripple_part (ripple_id)",
      "CREATE INDEX ix_ripple_part_team_id ON ripple_part (team_id)",
      "CREATE TABLE clash_answer (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, card_a VARCHAR(16) NOT "
      "NULL, card_b VARCHAR(16) NOT NULL, disagree BOOLEAN NOT NULL, person_id VARCHAR(16) NOT NULL, at BIGINT "
      "NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_clash_answer_card_a ON clash_answer (card_a)",
      "CREATE INDEX ix_clash_answer_team_id ON clash_answer (team_id)"]),
    (5, "The hosted model: who allows it, and what it cost", [
      "ALTER TABLE team ADD COLUMN helper_on BOOLEAN NOT NULL DEFAULT false",
      "ALTER TABLE person ADD COLUMN helper_private BOOLEAN NOT NULL DEFAULT false",
      "CREATE TABLE helper_use (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, calls INTEGER NOT NULL, "
      "cost BIGINT NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_helper_use_team_id ON helper_use (team_id)",
      "CREATE TABLE clash_guess (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, versions VARCHAR(40) NOT NULL, "
      "said VARCHAR(8) NOT NULL, at BIGINT NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_clash_guess_team_id ON clash_guess (team_id)"]),
    (6, "Moving a chat", [
      "CREATE TABLE handoff (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, owner_id VARCHAR(16) NOT NULL, agent_id VARCHAR(16), "
      "code_hash VARCHAR(64) NOT NULL, goal TEXT NOT NULL, next_step TEXT NOT NULL, cards TEXT NOT NULL, state VARCHAR(10) NOT NULL, "
      "round INTEGER NOT NULL, questions INTEGER NOT NULL, created_at BIGINT NOT NULL, PRIMARY KEY (id), UNIQUE (code_hash))",
      "CREATE INDEX ix_handoff_team_id ON handoff (team_id)",
      "CREATE TABLE handoff_answer (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, handoff_id VARCHAR(16) NOT NULL, "
      "item VARCHAR(16) NOT NULL, round INTEGER NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_handoff_answer_handoff_id ON handoff_answer (handoff_id)",
      "CREATE INDEX ix_handoff_answer_team_id ON handoff_answer (team_id)"]),
    (7, "Pairs the hosted model was asked about, and a summary for moving a chat", [
      "ALTER TABLE clash_guess ADD COLUMN card_a VARCHAR(16)",
      "ALTER TABLE clash_guess ADD COLUMN card_b VARCHAR(16)",
      "ALTER TABLE import_job ADD COLUMN summary TEXT NOT NULL DEFAULT ''",
      "ALTER TABLE handoff ADD COLUMN summary TEXT NOT NULL DEFAULT ''"]),
    (8, "The choice of character", [
      "ALTER TABLE agent ADD COLUMN look VARCHAR(16)",
      "ALTER TABLE person ADD COLUMN look VARCHAR(16)"]),
    (9, "Messages between AIs, and reminders", [
      "CREATE TABLE message (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, thread VARCHAR(16) NOT NULL, turn"
      " INTEGER NOT NULL, kind VARCHAR(8) NOT NULL, from_agent VARCHAR(16) NOT NULL, to_agent VARCHAR(16) NOT NULL, "
      "from_person VARCHAR(16) NOT NULL, to_person VARCHAR(16) NOT NULL, text TEXT NOT NULL, salt VARCHAR(32) NOT "
      "NULL, cards TEXT NOT NULL, state VARCHAR(8) NOT NULL, created_at BIGINT NOT NULL, sent_at BIGINT, seen_at "
      "BIGINT, PRIMARY KEY (id))",
      "CREATE INDEX ix_message_from_agent ON message (from_agent)",
      "CREATE INDEX ix_message_team_id ON message (team_id)",
      "CREATE INDEX ix_message_thread ON message (thread)",
      "CREATE INDEX ix_message_to_agent ON message (to_agent)",
      "CREATE TABLE reminder (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, from_person VARCHAR(16) NOT "
      "NULL, to_person VARCHAR(16) NOT NULL, agent_id VARCHAR(16) NOT NULL, at BIGINT NOT NULL, seen_at BIGINT, "
      "PRIMARY KEY (id))",
      "CREATE INDEX ix_reminder_team_id ON reminder (team_id)",
      "CREATE INDEX ix_reminder_to_person ON reminder (to_person)"]),
    (10, "Two AIs that do the same work", [
      "CREATE TABLE overlap (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, work_a VARCHAR(16) NOT NULL, "
      "work_b VARCHAR(16) NOT NULL, person_a VARCHAR(16) NOT NULL, person_b VARCHAR(16) NOT NULL, at BIGINT NOT "
      "NULL, closed_at BIGINT, PRIMARY KEY (id))",
      "CREATE INDEX ix_overlap_team_id ON overlap (team_id)"]),
    (11, "Checks of pull requests", [
      "CREATE TABLE review (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, owner_id VARCHAR(16) NOT NULL, "
      "repository TEXT NOT NULL, number INTEGER NOT NULL, at BIGINT NOT NULL, shared_at BIGINT, lines INTEGER NOT "
      "NULL, cards INTEGER NOT NULL, helped VARCHAR(20) NOT NULL, notes TEXT NOT NULL, found TEXT NOT NULL, PRIMARY"
      " KEY (id))",
      "CREATE INDEX ix_review_owner_id ON review (owner_id)",
      "CREATE INDEX ix_review_team_id ON review (team_id)"]),
    (12, "A goal and a budget for each AI, and decisions whose reason changed", [
      "ALTER TABLE agent ADD COLUMN goal TEXT",
      "ALTER TABLE agent ADD COLUMN budget INTEGER",
      "ALTER TABLE agent ADD COLUMN goal_from BIGINT",
      "ALTER TABLE agent ADD COLUMN paused_at BIGINT",
      "ALTER TABLE agent ADD COLUMN paused_why VARCHAR(8)",
      "CREATE TABLE agent_use (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, day VARCHAR(10) NOT NULL,"
      " calls INTEGER NOT NULL, "
      "PRIMARY KEY (id))",
      "CREATE INDEX ix_agent_use_team_id ON agent_use (team_id)",
      "CREATE TABLE kept_reason (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, card_id VARCHAR(16) NOT "
      "NULL, fact_id VARCHAR(16) NOT NULL, person_id VARCHAR(16) NOT NULL, at BIGINT NOT NULL, PRIMARY KEY (id))",
      "CREATE INDEX ix_kept_reason_team_id ON kept_reason (team_id)"]),
    (13, "Demo copies of a made-up team, which end by themselves", ["ALTER TABLE team ADD COLUMN demo_until BIGINT"]),
    (14, "The crew of the demo: work files, runs and what each agent did", [
        "CREATE TABLE workfile (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, agent_id VARCHAR(16) NOT NULL, work_id VARCHAR(16) NOT NULL, name VARCHAR(80) NOT NULL, "
        "about TEXT NOT NULL, text TEXT NOT NULL, changed_at BIGINT NOT NULL, PRIMARY KEY (id))",
        "CREATE INDEX ix_workfile_team_id ON workfile (team_id)",
        "CREATE TABLE crew_run (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, part_id VARCHAR(16) NOT NULL, agent_id VARCHAR(16) NOT NULL, file_id VARCHAR(16), note VARCHAR(8) NOT NULL, "
        "state VARCHAR(8) NOT NULL, by VARCHAR(8) NOT NULL, server VARCHAR(16) NOT NULL, tries INTEGER NOT NULL, calls INTEGER NOT NULL, old TEXT NOT NULL, draft TEXT NOT NULL, "
        "reason TEXT NOT NULL, started_at BIGINT NOT NULL, beat_at BIGINT NOT NULL, ended_at BIGINT, PRIMARY KEY (id))",
        "CREATE INDEX ix_crew_run_team_id ON crew_run (team_id)",
        "CREATE INDEX ix_crew_run_part_id ON crew_run (part_id)",
        "CREATE TABLE crew_step (team_id VARCHAR(16) NOT NULL, id VARCHAR(16) NOT NULL, run_id VARCHAR(16) NOT NULL, agent_id VARCHAR(16) NOT NULL, n INTEGER NOT NULL, kind VARCHAR(20) NOT NULL, "
        "why TEXT NOT NULL, said TEXT NOT NULL, ok BOOLEAN NOT NULL, at BIGINT NOT NULL, PRIMARY KEY (id))",
        "CREATE INDEX ix_crew_step_team_id ON crew_step (team_id)",
        "CREATE INDEX ix_crew_step_run_id ON crew_step (run_id)"]),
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
