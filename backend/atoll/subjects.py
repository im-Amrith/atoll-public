"""One cleaned-up key per subject, so "our database" and "Database" are the same thing.

A wrong merge is worse than a missed one, so only safe rules are here.
"""

import re
import unicodedata

FILLER = {"a", "an", "the", "our", "your", "my", "their", "this", "that", "which", "what", "choice", "decision"}
WORDS = {
    "db": "database", "databases": "database", "docs": "documentation", "doc": "documentation",
    "repo": "repository", "infra": "infrastructure", "env": "environment", "config": "configuration",
    "prod": "production", "dev": "development", "testing": "test", "app": "application",
    "organisation": "org", "organization": "org", "colour": "color", "logo": "logo",
    "signin": "login", "logon": "login", "pricing": "price", "vendor": "provider", "medical": "health",
    "k8s": "kubernetes", "vacation": "leave", "typeface": "font", "licence": "license",
    "centre": "center", "behaviour": "behavior", "maximum": "max", "minimum": "min",
    "postgresql": "postgres", "mongo": "mongodb", "js": "javascript", "ts": "typescript",
}
PHRASES = [
    (r"\b(?:sign|log) (?:in|on)\b", "login"), (r"\bsign up\b", "signup"), (r"\bdata base\b", "database"),
    (r"\bnon ?disclosure agreement\b", "nda"), (r"\bbug tracker\b", "issue tracker"),
    (r"(?:(?<=\w)\s+)(?:that )?we (?:use|chose|picked)$", ""),
    (r"^max (.+)$", r"\1 limit"),
]


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"['\u2019]s\b", "", text)
    text = re.sub(r"(?<=\d)\.(?=\d)", "\u0001", text)  # keep 1.5 apart from 15
    # Letters, marks and numbers of any script stay. So do + and #, for C++ and C#.
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" or c in "+#\u0001" else " " for c in text)
    return kept.replace("\u0001", ".").split()


def _single(word: str) -> str:
    if len(word) <= 3 or not word.isascii() or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") else word


def _clean(text: str) -> list[str]:
    words = [WORDS.get(w, WORDS.get(_single(w), _single(w))) for w in _words(text)]
    return [w for w in words if w not in FILLER]


def subject_key(subject: str) -> str:
    text = " ".join(_words(subject))
    for pattern, new in PHRASES:
        text = re.sub(pattern, new, text)
    # "price of the subscription" is "subscription price".
    halves = re.split(r"(?<=\w) (?:for|of|on|in) (?=\w)", text)
    words = [w for half in reversed(halves) for w in _clean(half)] or _words(subject)
    key = words[0] if words else subject.strip().casefold()
    for word in words[1:]:  # no spaces, so "home page" is "homepage", but numbers stay apart
        key += (" " if word[0].isdigit() or key[-1].isdigit() else "") + word
    return key


def value_key(value: str) -> str:
    """Values differ in small ways that matter, such as 1.5 and 15. So change very little."""
    text = " ".join(unicodedata.normalize("NFKC", value).casefold().split()).strip(" .!\"'")
    text = re.sub(r"^(?:use|using|we use|the) ", "", text)
    return WORDS.get(text, text) if text in ("postgresql", "mongo", "js", "ts", "k8s") else text
