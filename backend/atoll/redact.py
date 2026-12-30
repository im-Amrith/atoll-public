"""Removes secrets from text before it is saved. Plain rules, no model.

It cannot catch everything. eval/run.py measures what it misses and what it removes wrongly.
"""

import itertools
import math
import re
from collections import Counter

from . import spoken

GONE = "[secret removed]"
HIDDEN = "[hidden {}]"
MARK = re.compile(r"\[secret removed\]|\[hidden \d{1,6}\]")

# Shapes that are a key wherever they appear.
SHAPES = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
    r"\batl_[a-z]_[0-9a-f]{16,}",
    r"\bsk-[A-Za-z0-9_-]{16,}",
    r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{10,}",
    r"\bwhsec_[A-Za-z0-9+/=]{16,}",
    r"\bgh[a-z]_[A-Za-z0-9]{20,}",
    r"\bgithub_pat_[A-Za-z0-9_]{20,}",
    r"\bgl[a-z]{2,5}-[A-Za-z0-9_.-]{16,}",
    r"\bxox[a-z]-[A-Za-z0-9-]{10,}",
    r"\bxapp-[A-Za-z0-9-]{10,}",
    r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b",
    r"\bAIza[A-Za-z0-9_-]{30,}",
    r"\bya29\.[A-Za-z0-9_-]{20,}",
    r"\bGOCSPX-[A-Za-z0-9_-]{20,}",
    r"\bnpm_[A-Za-z0-9]{30,}",
    r"\bhf_[A-Za-z0-9]{20,}",
    r"\bpypi-[A-Za-z0-9_-]{30,}",
    r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}",
    r"\b(?:AC|SK)[0-9a-f]{32}\b",
    r"\b(?:dop|doo|dor)_v1_[0-9a-f]{40,}",
    r"\b(?:shpat|shpss|shpca|shppa)_[0-9a-fA-F]{32}\b",
    r"\brzp_(?:live|test)_[A-Za-z0-9]{10,}",
    r"\b(?:dckr_pat|lin_api|secret|ntn|figd|sbp|nvapi|gsk|r8|pplx|vercel|dapi|phc|rnd)[_-][A-Za-z0-9_-]{24,}",
    r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}",
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?",
    r"\bAGE-SECRET-KEY-1[A-Z0-9]{20,}",
    r"\bkey-[0-9a-f]{32}\b",
    r"\b[0-9a-f]{32}-us\d{1,2}\b",
    r"\b[MNO][A-Za-z0-9_-]{23,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}",
    r"\bdp\.(?:pt|st|ct|sa)\.[A-Za-z0-9_.-]{30,}",
    r"\b[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_-]{40,}",
    r"\bAAAA[A-Za-z0-9_-]{7}:APA91b[A-Za-z0-9_-]{60,}",
    r"\b(?=[A-Z2-7 ]{0,60}[2-7])[A-Z2-7]{4}(?: [A-Z2-7]{4}){3,15}\b",  # the seed of an authenticator app
]

# Shapes where only one part is the secret. That part is group "s".
PARTS = [
    r"(?:hooks\.zapier\.com/hooks/catch/\d+|webhook\.office\.com/webhookb2)/(?P<s>[A-Za-z0-9@/_-]{6,})",
    r"(?:hooks\.slack\.com/(?:services|workflows)|discord(?:app)?\.com/api/webhooks)/(?P<s>[A-Za-z0-9_/-]{16,})",
    r"\b[a-z][a-z0-9+.-]{0,20}://[^\s:/@'\"]{0,100}:(?P<s>[^\s'\"]{1,200}?)@(?=[\w.\[-]+(?:[:/?\s'\",)]|$))",
    r"\bhttps?://(?P<s>[A-Za-z0-9_-]{16,})@",
    r"\b(?:Bearer|Basic)\s+(?P<s>(?=\S{1,200}[A-Z0-9=])[A-Za-z0-9._~+/=-]{8,})",
    r"[?&](?:sig|signature|token|key|api_?key|access_token|code|secret|password)=(?P<s>[^&\s'\"]{6,})",
    r"\bmysql\w{0,10}\b[^\n]{0,200}?\s-p(?P<s>[^\s$]\S*)",
    r"\s(?:-u|--user)\s+['\"]?[\w.@-]+:(?P<s>[^\s'\"]+)",
    r"\bsshpass\s+-p\s*['\"]?(?P<s>[^\s'\"]+)",
    r"\bssh\s+[\w.-]{1,60}@[\w.-]{1,100}[^\n]{0,20}?\((?P<s>[^\s()]{5,80})\)",
    r"(?i)(?:key|name)=[\"'][\w.-]{0,40}(?:pass(?:word|wd)?|pwd|secret|token|key)[\"']\s+value=[\"'](?P<s>[^\"'\n]{4,200})[\"']",
    r"(?i)<[\w.:-]{0,40}(?:pass(?:word|wd)?|pwd|secret|token|key)>(?P<s>[^<\n]{4,200})<",
    r"(?i)(?:pass(?:word|wd)?|pwd|smtp|app password)\b[^\n]{0,40}?[=:\s](?P<s>[a-z0-9]{4}(?: [a-z0-9]{4}){3})(?![\w ])",
    r"(?i)\b(?:recovery|backup|2fa|scratch)\b[^\n]{0,60}?(?P<s>(?<![\w-])(?=[0-9a-z]{0,8}\d|[0-9a-z]{4,8}-[0-9a-z]{0,8}\d)"
    r"[0-9a-z]{4,8}[- ][0-9a-z]{0,7}\d[0-9a-z]{0,7}(?:,? +[0-9a-z]{0,7}\d[0-9a-z]{0,7}[- ][0-9a-z]{4,8}){0,15})(?![\w-])",
]

NAME = r"(?:pass(?:word|wd|code|phrase|wort)?|pwd|secret|token|api[ _-]?key|(?:access|private|secret|auth|" \
       r"encryption|signing|license|master|service|account|deploy|server)[ _-]?key|credentials?)"
VALUE = r"(?:\"(?P<a>[^\"\n]+)\"|'(?P<b>[^'\n]+)'|`(?P<c>[^`\n]+)`|(?P<d>[^\s\"'`,;]+))"

# NAME = value, "name": "value", --name value
ASSIGNED = re.compile(rf"(?i)[\w.-]{{0,40}}{NAME}[\"']?\]?\s*(?:=>|:=|=|:)\s*(?:[bru]{{1,2}}(?=[\"']))?{VALUE}")
FLAG = re.compile(rf"(?i)--[\w-]{{0,40}}{NAME}(?:\s+|=){VALUE}")
COOKIE = re.compile(r"(?i)\b[\w.-]{0,40}(?:session|sess|sid|cookie|auth|jwt|csrf)[\w.-]{0,40}=(?P<d>[^\s;,'\"]{16,})")

# "the password for staging is sunshine9"
SAID = re.compile(rf"(?i)\b(?P<n>pass(?:word|code|phrase|wd)?|pwd|pin|otp)\b(?P<m>[^.\n]{{0,60}}?)"
                  rf"(?:\b(?:is|was|to|as|be|now|hai|aanu|aan)\b|[:=-])\s*{VALUE}")
# The same, but looks past an ordinary word: "the password was changed, it is Foo1!"
SAID_MIXED = re.compile(r"(?i)\b(?P<n>pass(?:word|code|phrase|wd)?|pwd)\b(?P<m>[^\n]{0,60}?)"
                        r"\b(?:is|to|as|now)\s+(?P<d>(?=\S{0,200}[\d@!#$%^&*])[^\s\"'`,;]{5,})")
NEXT = re.compile(rf"(?i)\b(?:password|passcode|passphrase|passwd|pwd|pass)\s+{VALUE}")
LONG = re.compile(rf"(?i)\b(?:token|secret|key|credential|cookie)s?\b[^\n]{{0,60}}?[\s:='\"]"
                  r"(?P<d>(?=\S{0,200}\d)(?=\S{0,200}[A-Za-z])[A-Za-z0-9+/_=.~-]{16,})")
CODE_AFTER = re.compile(r"(?i)\b(?:otp|one[- ]time (?:pass)?(?:code|word|pin)|verification code|security code|"
                        r"2fa code|login code|passcode|pin)\b(?!\s?-?code)[^\d\n]{0,30}(?<!\w)(?P<s>\d{4,8})\b")
CODE_BEFORE = re.compile(r"(?i)\b(?P<s>\d{4,8})\b(?=[^\d\n]{0,25}\b(?:otp|verification code|security code|"
                         r"2fa code|login code|passcode)\b)")
GROUPS = re.compile(r"(?i)\b(?:code|token|key|secret|licen[cs]e)\b[^\n]{0,30}?"
                    r"(?P<s>\b(?=[A-Z0-9-]{0,100}\d)[A-Z0-9]{4,}(?:-[A-Z0-9]{4,}){2,})\b")
WEAK = re.compile(r"(?i)\b(?:changeme|letmein|hunter2|qwerty\d+|admin@?123\d*|pass(?:word)?@?123\d*|"
                  r"p@ssw[o0]rd\d*|welcome@?123\d*)(?![\w@-])")

RUN = re.compile(r"(?<![\w+/=:-])[A-Za-z0-9+/_=-]{24,}(?![\w+/=-])")
HASH = re.compile(r"(?i)sha\d{1,3}[-:]|integrity|digest")
PUBLIC = re.compile(r"(?i)ssh-(?:ed25519|rsa|dss)\s+$|ecdsa-\S+\s+$|BEGIN (?:\w+ )?PUBLIC KEY-----\s*$|https?://\S*$")
HEX = re.compile(r"(?i)(?<![\w./:@-])[0-9a-f]{32,128}(?![\w-])")
NOT_A_KEY = re.compile(r"(?i)sha|md5|hash|digest|checksum|commit|etag|integrity|revision|\brev\b|\bid\b|കമ്മിറ്റ്|कमिट|_id")
KEY_WORD = re.compile(r"(?i)\bkeys?\b|\btokens?\b|\bsecrets?\b|\buse\b|कुंजी|\bकी\b|കീ(?!\w)|ടോക്കൺ|टोकन")
UUID = re.compile(r"(?i)^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
PLACEHOLDER = re.compile(
    r"(?i)^(?:\[secret|<|(?-i:\$(?:[A-Z_]{3,}|env|[({]))|%|\{\{?|\*+$|x{3,}|\.{3}|your(?:[-_ .]|[a-z]*$)|(?-i:my[_-][a-z_-]*$)|example|placeholder|redacted|process\.env|"
    r"change[-_ ]?(?:me|this)[-_ ]|os\.|env[.(]|secrets\.|vault(?:[.:/(]|$)|config\.|settings\.|self\.|this\.)")
ORDINARY = set("""
a an and any are as at be been being but by can cannot changed common correct default different empty encrypted
expired field for from generated given gone good hashed hidden here how in incorrect invalid is it its
just known like live long longer lost mandatory masked missing must necessary needed never new no none not now null
okay old on only optional or our out plain protected ready rejected required reset right rotated safe same saved
secure see sent set shared short shown some still stored strong string str text that the their there they this to
too true false undefined unique unchanged unknown unused used valid visible wrong weak what when where which while
who why will with without working yes you your ask ping contact dm tbd pending talk check follows below above attached
visit click try again rakha hai simple random temporary leaked easy hard hardcoded basic public ours theirs
button screen page box blank bool int boolean number bytes object managed based authentication
login refresh reuse storage policy manager management rotation field_name input prompt prompts strength hash hashing
""".split())


def _value(match: re.Match) -> tuple[str, str]:
    """The matched value and the group it came from. Drops punctuation that ends a sentence."""
    group = next(g for g in "abcd" if g in match.re.groupindex and match[g] is not None)
    value = match[group]
    return (value.rstrip(".,;:)]}>\\") if group == "d" else value), group


def _mixed(value: str) -> bool:
    """Does it look typed as a password or made by a machine, not like a word?"""
    return bool(re.search(r"\d", value) and re.search(r"[^\W\d_]", value)) or \
        bool(re.search(r"\w[@!#$%^&*?+]", value))


def _filler(value: str) -> bool:
    """PASSWORD in USER:PASSWORD@HOST, or sk_test_xxxxxxxx."""
    return value in ("USER", "USERNAME", "PASSWORD", "PASS", "PWD", "SECRET", "TOKEN", "KEY", "HOST") or \
        len(value) >= 8 and len(set(value[-8:])) == 1


def _name_in_code(value: str) -> bool:
    """SecretKeyFactoryBeanV3Impl: words joined together, with hardly any digits."""
    words = re.findall(r"[A-Z]?[a-z]{2,}", value)
    return sum(map(len, words)) >= 0.8 * len(value) and sum(map(len, words)) >= 4.5 * len(words)


def _random(value: str) -> bool:
    if len(value) < 24 or not all(re.search(p, value) for p in ("[a-z]", "[A-Z]", r"\d")):
        return False
    kind = ["a" if c.islower() else "A" if c.isupper() else "1" if c.isdigit() else "-" for c in value]
    changes = sum(x != y for x, y in zip(kind, kind[1:])) / (len(value) - 1)
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in Counter(value).values())
    return changes >= 0.4 and entropy >= 3.8


def redact(text: str) -> str:
    """Removes secrets. What is left is read again, because one secret can hide the next."""
    for _ in range(4):
        cleaned = _once(text)
        if cleaned == text:
            break
        text = cleaned
    return text


def _once(text: str) -> str:
    for shape in SHAPES:
        text = re.sub(shape, lambda m: m[0] if _filler(m[0]) else GONE, text, flags=re.S)

    def cut(match: re.Match, value: str, group: str) -> str:
        start = match.start(group) - match.start()
        whole = match[0]
        return whole[:start] + GONE + whole[start + len(value):]

    def part(match: re.Match) -> str:
        return match[0] if PLACEHOLDER.match(match["s"]) or _filler(match["s"]) else cut(match, match["s"], "s")

    def assigned(match: re.Match) -> str:
        value, group = _value(match)
        if PLACEHOLDER.match(value) or _filler(value) or value.lower() in ORDINARY or len(value) < 3 or value.isupper() and "_" in value:
            return match[0]
        return cut(match, value, group)

    def said(match: re.Match) -> str:
        value, group = _value(match)
        if PLACEHOLDER.match(value) or value.lower() in ORDINARY or len(value) < 4:
            return match[0]
        if value.isdigit() and spoken.ordinary_number(match.string, match.start(group), match.start(group) + len(value)) \
                or re.match(r"\s?-?code", match["m"], re.I) and match["n"].lower() == "pin":
            return match[0]
        if match["n"].lower() in ("pin", "otp") and not value.isdigit() or match["m"].startswith("@"):
            return match[0]
        if re.fullmatch("[A-Z][a-z]+", value) and re.search(r"\bto\s+$", match.string[:match.start(group)]):
            return match[0]  # "send the password to Lakshmikanth"
        # A plain word counts only straight after "password is", at the end of a phrase.
        rest = match.string[match.end():]
        plain_word = not match["m"].strip() and re.match(r"\s*(?:$|[,.;)\n]|for\b|on\b)", rest) and not spoken.ordinary_word(value)
        return cut(match, value, group) if _mixed(value) or value.isdigit() or plain_word else match[0]

    def following(match: re.Match) -> str:
        value, group = _value(match)
        ok = _mixed(value) and len(value) >= 6 and not PLACEHOLDER.match(value)
        return cut(match, value, group) if ok else match[0]

    def long(match: re.Match) -> str:
        value, group = _value(match)
        if value.startswith("pk_") or PUBLIC.search(match.string[max(0, match.start(group) - 60):match.start(group)]):
            return match[0]
        ok = re.fullmatch(r"[A-Za-z0-9+/_=.~-]{16,}", value) and re.search(r"\d", value) \
            and re.search("[A-Za-z]", value) and not UUID.match(value) and not value.isupper() \
            and (re.fullmatch("[0-9a-f]{32,}", value) or _random(value + "aA1" if len(value) >= 24 else value * 2))
        return cut(match, value, group) if ok and "commit" not in match[0].lower() else match[0]

    def run(match: re.Match) -> str:
        before = match.string[max(0, match.start() - 24):match.start()] + match[0][:8]
        public = PUBLIC.search(match.string[max(0, match.start() - 60):match.start()]) or match[0].startswith("pk_")
        return match[0] if HASH.search(before) or public or _name_in_code(match[0]) or not _random(match[0]) else GONE

    text = _replace(text, spoken.phrases(text), lambda _: GONE)
    for pattern in PARTS:
        text = re.sub(pattern, part, text)
    text = ASSIGNED.sub(assigned, text)
    text = FLAG.sub(assigned, text)
    text = COOKIE.sub(lambda m: assigned(m) if re.search(r"\d", m["d"]) else m[0], text)
    text = SAID.sub(said, text)
    text = SAID_MIXED.sub(following, text)
    text = NEXT.sub(following, text)
    text = LONG.sub(long, text)
    text = GROUPS.sub(part, text)
    for pattern in (CODE_AFTER, CODE_BEFORE):
        text = pattern.sub(lambda m: m[0] if spoken.ordinary_number(m.string, *m.span("s")) else part(m), text)
    text = WEAK.sub(GONE, text)
    text = RUN.sub(run, text)
    if KEY_WORD.search(text) and not NOT_A_KEY.search(text):
        text = HEX.sub(GONE, text)
    return _replace(text, spoken.find(_blank(text))[0], lambda _: GONE)


def _blank(text: str) -> str:
    """Old marks become spaces of the same length, so they are not read as words."""
    return MARK.sub(lambda m: " " * len(m[0]), text)


def _replace(text: str, places: list[tuple[int, int]], put) -> str:
    """Puts a mark at each place, from left to right. Places that touch become one, and old marks stay."""
    kept = [m.span() for m in MARK.finditer(text)]
    joined: list[list[int]] = []
    for start, end in sorted(p for p in places if not any(p[0] < e and s < p[1] for s, e in kept)):
        if joined and start <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], end)
        else:
            joined.append([start, end])
    out, last = [], 0
    for start, end in joined:
        out += [text[last:start], put(text[start:end])]
        last = end
    return "".join(out) + text[last:]


def hide(text: str) -> tuple[str, dict[str, str]]:
    """For imports, where a person reviews every card. Removes secrets, and also hides what only might be one.

    Returns the text with marks such as [hidden 1], and what is behind each mark, so the person can bring it back.
    A mark that was in the text already keeps its meaning: its number is not used again.
    """
    text, hidden = redact(text), {}
    numbers = (n for n in itertools.count(1) if HIDDEN.format(n) not in text)

    def put(value: str) -> str:
        mark = HIDDEN.format(next(numbers))
        hidden[mark] = value
        return mark

    places = spoken.find(_blank(text))[1]
    if not NOT_A_KEY.search(text):
        places += [m.span() for m in HEX.finditer(text)]
    return _replace(text, places, put), hidden
