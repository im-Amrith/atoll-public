"""Time words, in the asker's own time zone."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from atoll import when

KOLKATA, BERLIN, NEW_YORK = "Asia/Kolkata", "Europe/Berlin", "America/New_York"


def at(text, zone=KOLKATA):
    return round(datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone)).timestamp() * 1000)


def days(question, now="2026-12-16 10:00", zone=KOLKATA):  # a Wednesday
    span = when.read(question, at(now, zone), when.zone(zone))
    if span is None:
        return None
    show = lambda x: x and datetime.fromtimestamp(x / 1000, ZoneInfo(zone)).strftime("%m-%d %H:%M")
    return show(span.start), show(span.end)


@pytest.mark.parametrize("question,start,end", [
    ("what did we decide last week?", "12-07", "12-14"), ("this week", "12-14", "12-21"), ("yesterday", "12-15", "12-16"),
    ("what changed today", "12-16", "12-17"), ("in November", "11-01", "12-01"), ("in nov 2025", "11-01", "12-01"),
    ("last month", "11-01", "12-01"), ("last 3 days", "12-13", "12-17"), ("two weeks ago", "11-30", "12-07"),
    ("on 3 November", "11-03", "11-04"), ("November 3rd", "11-03", "11-04"), ("on 2026-11-03", "11-03", "11-04"),
    ("on 03/11/2026", "11-03", "11-04"), ("since Monday", "12-14", "12-17"), ("on Friday", "12-11", "12-12"),
    ("last Wednesday", "12-09", "12-10"), ("between 1 October and 5 October", "10-01", "10-06"),
    ("from 1 October to 5 October", "10-01", "10-06"), ("early November", "11-01", "11-11"), ("end of October", "10-21", "11-01"),
    ("pichle hafte kya decide hua", "12-07", "12-14"), ("पिछले महीने क्या तय हुआ", "11-01", "12-01"),
    ("कल क्या तय हुआ", "12-15", "12-16"), ("kazhinja aazhcha enthanu theerumanichath", "12-07", "12-14"),
    ("കഴിഞ്ഞ ആഴ്ച എന്താണ് തീരുമാനിച്ചത്", "12-07", "12-14"), ("ഇന്നലെ", "12-15", "12-16"), ("नवंबर में", "11-01", "12-01"),
    ("last quarter", "07-01", "10-01"), ("the week before last", "11-30", "12-07"), ("after 10 December", "12-11", "12-17"),
    ("last weekend", "12-12", "12-14")])
def test_time_words(question, start, end):
    assert days(question) == (start + " 00:00", end + " 00:00")


def test_open_ends():
    assert days("before November") == (None, "11-01 00:00")
    assert days("until November") == (None, "12-01 00:00")


@pytest.mark.parametrize("question", ["why did we choose postgres", "may we use Stripe?", "the march to launch", "who is on call",
                                      "sun cream supplier", "is the logo final", "decision on hosting", "week numbers in the app"])
def test_ordinary_words_are_not_times(question):
    assert days(question) is None


def test_a_month_without_a_year_is_the_last_one_that_began():
    assert days("in December", "2026-01-05 09:00") == ("12-01 00:00", "01-01 00:00")
    assert days("in January", "2026-01-05 09:00") == ("01-01 00:00", "02-01 00:00")


def test_the_week_turns_at_midnight_in_the_askers_own_zone():
    # One moment: Monday 00:30 in Kolkata is still Sunday in Berlin and New York.
    moment = at("2026-12-14 00:30", KOLKATA)
    spans = {z: when.read("last week", moment, when.zone(z)) for z in (KOLKATA, BERLIN, NEW_YORK)}
    assert spans[KOLKATA].start == at("2026-12-07 00:00", KOLKATA) and spans[KOLKATA].end == at("2026-12-14 00:00", KOLKATA)
    assert spans[BERLIN].start == at("2026-11-30 00:00", BERLIN) and spans[NEW_YORK].start == at("2026-11-30 00:00", NEW_YORK)


def test_weeks_with_a_clock_change_are_not_cut_short():
    span = when.read("last week", at("2026-10-28 12:00", BERLIN), when.zone(BERLIN))
    assert (span.start, span.end) == (at("2026-10-19", BERLIN), at("2026-10-26", BERLIN))
    assert span.end - span.start == (7 * 24 + 1) * 3_600_000


def test_the_rest_of_the_question_has_no_time_words():
    assert when.read("what did we decide about hosting last week", at("2026-12-16 10:00"), when.zone(KOLKATA)).rest == \
        "what did we decide about hosting"


def test_an_unknown_zone_is_utc():
    assert when.zone("Mars/Base") is when.UTC and when.zone("../etc") is when.UTC and when.zone(None) is when.UTC
