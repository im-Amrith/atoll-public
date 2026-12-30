"""Database upgrades keep the data. The step1 folder holds a real database from step 1, as its tables and rows."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from atoll import db, upgrades
from atoll.api import create_app
from conftest import PIN, SITE, Clock, Person, World

OLD = Path(__file__).parent / "step1"


@pytest.fixture(params=["sqlite", "postgres"])
def old(request, tmp_path):
    """The address of a database made by step 1, with two people, two cards, an objection and an AI in it."""
    if request.param == "sqlite":
        url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
        raw = create_engine(url)
    else:
        url = request.getfixturevalue("postgres_schema")
        raw = create_engine(url)
        with raw.begin() as c:
            for name in inspect(c).get_table_names():
                c.execute(text(f'drop table "{name}" cascade'))
    with raw.begin() as c:
        for statement in (OLD / f"{raw.dialect.name}.sql").read_text(encoding="utf-8").split(";\n"):
            if statement.strip():
                c.execute(text(statement))
        for table, rows in json.loads((OLD / "rows.json").read_text(encoding="utf-8")).items():
            for row in rows:
                names = ", ".join(row)
                c.execute(text(f"insert into {table} ({names}) values ({', '.join(':' + n for n in row)})"), row)
    raw.dispose()
    yield url
    if request.param == "postgres":  # leave no old tables for the next test
        with create_engine(url).begin() as c:
            for name in inspect(c).get_table_names():
                c.execute(text(f'drop table "{name}" cascade'))


def rows(engine, table):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(f"select * from {table}")).mappings()]


def test_a_step_1_database_keeps_everything_and_works(old):
    engine = db.connect(old)
    before = json.loads((OLD / "rows.json").read_text(encoding="utf-8"))
    for table, kept in before.items():
        now = rows(engine, table)
        assert len(now) == len(kept), table
        for row in kept:
            assert any(all(new[k] == v for k, v in row.items()) for new in now), table
    clock = Clock()
    clock.now += 1000
    world = World.__new__(World)
    world.app = create_app(engine=engine, secret="test-only-server-secret", clock=clock)
    with TestClient(world.app):
        asha, ravi = Person(world, "Asha"), Person(world, "Ravi")
        asha.ok("/api/signin", {"key": "step 1 key of asha"})
        ravi.ok("/api/signin", {"key": "step 1 key of ravi"})
        asha.ok("/api/pin/check", {"pin": PIN})
        assert asha.get("/api/log/check").json() == {"intact": True}
        assert [c["status"] for c in asha.state()["cards"]] == ["disputed"]
        assert {c["subject"] for c in ravi.state()["cards"]} == {"Database", "Notes"}
        card = asha.state()["cards"][0]
        assert asha.act("settle", card, {"keep": True}).status_code == 200
        ravi_id = ravi.state()["me"]["id"]
        asha.ok(f"/api/people/{ravi_id}/invite")
        assert asha.get("/api/log/check").json() == {"intact": True}
    engine.dispose()


def shape(engine):
    look = inspect(engine)
    return {t: (sorted((c["name"], str(c["type"]), c["nullable"]) for c in look.get_columns(t)),
                sorted((i["name"], tuple(i["column_names"]), bool(i["unique"])) for i in look.get_indexes(t)),
                look.get_pk_constraint(t)["constrained_columns"])
            for t in look.get_table_names()}


def test_an_upgraded_database_has_the_same_tables_as_a_new_one(old, request):
    upgraded = db.connect(old)
    found = shape(upgraded)
    with upgraded.begin() as c:
        for name in inspect(c).get_table_names():
            c.execute(text(f'drop table "{name}"' + (" cascade" if c.dialect.name != "sqlite" else "")))
    upgraded.dispose()
    new = db.connect(old)
    assert shape(new) == found
    new.dispose()


def test_starting_again_runs_nothing_twice(old):
    db.connect(old).dispose()
    engine = db.connect(old)
    with db.writing(engine) as c:
        assert upgrades.run(c, db.metadata) == []
    assert [r["number"] for r in rows(engine, "atoll_upgrade")] == [n for n, _, _ in upgrades.UPGRADES]
    engine.dispose()


def test_two_servers_starting_at_once_take_turns(old):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        for engine in pool.map(lambda _: db.connect(old), range(4)):
            engine.dispose()


def test_an_upgrade_that_fails_changes_nothing(old):
    engine = db.connect(old)
    broken = [*upgrades.UPGRADES, (99, "Broken", ["ALTER TABLE card ADD COLUMN extra TEXT", "UPDATE nowhere SET x = 1"])]
    before = shape(engine), rows(engine, "atoll_upgrade")
    with pytest.raises(Exception):
        with db.writing(engine) as c:
            upgrades.run(c, db.metadata, broken)
    assert (shape(engine), rows(engine, "atoll_upgrade")) == before
    engine.dispose()


def test_an_older_atoll_refuses_a_newer_database(old):
    engine = db.connect(old)
    with engine.begin() as c:
        c.execute(text("insert into atoll_upgrade values (999, 'From the future', 1)"))
    with pytest.raises(upgrades.TooNew):
        db.connect(old)
    engine.dispose()


def test_upgrades_are_numbered_in_order():
    assert [n for n, _, _ in upgrades.UPGRADES] == list(range(1, len(upgrades.UPGRADES) + 1))
