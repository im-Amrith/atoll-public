"""The Critic's plain code, without a database or a model."""

import ast

import pytest

from atoll import crew_work as w, hosted
from atoll.crew import FILES

NAMES = ("booking_api.py", "backup_guide.md", "desk_help.md")


def read(name, after=False):
    return ((FILES / "after") if after else FILES).joinpath(name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_the_scripts_own_files_pass_and_the_old_ones_do_not(name):
    assert w.check_with_code(name, read(name), read(name, True), "MongoDB", "Postgres") == []
    assert "still there" in w.check_with_code(name, read(name), read(name), "MongoDB", "Postgres")[0]


@pytest.mark.parametrize("name", NAMES)
def test_one_forgotten_place_is_enough(name):
    good, old = read(name, True), read(name).split("\n")
    for line in old:
        if "ongo" in line:
            assert w.check_with_code(name, read(name), good + line + "\n", "MongoDB", "Postgres"), line


def test_what_the_critic_refuses():
    old, good = read("booking_api.py"), read("booking_api.py", True)
    check = lambda new: " ".join(w.check_with_code("booking_api.py", old, new, "MongoDB", "Postgres"))
    assert "not valid Python" in check(good.replace("def book(", "def book("[:-1]))
    assert "gone or changed" in check(good.replace("def cancel(booking_id: str, payment: str)", "def cancel(booking_id: str)").replace("payment_intent=payment", "payment_intent=''"))
    assert "never defined" in check(good.replace("import stripe\n", ""))
    assert "password" in check(good.replace("host=bookings-db", "postgresql://user:Zq8vN3xLpw7K@bookings-db/x host=bookings-db"))
    assert check("") and check("x = 1\n") and check(good * 3)
    old, good = read("desk_help.md"), read("desk_help.md", True)
    check = lambda new: " ".join(w.check_with_code("desk_help.md", old, new, "MongoDB", "Postgres"))
    assert "heading" in check(good.replace("**How does a guest sign in?**\n", ""))
    assert "appears nowhere" in check(good.replace("Postgres", "the database"))


@pytest.mark.parametrize("before, now, stale, fine", [
    ("14 days", "30 days", ["REFUND_DAYS = 14", "within 14 days", "a 14-day wait"], ["REFUND_DAYS = 30", "114 days", "14 rooms", "30 days"]),
    ("Every night, kept 30 days", "Every night, kept 90 days", ["older than 30 days"], ["older than 90 days", "Every night at 2:00", "30 rooms"]),
    ("Stripe", "Adyen", ["import stripe", "through Stripe."], ["through Adyen"]),
    ("A link by email", "A code by email", ["With a link that we send"], ["With a code by email"]),
    ("MongoDB", "Postgres", ["mongodump", "pymongo", "MongoClient"], ["Postgres", "among friends"]),
    ("7 days", "7 weeks", ["within 7 days"], ["within 7 weeks"])])
def test_traces_of_the_old_choice(before, now, stale, fine):
    found = w.marks(before, now)
    for x in stale:
        assert any(m.search(x) for m in found), x
    for x in fine:
        assert not any(m.search(x) for m in found), x


def test_answers_with_another_shape_are_refused():
    good = {"out_of_date": [{"line": 2, "why": "old"}, {"line": 99, "why": "no such line"}], "plan": ["Write"], "new_file": ["a", "b"], "calls": [{"tool": "edit_file", "why": "x", "to": "", "text": ""}]}
    said = w.work(lambda *_: good, "A", "f.md", "one\ntwo", {}, [])
    assert said["calls"][0]["text"] == "a\nb\n" and [x["line"] for x in said["out_of_date"]] == [2]
    for bad in ({}, good | {"calls": []}, good | {"calls": [{"tool": "delete_all", "why": "", "to": "", "text": ""}]}, good | {"new_file": [1]}, good | {"new_file": []}, good | {"calls": "x"}, good | {"plan": None}):
        with pytest.raises(hosted.Failed):
            w.work(lambda *_: dict(bad), "A", "f.md", "one\ntwo", {}, [])
    for bad in ({}, {"verdict": "maybe", "problems": []}, {"verdict": "fail"}):
        with pytest.raises(hosted.Failed):
            w.check_file(lambda *_: bad, [], [], "", "")
    assert w.check_file(lambda *_: {"verdict": "fail", "problems": []}, [], [], "", "")  # no reason is still a no


def test_the_files_of_the_story_are_real():
    ast.parse(read("booking_api.py")), ast.parse(read("booking_api.py", True))
