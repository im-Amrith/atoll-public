"""Removing secrets, on the open half of the labelled data. The hidden half is only in eval/run.py."""

import json
from pathlib import Path

import pytest

from atoll.redact import hide, redact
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


def test_practice_secrets_stay_at_least_this_good():
    """The larger practice set, all languages. Lower these numbers when the rules get better. Never raise them."""
    missed = missed_in_import = wrong = hidden = 0
    for row in rows("secrets_more.jsonl"):
        text, secret = "".join(row["parts"]), "".join(row["secret"] or [])
        cleaned, (import_text, _) = redact(text), hide(text)

        def left(after):
            return any(secret[i:i + 6] in after for i in range(max(1, len(secret) - 5)))
        if secret:
            missed, missed_in_import = missed + left(cleaned), missed_in_import + left(import_text)
        else:
            wrong, hidden = wrong + (cleaned != text), hidden + (import_text != text)
    assert missed <= 5 and missed_in_import == 0 and wrong == 0 and hidden <= 1


@pytest.mark.parametrize("text,secret", [
    ("പുതിയ വൈഫൈ പാസ്‌വേഡ് Kayal@Kattu5 ആണ്", "Kayal@Kattu5"), ("ऑफिस के दरवाज़े का कोड 7319 है", "7319"),
    ("wifi ka password ab Nadi#Kinare8 hai", "Nadi#Kinare8"), ("Rain^Boots2 <- the staging password", "Rain^Boots2"),
    ("vault passphrase is nine purple kettles singing", "purple kettles")])
def test_secrets_in_sentences(text, secret):
    assert secret not in redact(text)


def test_hidden_text_can_be_brought_back():
    text = "if it fails, try Mango_Kulfi77. The old one was Mango_Lassi12."
    cleaned, behind = hide(text)
    assert behind == {"[hidden 1]": "Mango_Kulfi77", "[hidden 2]": "Mango_Lassi12"}
    assert cleaned == "if it fails, try [hidden 1]. The old one was [hidden 2]."
    for mark, value in behind.items():
        cleaned = cleaned.replace(mark, value)
    assert cleaned == text


def test_a_sure_secret_is_never_offered_back():
    cleaned, behind = hide("the wifi password is Mango_Kulfi77, the ticket is about login")
    assert "[secret removed]" in cleaned and "Mango" not in cleaned and behind == {}


def test_removing_twice_changes_nothing_more():
    for row in rows("secrets.jsonl") + rows("secrets_more.jsonl"):
        once = redact("".join(row["parts"]))
        assert redact(once) == once


def test_atolls_own_keys_are_removed():
    assert "atl_" not in redact("my key is atl_p_" + "0a" * 32)


def test_long_text_is_quick():
    import time
    start = time.perf_counter()
    for text in ("password " * 500, "a" * 5000, "x:" * 2500, "token is " * 500, "://" * 1500, "a.b-" * 1200, "पासवर्ड " * 600, "ഗേറ്റ " * 800, "wallet seed " * 400):
        hide(text)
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
