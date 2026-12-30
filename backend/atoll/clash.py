"""Do two cards disagree? Rules only, so it is quick and always gives the same answer.

"disagree"  the same subject and a different choice. Shown as a warning
"ask"       looks like a disagreement, but a person has to say. Shown as a question
""          no sign of one

It never changes a card. A person's answer always wins over these rules.
"""

import hashlib
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache

from sqlalchemy import Connection, select

from . import access, db
from .access import Viewer
from .matcher import SUGGEST, alike, close, ideas
from .subjects import _single, _words, value_key

KINDS = ("decision", "fact", "limit")

# Numbers with what they count, so that "₹1.5 lakh" is "Rs 150,000" and "one month" is not "14 days"
SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {
    "ek": 1, "do": 2, "teen": 3, "एक": 1, "दो": 2, "तीन": 3, "रोज़": 1, "രണ്ട്": 2, "മൂന്ന്": 3}
TIMES = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "crore": 1e7, "crores": 1e7, "million": 1e6, "k": 1e3, "thousand": 1e3, "hazaar": 1e3}
UNITS = {}
for name, size, words in (
        ("days", 1, "day days din dina divasam दिन ദിവസം"), ("days", 7, "week weeks hafte hafta हफ्ते ആഴ്ച"),
        ("days", 30, "month months mahina mahine महीने മാസം"), ("days", 365, "year years saal साल വർഷം"),
        ("minutes", 1, "minute minutes min mins मिनट മിനിറ്റ്"), ("minutes", 60, "hour hours hr hrs ghante घंटे മണിക്കൂർ"),
        ("minutes", 1 / 60, "second seconds sec secs"), ("bytes", 1, "mb"), ("bytes", 1000, "gb"), ("bytes", 0.001, "kb"),
        ("inr", 1, "₹ rs inr rupee rupees rupaye रुपये रुपए രൂപ"), ("usd", 1, "$ usd dollar dollars"), ("eur", 1, "€ eur euro euros"),
        ("gbp", 1, "£ gbp"), ("aed", 1, "aed dirham dirhams"), ("percent", 1, "% percent"),
        ("weight", 1, "kg kgs kilo kilos"), ("weight", 0.001, "g gram grams")):
    UNITS |= {w: (name, size) for w in words.split()}
MONTHS = "january february march april may june july august september october november december".split()
MONTH = {m: i for i, m in enumerate(MONTHS, 1)} | {m[:3]: i for i, m in enumerate(MONTHS, 1)} | {"sept": 9}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
OTHER_WORDS = {w: d for d, words in zip(DAYS, (
    "mon somvar somwar सोमवार തിങ്കൾ തിങ്കളാഴ്ച thinkalazhcha", "tue mangalvar मंगलवार ചൊവ്വ ചൊവ്വാഴ്ച chovvazhcha",
    "wed budhvar budhwar बुधवार ബുധൻ ബുധനാഴ്ച budhanazhcha budhanazhchayum", "thu guruvar गुरुवार വ്യാഴം വ്യാഴാഴ്ച vyazhazhcha",
    "fri shukravar शुक्रवार വെള്ളി വെള്ളിയാഴ്ച velliyazhcha", "sat shanivar शनिवार ശനി ശനിയാഴ്ച shaniyazhcha",
    "sun ravivar itvaar रविवार ഞായർ ഞായറാഴ്ച njayarazhcha")) for w in words.split()} | {
    "सौजन्य": "free", "സൗജന്യം": "free", "സൗജന്യമാണ്": "free", "मुफ्त": "free", "muft": "free", "purana": "old", "pazhaya": "old",
    "postgresql": "postgres", "sirf": "only", "सिर्फ": "only", "mathram": "only", "मात्र": "only", "just": "only", "नहीं": "not",
    "nahi": "not", "कोई": "", "illa": "not", "venda": "not", "वेंडा": "not", "ഇല്ല": "not", "വേണ്ട": "not", "github.com": "github"}

CLOCK = re.compile(r"(?i)(?<![\d.,:])(\d{1,2})(?:[:.](\d\d))?\s?(am|pm)\b|(?<![\d.,:])([01]?\d|2[0-3]):([0-5]\d)(?!\d)")
CLOCK_RANGE = re.compile(r"(?i)(?<![\d.,:])(\d{1,2})(?=\s?(?:to|-|–)\s?\d{1,2}(?:[:.]\d\d)?\s?(am|pm)\b)")
DATE = re.compile(r"(?i)\b(\d{1,2})(?:st|nd|rd|th)?\s(?:of\s)?(" + "|".join(sorted(MONTH, key=len, reverse=True)) + r")\b|"
                  r"\b(" + "|".join(sorted(MONTH, key=len, reverse=True)) + r")\s(\d{1,2})(?:st|nd|rd|th)?\b(?!:)")
NUMBER = re.compile(r"(?i)(₹|\$|€|£|\b(?:rs\.?|inr|aed|usd))?\s?((?<![\w.,])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|(?<![\w.,])\d{1,12}(?:\.\d{1,4})?)(st|nd|rd|th)?"
                    r"\s?-?(lakhs?|lac|crores?|million|thousand|hazaar|k\b)?\s?-?(%|[^\W\d_]+)?")

NO = re.compile(r"(?i)(?<!\w)(?:no|not|never|none|nothing|nobody|without|off|don['’]?t|cannot|can['’]?t|isn['’]?t|won['’]?t|stop(?:ped)?|closed|"
                r"until after|waits?|free|refused?|banned|illa|venda|nahi|nahin|नहीं|मना|ഇല്ല|വേണ്ട|സൗജന്യ\w*)(?!\w)")
YES = re.compile(r"(?i)(?<!\w)(?:yes|always|allowed|allow|may|can|on|offered|needed|required|must|ship|goes out|open|post|accept(?:ed)?|show|see|pays?|हाँ|हां|വേണം)(?!\w)")
LEADS_NO = re.compile(r"(?i)^\W*(?:no|not|never|none|nothing|without|कोई|नहीं)(?!\w)")
INSTEAD = re.compile(r"(?i)(?<!\w)(?:instead of|over|rather than|not|from|replaces|than)(?!\w)")
OPPOSITE = [("in", "out"), ("on", "off"), ("open", "closed"), ("before", "after"), ("with", "without"), ("public", "private"), ("manual", "automatic")]
RATE = re.compile(r"(?i)(?:\ba|\bper|\ban|\beach|\bevery|/)\s?(hour|day|week|month|quarter|year)\b|\b(hourly|daily|weekly|monthly|quarterly|yearly|annually)\b")
OFTEN = {"hourly": "hour", "daily": "day", "weekly": "week", "monthly": "month", "quarterly": "quarter", "yearly": "year", "annually": "year"}
VERSION = re.compile(r"\b\d+(?:\.\d+){2,}\b")
ONLY = re.compile(r"(?i)(?<!\w)(?:only|alone|sirf|just|mathram|nothing else|not anywhere else|every(?:thing|one)?|all|always|directly|सिर्फ|मात्र|मुझे)(?!\w)")
TOO = re.compile(r"(?i)(?<!\w)(?:too|also|as well|another|bhi|भी|once a week|sometimes)(?!\w)")
MANY = re.compile(r"(?i)\b(?:options|languages|channels|sponsors?|partners|methods|places|where we (?:sell|post|advertise))\b")
MOST = re.compile(r"(?i)(?<!\w)(?:at most|up to|under|below|less than|no more|not more|cannot (?:spend|bake|take|be)|never above|above|maximum|max|within|cap|capped|budget|capacity|only|limit)(?!\w)")
LEAST = re.compile(r"(?i)(?<!\w)(?:at least|minimum|or (?:older|more|above|up)|no less|not less|must be)(?!\w)")

# Words of one kind. If each card has its own, they may both be true: "for tests" and "for the app"
SCOPES = [set(x.split()) for x in ("""india indian uae dubai us usa uk eu europe germany singapore
thrissur kozhikode kochi mumbai delhi bangalore bengaluru chennai hyderabad pune kerala
test tests testing live production prod staging development dev local
client clients customer customers inside internal team
admin admins student students teacher teachers parents staff volunteers
sale birthday wedding payment access error
weekday weekdays weekend weekends saturday sunday monday tuesday wednesday thursday friday
android iphone ios desktop laptop
2023 2024 2025 2026 2027 2028""", ) for x in x.split("\n")]
STOP = set("""a an the our your my we us it its is are be was will to of in on at by for from with and or as that this they them their there
all every each any one use uses used using take takes taken go goes going keep keeps kept make made do does done get gets have has had
only always just new now then than so if when after before into out up set put run runs we'll can may must should
india time ist order day week month year""".split())


@lru_cache(20_000)
def amounts(text: str) -> frozenset[tuple[str, float]]:
    """Every number with its kind: ("inr", 5000), ("clock", 690), ("days", 14), ("date", 114), ("", 40)."""
    found = set()
    text = " ".join(text.replace("\u200d", "").replace("\u200c", "").split())
    text = re.sub(r"\S+", lambda m: str(SMALL.get(m[0].casefold(), m[0])) if m[0].casefold() not in ("do",) else m[0], text)
    late = [("clock", (int(m[1]) % 12 + 12 * (m[2].lower() == "pm")) * 60) for m in CLOCK_RANGE.finditer(text)]

    def clock(m) -> str:
        hour = int(m[1] or m[4])
        if m[3]:
            hour = hour % 12 + 12 * (m[3].lower() == "pm")
        found.add(("clock", hour * 60 + int(m[2] or m[5] or 0)))
        return " ; "

    def date(m) -> str:
        found.add(("date", MONTH[(m[2] or m[3]).lower()] * 100 + int(m[1] or m[4])))
        return " ; "

    if late and CLOCK.search(text):
        found.update(late[:1])
        text = CLOCK_RANGE.sub(" ; ", text, 1)
    text = DATE.sub(date, CLOCK.sub(clock, text))
    for m in NUMBER.finditer(text):
        number = float(m[2].replace(",", "")) * TIMES.get((m[4] or "").lower(), 1)
        before, after = (m[1] or "").lower().strip("."), (m[5] or "").casefold()
        kind, size = UNITS.get(before) or UNITS.get(after) or ("", 1)
        if m[3]:
            kind, size = "nth", 1
        found.add((kind, round(number * size, 4)))
    return frozenset(found)


_SOUNDS = {"क": "k", "ख": "k", "ग": "g", "घ": "g", "च": "c", "छ": "c", "ज": "j", "झ": "j", "ट": "t", "ठ": "t", "ड": "d", "ढ": "d", "ण": "n", "त": "t",
           "थ": "t", "द": "d", "ध": "d", "न": "n", "प": "p", "फ": "p", "ब": "b", "भ": "b", "म": "m", "र": "r", "ल": "l", "व": "v", "श": "s", "ष": "s",
           "स": "s", "ह": "h", "ക": "k", "ഖ": "k", "ഗ": "g", "ഘ": "g", "ച": "c", "ജ": "j", "ട": "t", "ഠ": "t", "ഡ": "d", "ണ": "n", "ത": "t", "ഥ": "t",
           "ദ": "d", "ധ": "d", "ന": "n", "പ": "p", "ഫ": "p", "ബ": "b", "ഭ": "b", "മ": "m", "ര": "r", "റ": "r", "ല": "l", "ള": "l", "വ": "v", "ശ": "s",
           "ഷ": "s", "സ": "s", "ഹ": "h", "ൺ": "n", "ൻ": "n", "ർ": "r", "ൽ": "l", "ൾ": "l", "ം": "m", "ं": "n"}
_LATIN = str.maketrans({"w": "v", "f": "p", "z": "s", "q": "k", "x": "s"})


@lru_cache(20_000)
def sound(word: str) -> str:
    """The consonants of a word, so that "व्हाट्सऐप" and "WhatsApp" are close."""
    if word.isascii():
        word = re.sub(r"(?<=\w)h|ck", lambda m: "k" if m[0] == "ck" else "", word.replace("ph", "f").replace("c", "k").translate(_LATIN))
        return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouy0-9]", "", word))
    return re.sub(r"(.)\1+", r"\1", re.sub("(?<=.)h", "", "".join(_SOUNDS.get(x, "") for x in word)))


@lru_cache(20_000)
def content(text: str) -> frozenset[str]:
    """The words that carry the choice."""
    words = (OTHER_WORDS.get(w, w) for w in _words(text))
    return frozenset(_single(w) for w in words if w and w not in STOP and not w[0].isdigit() and w not in UNITS and w not in SMALL)


def _inside(few: frozenset, many: frozenset) -> bool:
    return bool(few) and all(any(w == x or close(w, x) >= 0.7 or not (w.isascii() and x.isascii()) and len(sound(w)) > 1 and sound(w) == sound(x)
                                 for x in many) for w in few)


def _scopes(text: str) -> list[set[str]]:
    words = {OTHER_WORDS.get(w, w) for w in _words(text)}
    return [words & group for group in SCOPES]


def _apart(a, b) -> bool:
    """Each card names its own place, period or group of people, outside of its choice."""
    x, y = f"{a.subject} . {a.text}", f"{b.subject} . {b.text}"
    choice_a, choice_b = set(_words(a.value)), set(_words(b.value))
    for one, two in zip(_scopes(x), _scopes(y)):
        if (one - choice_a) and (two - choice_b) and not one & two:
            return True
    months = [{MONTH[w] for w in _words(t) if w in MONTH and (len(w) > 3 or w != "may") and w != "may"} for t in (x, y)]
    dated = [any(k == "date" for k, _ in amounts(v.value)) for v in (a, b)]
    return bool(months[0] and months[1] and not months[0] & months[1] and not any(dated))


def _limit_broken(limit, other) -> bool | None:
    """True if the other card goes past the limit, False if it stays within, None if they cannot be compared."""
    bound, given = amounts(limit.value) or amounts(limit.text), amounts(other.value) or amounts(other.text)
    words = f"{limit.value} {limit.text}"
    least = bool(LEAST.search(words)) and not re.search(r"(?i)at most|under|less than|no more", words)
    for kind, most in bound:
        for other_kind, number in given:
            if kind == other_kind:
                return number < most if least else number > most
    return None


def _short_for(few: str, many: str) -> bool:
    """AWS is Amazon Web Services."""
    letters = "".join(w[0] for w in _words(many))
    return len(letters) > 2 and "".join(_words(few)) == letters


def _rates(text: str) -> set[str]:
    return {m[1].lower() if m[1] else OFTEN[m[2].lower()] for m in RATE.finditer(text)}


def _same_choice(a, b) -> bool | None:
    """True for the same choice in other words, False for another one, None if the words do not say."""
    if value_key(a.value) == value_key(b.value) or _short_for(a.value, b.value) or _short_for(b.value, a.value):
        return True
    rates = _rates(a.value), _rates(b.value)
    if rates[0] and rates[1]:
        if rates[0] != rates[1]:
            return False
        if not content(RATE.sub(" ", a.value)) | content(RATE.sub(" ", b.value)) and not amounts(a.value) | amounts(b.value):
            return True
    versions = set(VERSION.findall(a.value)), set(VERSION.findall(b.value))
    if versions[0] and versions[1] and versions[0] != versions[1]:
        return False
    tokens = set(_words(a.value)), set(_words(b.value))
    for one, two in OPPOSITE:
        if any(one in p and two in q and two not in p and one not in q and (p - {one}) == (q - {two}) for p, q in (tokens, tokens[::-1])):
            return False
    x, y = amounts(a.value), amounts(b.value)
    no = [bool(NO.search(v.value)) for v in (a, b)]
    if no[0] != no[1] and (x == y or not x or not y) and (x or y):  # "with version 1" and "not in version 1", "free" and "₹40"
        money = {k for k, _ in x | y} & {"inr", "usd", "eur", "gbp", "aed"}
        return False if x == y or money or LEADS_NO.search((a if no[0] else b).value) else None
    kinds_x, kinds_y = {k for k, _ in x}, {k for k, _ in y}
    words_x, words_y = content(a.value), content(b.value)
    if x and y:
        if x == y:
            return True
        shared = kinds_x & kinds_y
        if any({n for k, n in x if k == s} != {n for k, n in y if k == s} for s in shared):
            in_text = amounts(a.text) | x, amounts(b.text) | y
            return True if x <= in_text[1] and y <= in_text[0] else False
        if not shared and {"clock", "date", "nth"} & (kinds_x | kinds_y):
            return None
    if bool(x) != bool(y) and {"clock", "nth"} & (kinds_x | kinds_y) and not {w for w in words_x | words_y if w in ("am", "pm")} and \
            (words_x if not x else words_y) & (set(DAYS) | {"day"}):
        return None  # a time and a weekday say different things about the same event
    if no[0] != no[1]:
        said = b if no[0] else a
        denies = a if no[0] else b
        if LEADS_NO.search(denies.value) and content(said.value) and content(said.value) == content(denies.value) - {"not", "no"}:
            return False  # "MySQL" and "not MySQL"
        if NO.search(said.text) and not YES.search(said.value):
            return True  # both say no, one of them only in its sentence
        if not content(said.value) <= content(denies.value) or YES.search(said.value) or YES.search(said.text):
            return False
    if words_x and words_y:
        only = [bool(ONLY.search(v.value)) for v in (a, b)]
        if _inside(words_x, words_y) or _inside(words_y, words_x):
            fewer = 0 if len(words_x) < len(words_y) else 1
            return not (only[fewer] and len(words_x) != len(words_y) and re.search(r"(?i)\band\b|,", (b if fewer == 0 else a).value))
        text_x, text_y = content(a.text) | words_x, content(b.text) | words_y
        if _inside(words_x, text_y) and _inside(words_y, text_x) and not INSTEAD.search(a.text) and not INSTEAD.search(b.text):
            return True
    return False


def _another_name(a, b) -> bool:
    """React and React Native: one more name after the same word can be a detail or another thing. Only a person knows."""
    few, many = sorted((a.value.split(), b.value.split()), key=len)
    return len(few) == 1 and len(many) == 2 and many[0].casefold() == few[0].casefold() and many[1][:1].isupper() and many[1].isalpha()


def _too(x) -> bool:
    """It says that this choice comes on top of others. "We also use it for receipts" does not."""
    return bool(TOO.search(x.value) or TOO.search(x.text) and content(x.value) & content(x.text))


def _several(a, b) -> bool:
    """Both can be true at once: "Hindi too", or two facts that each name one of many."""
    if MANY.search(a.subject) and MANY.search(b.subject) and not ONLY.search(f"{a.text} {b.text}"):
        return True
    if _too(a) or _too(b):
        return True
    return a.type == b.type == "fact" and not (amounts(a.value) and amounts(b.value))


def _judge(a, b, same: bool) -> str:
    if a.type not in KINDS or b.type not in KINDS or not same and not (a.value or b.value):
        return ""
    if _apart(a, b):
        return ""
    limits = [x for x in (a, b) if x.type == "limit"]
    if len(limits) == 1:
        limit, other = limits[0], b if limits[0] is a else a
        broken = _limit_broken(limit, other)
        if broken is not None:
            return ("disagree" if same else "ask") if broken else ""
    if not a.value or not b.value:
        if same:
            return ""  # one of them states no choice, so there is nothing to compare
        whole = [bool(NO.search(f"{x.value} {x.text}")) for x in (a, b)]
        return "ask" if whole[0] != whole[1] else ""
    alike_ = _same_choice(a, b)
    if alike_ and same and _another_name(a, b):
        return "ask"
    if alike_ is not False:
        return ""
    if _several(a, b):
        return "ask" if same and not (_too(a) or _too(b)) else ""
    return "disagree" if same else "ask"


class _Card(tuple):
    """Only the words that count, so that an answer can be remembered."""
    __slots__ = ()
    type = property(lambda s: s[0])
    subject = property(lambda s: s[1])
    value = property(lambda s: s[2])
    text = property(lambda s: s[3])


@lru_cache(50_000)
def _known(a: _Card, b: _Card, same: bool) -> str:
    return _judge(a, b, same)


def judge(a, b, same: bool) -> str:
    """same: they have the same subject, by name or because a person joined them."""
    x, y = sorted(_Card((r.type, r.subject, r.value, r.text)) for r in (a, b))
    return _known(x, y, same)


VAGUE = {"day", "month", "year", "week", "time", "one", "price", "team", "only", "limit", "cap"}
NEAR = 0.5  # lower than for joining subjects, because this only asks a question about two different choices


def near(a, b) -> bool:
    """Close enough in subject to be worth comparing."""
    score = alike(a.subject, b.subject)
    if score >= NEAR:
        return True
    x, y = set(ideas(a.subject)), set(ideas(b.subject))
    whole_x, whole_y = x | set(ideas(a.text)), y | set(ideas(b.text))
    if "limit" in (a.type, b.type) and whole_x & whole_y - VAGUE:
        kinds = [{k for k, _ in amounts(f"{r.value} {r.text}")} - {""} for r in (a, b)]
        if kinds[0] & kinds[1] & {"inr", "usd", "eur", "gbp", "aed", "percent", "clock", "bytes"}:
            return True
    both = len(whole_x & whole_y) / max(1, min(len(whole_x), len(whole_y)))
    limit = "limit" in (a.type, b.type)
    return both >= (0.34 if limit else 0.5) and bool((x & whole_y) or (y & whole_x))


def compare(a, b, same: bool) -> str:
    return judge(a, b, True) if same else judge(a, b, False) if near(a, b) else ""


# What people said. An answer is about two cards, and works for whoever can see both

def answers(c: Connection, team_id: str) -> dict[frozenset, object]:
    q = db.clash_answer.c
    return {frozenset((r.card_a, r.card_b)): r for r in c.execute(select(db.clash_answer).where(q.team_id == team_id).order_by(q.at, q.id))}


def pair_id(a, b) -> tuple[str, str]:
    """One name for a pair, and the versions that a guess is about."""
    a, b = sorted((a, b), key=lambda r: r.id)
    return hashlib.sha256(f"{a.id} {b.id}".encode()).hexdigest()[:16], f"{a.version} {b.version}"


def asked(c: Connection, viewer: Viewer, most: int = 5) -> list[dict]:
    """Pairs that may disagree, for a person to say. Only cards that this person can see."""
    pairs = unsure(c, viewer)
    names, said = dict(c.execute(select(db.person.c.id, db.person.c.name).where(db.person.c.team_id == viewer.team_id)).all()), guesses(c, viewer.team_id)
    guess = lambda x: said.get(pair_id(*x))
    pairs = [x for x in pairs if guess(x) != "fine"]  # the hosted model saw no disagreement
    pairs = guessed(c, viewer) + sorted(pairs, key=lambda x: guess(x) != "disagree")
    from .joins import _end
    return [{"a": _end(a, names), "b": _end(b, names)} for a, b in pairs[:most]]


def guesses(c: Connection, team_id: str) -> dict[tuple[str, str], str]:
    return {(r.id, r.versions): r.said for r in c.execute(select(db.clash_guess).where(db.clash_guess.c.team_id == team_id))}


class _Open:
    """Which pairs a person has not dealt with yet, and what the rules say about them."""

    def __init__(self, c: Connection, viewer: Viewer):
        from .joins import Joined
        self.who, self.joined, self.said = viewer.person_id, Joined(c, viewer.team_id), answers(c, viewer.team_id)
        self.links = {frozenset((x.from_id, x.to_card)) for x in c.execute(select(db.link).where(
            db.link.c.team_id == viewer.team_id, db.link.c.kind.in_(("replaces", "relies_on"))))}

    def compare(self, a, b) -> str | None:
        """None: a person said something about it already, or is asked another question first."""
        pair = frozenset((a.id, b.id))
        if pair in self.said or pair in self.links:
            return None
        same = b.subject_key in self.joined.group(self.who, a.subject_key)
        if not same and self.joined.answered(self.who, a.subject_key, b.subject_key):
            return None  # someone said that these are different subjects
        if not same and alike(a.subject, b.subject) >= SUGGEST and "limit" not in (a.type, b.type):
            return None  # "Is this the same subject?" is asked first, and answers this
        return compare(a, b, same)


def nearest(one, rows: list) -> list:
    """The other cards, the nearest first. Rare words that both use count most. Cards with nothing in common are left out."""
    about = {r.id: set(ideas(f"{r.subject} {r.text} {r.value}")) for r in [*rows, one]}
    many = Counter(w for x in about.values() for w in x)
    weigh = lambda some: sum(math.log(1 + len(about) / many[w]) for w in some)
    mine, found = weigh(about[one.id]), []
    for r in rows:
        shared = about[r.id] & about[one.id]
        if shared and r.id != one.id:
            found.append((-alike(one.subject, r.subject) - weigh(shared) / max(0.01, min(weigh(about[r.id]), mine)), r.id, r))
    return [x[2] for x in sorted(found, key=lambda x: x[:2])]


def related(c: Connection, viewer: Viewer, card_id: str, most: int = 8) -> list[tuple]:
    """The cards nearest to this one of which the rules say nothing."""
    from .record import LIVE
    k = db.card.c
    rows = c.execute(access.cards(viewer, k.status.in_(LIVE), k.type.in_(KINDS)).order_by(k.in_force.desc(), k.changed_at.desc()).limit(600)).all()
    one = next((r for r in rows if r.id == card_id), None)
    if one is None:
        return []
    left, out = _Open(c, viewer), []
    for r in nearest(one, rows):
        if len(out) == most:
            break
        if left.compare(one, r) == "":
            out.append((one, r))
    return out


def guessed(c: Connection, viewer: Viewer) -> list[tuple]:
    """Pairs of which the rules say nothing, but the hosted model saw a disagreement. Only while both cards are as they were."""
    from .record import LIVE
    g, k = db.clash_guess.c, db.card.c
    found = c.execute(select(db.clash_guess).where(g.team_id == viewer.team_id, g.said == "disagree", g.card_a.is_not(None))
                      .order_by(g.at.desc()).limit(200)).all()
    if not found:
        return []
    ids = {i for x in found for i in (x.card_a, x.card_b)}
    rows = {r.id: r for r in c.execute(access.cards(viewer, k.id.in_(ids), k.status.in_(LIVE)))}
    pairs = [(rows[x.card_a], rows[x.card_b], x.versions) for x in found if x.card_a in rows and x.card_b in rows]
    left = _Open(c, viewer)
    return [(a, b) for a, b, versions in pairs if pair_id(a, b)[1] == versions and left.compare(a, b) == ""]


def unsure(c: Connection, viewer: Viewer) -> list[tuple]:
    """Every pair that the rules would ask about, the ones that matter most first."""
    from .record import LIVE
    k = db.card.c
    rows = c.execute(access.cards(viewer, k.status.in_(LIVE), k.type.in_(KINDS))
                     .order_by(k.in_force.desc(), k.changed_at.desc()).limit(600)).all()
    left = _Open(c, viewer)
    by_word = defaultdict(list)
    for r in rows:
        for word in set(ideas(r.subject)) | set(ideas(r.text)):
            by_word[word].append(r)
    tried, found = set(), []
    for some in by_word.values():
        if len(some) > 40:
            continue  # a word that is in everything says nothing
        for i, a in enumerate(some):
            for b in some[i + 1:]:
                pair = frozenset((a.id, b.id))
                if pair in tried:
                    continue
                tried.add(pair)
                if left.compare(a, b) == "ask":
                    found.append((not (a.in_force or b.in_force), -max(a.changed_at, b.changed_at), a.id, b.id, a, b))
    found.sort(key=lambda x: x[:4])
    return [(x[4], x[5]) for x in found]
