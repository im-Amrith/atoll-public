"""Time words in a question: "last week", "in November", "pichle hafte". Worked out in the asker's own time zone."""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

UTC = ZoneInfo("UTC")
MONTHS = [
    "january jan जनवरी ജനുവരി", "february feb फरवरी फ़रवरी ഫെബ്രുവരി", "march mar मार्च മാർച്ച്", "april apr अप्रैल ഏപ്രിൽ",
    "may मई മെയ് മേയ്", "june jun जून ജൂൺ", "july jul जुलाई ജൂലൈ", "august aug अगस्त ഓഗസ്റ്റ്",
    "september sept sep सितंबर सितम्बर സെപ്റ്റംബർ", "october oct अक्टूबर अक्तूबर ഒക്ടോബർ", "november nov नवंबर नवम्बर നവംബർ",
    "december dec दिसंबर दिसम्बर ഡിസംബർ"]
MONTH = {name: number for number, names in enumerate(MONTHS, 1) for name in names.split()}
DAYS = [
    "monday mon somvar सोमवार thinkal തിങ്കളാഴ്ച തിങ്കൾ", "tuesday tue tues mangalvar मंगलवार chovva ചൊവ്വാഴ്ച ചൊവ്വ",
    "wednesday wed budhvar बुधवार budhan ബുധനാഴ്ച ബുധൻ", "thursday thu thurs guruvar गुरुवार vyazham വ്യാഴാഴ്ച വ്യാഴം",
    "friday fri shukravar शुक्रवार velli വെള്ളിയാഴ്ച വെള്ളി", "saturday sat shanivar शनिवार shani ശനിയാഴ്ച ശനി",
    "sunday sun ravivar रविवार njayar ഞായറാഴ്ച ഞായർ"]
DAY = {name: number for number, names in enumerate(DAYS) for name in names.split()}
NUMBER = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {
    "a": 1, "an": 1, "couple of": 2, "a couple of": 2, "few": 3, "a few": 3}

_names = lambda table: "|".join(sorted(map(re.escape, table), key=len, reverse=True))
LAST = r"(?:last|past|previous|prior|pichh?le|pichh?la|pichh?li|पिछले|पिछला|पिछली|kazhinja|kazhinjha|കഴിഞ്ഞ)"
THIS = r"(?:this|current|is|इस|ee|ഈ)"
UNIT = {"day": r"days?|dino?n?|दिनों?|divasam|ദിവസം|ദിവസങ്ങൾ", "week": r"weeks?|wk|haft[ea]|हफ्ते|हफ़्ते|हफ्ता|सप्ताह|aazhcha|azhcha|aaycha|ആഴ്ചയിൽ|ആഴ്ച",
        "month": r"months?|mahin[ea]|महीने|महीना|माह|maasam|masam|മാസത്തിൽ|മാസം", "quarter": r"quarters?", "year": r"years?|saal|साल|varsham|വർഷം"}
UNITS = "|".join(f"(?P<{name}>{words})" for name, words in UNIT.items())
COUNT = rf"(?P<count>\d{{1,3}}|{_names(NUMBER)})"
EDGE, END = r"(?<![^\W_])(?<!\w)", r"(?!\w)"


@dataclass(frozen=True)
class Span:
    """From the first moment to just before the last, in milliseconds. None means open."""
    start: int | None
    end: int | None
    label: str
    rest: str  # the question without its time words


def zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name) if name else UTC
    except (KeyError, ValueError, OSError):
        return UTC


def ms(day: date, where: ZoneInfo) -> int:
    return round(datetime.combine(day, time(), where).timestamp() * 1000)


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def local_day(now: int, where: ZoneInfo) -> date:
    return datetime.fromtimestamp(now / 1000, where).date()


def _month(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    return first, date(year + month // 12, month % 12 + 1, 1)


def _shift(today: date, months: int) -> tuple[date, date]:
    count = today.year * 12 + today.month - 1 + months
    return _month(count // 12, count % 12 + 1)


def _day(year: int, month: int, day: int) -> tuple[date, date] | None:
    try:
        first = date(year, month, day)
        return first, first + timedelta(1)
    except (ValueError, OverflowError):
        return None


def _unit(match: re.Match) -> str:
    return next(name for name in UNIT if match[name])


def _many(match: re.Match) -> int:
    word = match["count"]
    return int(word) if word.isdigit() else NUMBER[word]


def _whole(today: date, unit: str, back: int) -> tuple[date, date]:
    """This week is back=0, last week is back=1."""
    if unit == "day":
        return today - timedelta(back), today - timedelta(back - 1)
    if unit == "week":
        first = monday(today) - timedelta(7 * back)
        return first, first + timedelta(7)
    if unit == "month":
        return _shift(today, -back)
    if unit == "quarter":
        first = _shift(today, -((today.month - 1) % 3) - 3 * back)[0]
        return first, _shift(first, 2)[1]
    return date(today.year - back, 1, 1), date(today.year - back + 1, 1, 1)


def _some(today: date, unit: str, count: int) -> tuple[date, date]:
    """The last 3 weeks, up to and including today."""
    if unit in ("day", "week"):
        return today - timedelta(count * (7 if unit == "week" else 1)), today + timedelta(1)
    months = count * {"month": 1, "quarter": 3, "year": 12}[unit]
    first, end = _shift(today, -months)
    return min(date(first.year, first.month, 1) + timedelta(today.day - 1), end), today + timedelta(1)


def _ago(today: date, unit: str, count: int) -> tuple[date, date]:
    return _whole(today, unit, count)


def _named_month(m: re.Match, today: date) -> tuple[date, date]:
    month = MONTH[m["month_name"]]
    year = int(m["year_of"]) if m["year_of"] else today.year - (month > today.month)
    if m["last_one"] and not m["year_of"] and month == today.month:
        year -= 1
    first, end = _month(year, month)
    part = m["part"] or ""
    if part.startswith(("early", "beginning", "start")):
        return first, first + timedelta(10)
    if part.startswith("mid"):
        return first + timedelta(10), first + timedelta(20)
    if part.startswith(("late", "end")):
        return first + timedelta(20), end
    return first, end


def _date(m: re.Match, today: date) -> tuple[date, date] | None:
    month, day = MONTH[m["m"]], int(m["d"])
    if m["y"]:
        return _day(int(m["y"]), month, day)
    # The last time that day was there. 29 February can be up to 8 years ago.
    return next((x for back in range(9) if (x := _day(today.year - back, month, day)) and x[0] <= today), None)


def _weekday(m: re.Match, today: date) -> tuple[date, date]:
    back = (today.weekday() - DAY[m["day_name"]]) % 7
    if back == 0 and m["before"]:
        back = 7
    return today - timedelta(back), today - timedelta(back - 1)


# Each: its words, and the days it means. The first that fits wins, so the exact ones come first.
ATOMS = [(re.compile(EDGE + "(?:" + pattern + ")" + END), work) for pattern, work in [
    (r"(?P<y>\d{4})-(?P<m>\d\d?)-(?P<d>\d\d?)", lambda m, t: _day(int(m["y"]), min(int(m["m"]), 12) or 1, int(m["d"]))),
    (r"(?P<d>\d\d?)[/.](?P<m>\d\d?)[/.](?P<y>\d{4})", lambda m, t: _day(int(m["y"]), min(int(m["m"]), 12) or 1, int(m["d"]))),
    (rf"(?P<d>\d\d?)(?:st|nd|rd|th)?(?: of)? (?P<m>{_names(MONTH)})\.?(?:,? (?P<y>20\d\d))?", _date),
    (rf"(?P<m>{_names(MONTH)})\.? (?P<d>\d\d?)(?:st|nd|rd|th)?(?!\d)(?:,? (?P<y>20\d\d))?", _date),
    (r"day before yesterday|parso+n?|परसों|minnanjannu|മിനിഞ്ഞാന്ന്", lambda m, t: _whole(t, "day", 2)),
    (r"yesterday|kal|कल|innale|ഇന്നലെ", lambda m, t: _whole(t, "day", 1)),
    (r"today|tonight|this morning|aaj|आज|innu|ഇന്ന്", lambda m, t: _whole(t, "day", 0)),
    (rf"(?:the )?(?:{LAST}) {COUNT} (?:{UNITS})", lambda m, t: _some(t, _unit(m), _many(m))),
    (rf"{COUNT} (?:{UNITS}) (?:ago|back|pehle|पहले|munp|munpu|മുമ്പ്)", lambda m, t: _ago(t, _unit(m), _many(m))),
    (rf"(?:the )?week before last", lambda m, t: _whole(t, "week", 2)),
    (rf"(?:the )?{LAST} weekend", lambda m, t: (monday(t) - timedelta(2), monday(t))),
    (rf"(?:the )?kal weekend|(?:over )?the weekend",
     lambda m, t: (monday(t) - timedelta(2), monday(t)) if t.weekday() < 5 else (monday(t) + timedelta(5), monday(t) + timedelta(7))),
    (rf"(?:the )?{LAST} (?:{UNITS})", lambda m, t: _whole(t, _unit(m), 1)),
    (rf"{THIS} (?:{UNITS})", lambda m, t: _whole(t, _unit(m), 0)),
    (rf"(?:(?P<part>early|beginning of|start of|mid|middle of|late|end of)[ -])?(?P<last_one>{LAST} )?(?P<month_name>{_names(MONTH)})"
     r"(?: ke mahine| month|(?: of)? (?P<year_of>20\d\d))?(?: mein| me| में|-il| il)?", _named_month),
    (rf"(?P<before>{LAST} )?(?P<day_name>{_names(DAY)})", _weekday),
    (r"in (?P<only>20\d\d)", lambda m, t: (date(int(m["only"]), 1, 1), date(int(m["only"]) + 1, 1, 1))),
]]
# Short names that are ordinary words too. They count only after a word such as "in" or "on".
SHY = {"may", "mar", "march", "sun", "sat", "mon", "wed", "dec", "jan", "thinkal", "velli", "shani", "is", "kal"}
BEFORE = re.compile(r"(?:^|\s)(in|on|since|after|before|until|till|by|from|during|of|between|and|to|upto|se)\s*(?:the\s+)?$")
AFTER = re.compile(r"^\s*(se pehle|से पहले|se|से|ke baad|के बाद|tak|तक|muthal|മുതൽ)(?!\w)")
ENGLISH = "%d %b %Y"


def _find(text: str, today: date):
    best = None
    for order, (pattern, work) in enumerate(ATOMS):
        for m in pattern.finditer(text):
            before = BEFORE.search(text[:m.start()])
            if m[0] in SHY and not before and not (m[0] == "kal"):
                continue
            days = work(m, today)
            if days and (best is None or (m.start(), order) < best[0] and not (best[1] <= m.start() < best[2])
                         or m.start() <= best[1] and m.end() - m.start() > best[2] - best[1]):
                best = ((m.start(), order), m.start(), m.end(), days, before)
    return best


def _label(start: date | None, end: date | None) -> str:
    last = end - timedelta(1) if end else None
    show = lambda d: f"{d.day} {d.strftime('%b %Y')}"
    if start and last:
        return show(start) if start == last else f"{show(start)} to {show(last)}"
    return f"since {show(start)}" if start else f"before {show(end)}" if end else ""


def read(question: str, now: int, where: ZoneInfo) -> Span | None:
    """The time a question asks about, or None."""
    text, today = " ".join(question.casefold().split()), local_day(now, where)
    found = _find(text, today)
    if found is None:
        return None
    _, begin, stop, (start, end), before = found
    word = before[1] if before else ""
    after = AFTER.match(text[stop:])
    if after:
        stop += after.end()
        word = {"se pehle": "before", "से पहले": "before", "se": "since", "से": "since", "muthal": "since", "മുതൽ": "since",
                "ke baad": "after", "के बाद": "after", "tak": "until", "तक": "until"}[after[1]]
    if word in ("from", "between"):
        gap = re.match(r"\s*(?:to|and|till|until|-)\s+", text[stop:])
        second = _find(text[stop + gap.end():], today) if gap else None
        if second and second[1] == 0:
            if start > second[3][0]:  # "from november to january", or "between monday and friday" on a Wednesday
                earlier = _find(text, second[3][0])
                if earlier and earlier[1] == begin and earlier[3][0] <= second[3][0]:
                    start, end = earlier[3]
            stop += gap.end() + second[2]
            start, end = min(start, second[3][0]), max(end, second[3][1])
        elif word == "from":
            word = "since"
    if word == "since":
        end = today + timedelta(1)
    elif word == "after":
        start, end = end, max(today + timedelta(1), end)
    elif word == "before":
        start, end = None, start
    elif word in ("until", "till", "by", "upto"):
        start = None
    rest = (text[:before.start() if before else begin] + " " + text[stop:]).strip()
    return Span(ms(start, where) if start else None, ms(end, where) if end else None, _label(start, end), rest)
