"""Removing secrets, on the open half of the labelled data. The hidden half is only in eval/run.py."""

import json
from pathlib import Path

import pytest

from atoll.redact import redact
from atoll.subjects import subject_key, value_key

DEV = Path(__file__).resolve().parents[2] / "eval" / "data" / "dev"


def rows(name):
    return [json.loads(line) for line in (DEV / name).read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("row", rows("secrets.jsonl"), ids=lambda r: r["kind"].replace(" ", "-"))
def test_dev_secrets(row):
    text = "".join(row["parts"])
    cleaned = redact(text)
    if row["secret"]:
        secret = "".join(row["secret"])
        assert not any(secret[i:i + 6] in cleaned for i in range(max(1, len(secret) - 5)))
        assert "[secret removed]" in cleaned
    else:
        assert cleaned == text


def test_removing_twice_changes_nothing_more():
    for row in rows("secrets.jsonl"):
        once = redact("".join(row["parts"]))
        assert redact(once) == once


def test_atolls_own_keys_are_removed():
    assert "atl_" not in redact("my key is atl_p_" + "0a" * 32)


def test_long_text_is_quick():
    import time
    start = time.perf_counter()
    for text in ("password " * 500, "a" * 5000, "x:" * 2500, "token is " * 500, "://" * 1500, "a.b-" * 1200):
        redact(text)
    assert time.perf_counter() - start < 2


def test_no_dev_pair_is_merged_wrongly():
    wrong = [r for r in rows("subjects.jsonl") if not r["same"] and subject_key(r["a"]) == subject_key(r["b"])]
    assert wrong == []


@pytest.mark.parametrize("a,b,same", [
    ("our database", "Database", True), ("Sign-in page", "login page", True), ("C++", "C#", False),
    ("API v1.5", "API v15", False), ("വില", "വീല", False), ("the", "a", False), ("!!!", "???", False)])
def test_subject_pairs(a, b, same):
    assert (subject_key(a) == subject_key(b)) is same


@pytest.mark.parametrize("a,b,same", [
    ("PostgreSQL", "postgres", True), ("Use Postgres.", "Postgres", True), ("1.5", "15", False),
    ("$10", "10%", False), ("-5", "5", False)])
def test_value_pairs(a, b, same):
    assert (value_key(a) == value_key(b)) is same
