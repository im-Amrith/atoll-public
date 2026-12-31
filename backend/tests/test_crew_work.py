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


def booked(body, top=""):
    """The script's own file for Postgres, with another way to book a room."""
    good = read("booking_api.py", True)
    start, end = good.index("    made = "), good.index("def bookings(")
    return good[:start].replace("REFUND_DAYS = 14\n", "REFUND_DAYS = 14\n" + top) + "\n".join("    " + x for x in body.split("\n")) + "\n\n\n" + good[end:]


INSERT = 'db.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s)", (room, night, guest))'
LOOK = 'if db.execute("SELECT 1 FROM bookings WHERE room = %s AND night = %s{}", (room, night)).fetchone():\n    return False\n'


@pytest.mark.parametrize("body", [
    LOOK.format(" FOR UPDATE") + INSERT + "\nreturn True",  # locks no row that is not there yet. A real model wrote this, and its Critic passed it
    LOOK.format("") + INSERT + "\nreturn True",
    INSERT + "\nreturn True",
    LOOK.format("") + INSERT + "  # the table should be UNIQUE, so ON CONFLICT (room, night) is not needed\nreturn True",
    INSERT.replace('%s)"', '%s) ON CONFLICT DO NOTHING"') + "\nreturn True",  # without a rule in the table this adds a second one
])
def test_two_people_at_the_same_moment(body):
    found = w.check_with_code("booking_api.py", read("booking_api.py"), booked(body), "MongoDB", "Postgres")
    assert len(found) == 1 and "same moment" in found[0], found


@pytest.mark.parametrize("body", [
    'db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (room + night,))\n' + LOOK.format("") + INSERT + "\nreturn True",
    "try:\n    " + INSERT + "\nexcept psycopg.errors.UniqueViolation:\n    return False\nreturn True",
    'db.execute("LOCK TABLE bookings IN EXCLUSIVE MODE")\n' + LOOK.format("") + INSERT + "\nreturn True",
    INSERT.replace('%s)"', '%s) ON CONFLICT (room, night) DO NOTHING"') + "\nreturn True",
])
def test_ways_that_are_safe(body):
    assert w.check_with_code("booking_api.py", read("booking_api.py"), booked(body), "MongoDB", "Postgres") == []


def test_a_function_that_was_not_touched_is_not_the_agents_fault():
    old = read("booking_api.py")
    assert w.check_with_code("booking_api.py", old, old.replace("REFUND_DAYS = 14", "REFUND_DAYS = 30"), "14 days", "30 days") == []


@pytest.mark.parametrize("name,was,now,what", [
    ("booking_api.py", "dbname=tideline", "dbname=bookings", "tideline"),  # a real model did this one, and the next
    ("backup_guide.md", "pg_dump -h bookings-db -d", "pg_dump -d", "bookings-db"),
    ("booking_api.py", "host=bookings-db", "host=localhost", "bookings-db"),
])
def test_the_address_must_stay(name, was, now, what):
    good = read(name, True)
    assert was in good
    found = w.check_with_code(name, read(name), good.replace(was, now), "MongoDB", "Postgres")
    assert len(found) == 1 and what in found[0], found


@pytest.mark.parametrize("name,was,now", [
    ("booking_api.py", "host=bookings-db", "host=bookings-db user=postgres"), ("backup_guide.md", "pg_dump -h", "pg_dump -U backup_user -h"), ("backup_guide.md", "pg_dump -h", "mysqldump --user=root -h")])
def test_no_invented_user(name, was, now):
    found = w.check_with_code(name, read(name), read(name, True).replace(was, now), "MongoDB", "Postgres")
    assert len(found) == 1 and "user name" in found[0], found


def test_a_user_from_the_settings_is_fine():
    new = read("booking_api.py", True).replace("import psycopg\n", "import os\nimport psycopg\n").replace("autocommit=True", 'autocommit=True, user=os.environ["DB_USER"]')
    assert w.check_with_code("booking_api.py", read("booking_api.py"), new, "MongoDB", "Postgres") == []


def test_a_heading_may_change_with_the_change_but_not_go():
    old = read("backup_guide.md")
    new = old.replace("Every night at 2:00", "Every 6 hours").replace("30 days", "60 days")
    before, now = "Every night, kept 30 days", "Every 6 hours, kept 60 days"
    assert w.check_with_code("backup_guide.md", old, new, before, now) == []
    assert "heading" in " ".join(w.check_with_code("backup_guide.md", old, new.replace("## Every 6 hours\n", ""), before, now))


def test_the_space_after_the_line_numbers_is_not_part_of_the_file():
    good = read("booking_api.py", True)
    said = {"out_of_date": [], "plan": [], "new_file": [" " + x for x in good.split("\n")], "calls": [{"tool": "edit_file", "why": "", "to": "", "text": ""}]}
    assert w.work(lambda *a: said, "A", "booking_api.py", "x", {}, [])["calls"][0]["text"] == good


def test_reworded_lines_are_not_lost_lines():
    old = read("backup_guide.md")
    before, now = "Every night, kept 30 days", "Every 6 hours, kept 60 days"
    new = old.replace("Every night at 2:00", "Every 6 hours").replace("30 days", "60 days").replace("to the date.", "to the date and time.").replace("Get a night back", "Get a copy back").replace("/today", "/current").replace("/DATE", "/DATE_TIME")
    assert w.check_with_code("backup_guide.md", old, new, before, now) == []
    for gone in ("1. Tell the desk that nobody can book for ten minutes.\n", "Call Meera. The copies stay in Frankfurt, like all our servers."):
        assert gone in new
        assert "lost" in " ".join(w.check_with_code("backup_guide.md", old, new.replace(gone, ""), before, now)), gone


def swap(name, *pairs, after=False):
    text = read(name, after)
    for a, b in pairs:
        assert a in text, a
        text = text.replace(a, b)
    return text


DUMP, LOAD = "mongodump --uri mongodb://bookings-db:27017/tideline --out /backups/today", "mongorestore --drop /backups/DATE"
STRIPE = "stripe.Refund.create(payment_intent=payment)"


@pytest.mark.parametrize("name", NAMES)
def test_code_can_check_the_scripts_own_files(name):
    assert w.cannot_check(name, read(name), read(name, True), "MongoDB", "Postgres") == ""


@pytest.mark.parametrize("name,new,before,now,what", [  # most of these are what a real model wrote in the first drill, and its Critic passed them
    ("backup_guide.md", swap("backup_guide.md", (DUMP, "cockroach-dump tideline --url postgres://bookings-db:26257/tideline"), (LOAD, "x")), "MongoDB", "CockroachDB", "command"),
    ("backup_guide.md", swap("backup_guide.md", (DUMP, "ssh bookings-db cp /data/tideline.db /backups/today"), (LOAD, "x")), "MongoDB", "SQLite", "command"),
    ("backup_guide.md", swap("backup_guide.md", (DUMP, "aws dynamodb export-table --table tideline"), (LOAD, "x")), "MongoDB", "DynamoDB", "command"),
    ("booking_api.py", read("booking_api.py", True), "MongoDB", "Supabase (hosted Postgres)", "new code"),
    ("backup_guide.md", read("backup_guide.md", True), "MongoDB", "Supabase (hosted Postgres)", "command"),
    ("booking_api.py", swap("booking_api.py", ("import stripe", "import paypal"), (STRIPE, 'paypal.refund(payment, "USD")')), "Stripe", "PayPal", "new code"),
    ("booking_api.py", swap("booking_api.py", (STRIPE, STRIPE.replace(")", ", amount=100)")), after=True), "MongoDB", "Postgres", "moves money"),
    ("booking_api.py", swap("booking_api.py", ("import psycopg\n", "import psycopg\nimport magicdb\n"), after=True), "MongoDB", "Postgres", "magicdb"),
    ("booking_api.py", swap("booking_api.py", ("REFUND_DAYS = 14", "REFUND_DAYS = 48")), "14 days", "48 hours", "REFUND_DAYS"),
    ("booking_api.py", swap("booking_api.py", ("REFUND_DAYS = 14", "REFUND_DAYS = 10")), "14 days", "10 working days", "REFUND_DAYS"),
    ("backup_guide.md", swap("backup_guide.md", ("pg_dump -h", "pg_dump --fast -h"), after=True), "MongoDB", "Postgres", "--fast"),
    ("backup_guide.md", swap("backup_guide.md", (" -Fd", ""), after=True), "MongoDB", "Postgres", "do not fit"),
])
def test_what_code_cannot_check_goes_to_a_person(name, new, before, now, what):
    assert what in w.cannot_check(name, read(name), new, before, now)


@pytest.mark.parametrize("now,value", [("30 days", 30), ("three weeks", 21), ("48 hours", 2), ("Within 21 days", 21)])
def test_a_length_of_time_is_checked_with_its_unit(now, value):
    old = read("booking_api.py")
    assert w.cannot_check("booking_api.py", old, old.replace("= 14", f"= {value}"), "14 days", now) == ""


def test_the_name_of_a_constant_is_a_promise_to_other_programs():
    old = read("booking_api.py")
    assert "REFUND_DAYS" in " ".join(w.check_with_code("booking_api.py", old, old.replace("REFUND_DAYS = 14", "REFUND_HOURS = 48").replace("return REFUND_DAYS", "return REFUND_HOURS"), "14 days", "48 hours"))


def test_who_to_write_to_stays_in_the_help():
    new = read("desk_help.md", True).replace(" If it does, move one of them, and write to Ravi.", "")
    assert "Ravi" in " ".join(w.check_with_code("desk_help.md", read("desk_help.md"), new, "MongoDB", "Postgres"))


def test_the_new_length_of_time_must_be_there():
    old = read("backup_guide.md")
    found = w.check_with_code("backup_guide.md", old, old.replace("30 days", "12 days"), "Every night, kept 30 days", "Every night, kept 12 weeks")
    assert "new length of time" in " ".join(found)
    assert w.check_with_code("backup_guide.md", old, old.replace("30 days", "twelve weeks"), "Every night, kept 30 days", "Every night, kept 12 weeks") == []


def test_the_critics_two_parts_do_not_contradict_each_other():
    def ask(rules, words, shape, tokens):
        return {"verdict": "fail", "problems": found}
    found = [{"quote": "If it does, write to Ravi.", "why": "It cannot happen any more."}]
    assert w.check_file(ask, [], [], read("desk_help.md"), read("desk_help.md", True)) == []
    found.append({"quote": "within 9 days", "why": "It was 14."})
    assert len(w.check_file(ask, [], [], read("desk_help.md"), read("desk_help.md", True))) == 1
