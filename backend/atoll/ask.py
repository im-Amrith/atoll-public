"""Answers "what did we decide?" from the cards. Code finds the cards and writes the answer from their own fields,
so nothing in an answer can be made up. It says how sure it is, and says so when nothing is recorded."""

import math
import re
import time
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select

from . import access, db, helper, hosted, models, record, when
from .access import Viewer
from .joins import Joined
from .matcher import GENERIC, close, ideas
from .subjects import _words

MOST = 50
SENT = 20  # cards that the hosted model may choose from in a large team
ALL = 100  # with so many cards or fewer, it gets all that this person may see. In 13 of 15 misses the right card was not among the 20
SURE, MAYBE = 0.6, 0.26
CLOSED = ("replaced", "dropped")
FIELDS = (("subject", 1.0), ("value", 0.95), ("text", 0.7), ("reason", 0.6), ("proof", 0.5))
# Words that ask for a kind of card, not for a subject.
OPEN = re.compile(r"(?i)\b(?:still open|open|pending|undecided|unresolved|(?:just|only|still) proposals|not (?:yet )?(?:agreed|decided)|waiting|only proposed|baaki|baki)\b|बाकी|ബാക്കി")
CHANGED = re.compile(r"(?i)\b(?:changed?|changes|replaced?|dropped|reversed|switched|badla|badle)\b|बदल|മാറ്റ|മാറി")
OWNS = re.compile(r"(?i)\b(?:owns?|owned|owner|belongs? to)\b")
AGREED = re.compile(r"(?i)\b(?:agreed?|approved?|sign(?:ed)? off(?: on)?|okayed|ok'?d)\b|सहमत|मंज़ूर|സമ്മതിച്ച|അംഗീകരിച്ച")
# Said about a kind of card or a moment. Taken out before looking for the subject.
ASIDE = re.compile(r"(?i)\b(?:waiting for (?:a|the|an) (?:yes|answer|approval|ok|decision)|only proposed|proposed|sign(?:ed)? off(?: on)?|"
                   r"(?:before|after|when|since) (?:he|she|they|[\w]+) (?:left|quit|joined|went)|yes or no|so far|as of now|in all|in total)\b")
ASKED = set("""open pending undecided unresolved waiting baaki baki change changes changed replace replaced dropped drop reversed
switched approve approved agreed sign signed proposal proposals propose proposed proposing share shared question questions
list show summary summarise summarize recap update updates latest recent recently happened happen new news made make making
card cards everything things stuff badla badle बाकी बदला बदल ബാക്കി മാറ്റം मुझे बताओ batao bata record records exactly
actually currently right moment person people say said says think thought call calls option options plan about regarding
settle settled settles decide decided decides decision decisions earlier later newer older owner owns replacing theerumanicho theerumanichu theerumanam tay hua faisla
story deal status whats what's whos team our we enthenkilum enthokke kuch kya point sorted sort landed land ended end up went gone going""".split())
ASKED_IDEAS = ASKED | {i for w in ASKED for i in ideas(w)}  # "settle" and "decide" are one idea, for example


def _name_in(question: str, people) -> tuple[list, str]:
    """Teammates named in the question. Full names first, then first names that only one person has."""
    found, rest = [], f" {' '.join(_words(question))} "
    names = {}
    for p in people:
        words = _words(p.name)
        for name in {" ".join(words), words[0] if words else ""}:
            if len(name) > 1:
                names.setdefault(name, set()).add(p.id)
    by_id = {p.id: p for p in people}
    for name in sorted(names, key=len, reverse=True):
        for form in (f" {name} ", f" {name}s "):
            if form in rest and len(names[name]) == 1:
                rest = rest.replace(form, " ")
                person = by_id[next(iter(names[name]))]
                if person not in found:
                    found.append(person)
    return found, rest.strip()


def _moment(row) -> int | None:
    """When a card counts for a time question: agreed, or else shared."""
    return row.agreed_at or row.shared_at


def _between(at: int | None, span) -> bool:
    return at is not None and (span.start is None or at >= span.start) and (span.end is None or at < span.end)


# What kind of answer a question wants, and how a card shows that it holds one.
WANTS = (
    ("money", re.compile(r"(?i)\bhow much\b.*\b(?:pay|paid|cost|costs|charge|spend|price|worth)\b|\bwhat (?:do|did|does) .*\b(?:pay|charge|cost)\b"
                         r"|\bkitne? (?:paise|paisa|rupaye|ka)\b|\bethra roopa\b|कितने (?:पैसे|रुपये)|എത്ര രൂപ")),
    ("who", re.compile(r"(?i)\bwho\b|\bwhose\b|\bkaun\b(?! s[aei]\b)|\baaru\b|कौन(?![ -]?स[ाीे])|किसने|ആര്|ആരാണ്")),
    ("when", re.compile(r"(?i)\bwhen\b|\bwhn\b|\b(?:which|what) (?:date|day|time)\b|\bkab\b|\beppol\b|\bennanu\b|कब|എപ്പോൾ|എന്നാണ്|എത്ര മണി")),
    ("number", re.compile(r"(?i)\bhow (?:many|long)\b|\bkitn[eai]\b|\bethra\b|कितन|എത്ര")),
)
MONEY = re.compile(r"(?i)[₹$€£]|\b(?:rs|inr|usd|eur|rupees?|lakhs?|crores?|free)\b|रुप|രൂപ")
MOMENT = re.compile(r"(?i)\b(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
                    r"|\d{1,2}[:.]\d\d|\b\d{1,2} ?(?:am|pm)\b|\b(?:daily|weekly|monthly|morning|evening|night|noon)\b|\d{4}-\d\d")


def wanted(question: str) -> str | None:
    return next((kind for kind, pattern in WANTS if pattern.search(question)), None)


def _holds(kind: str, row, names: set[str], words=()) -> bool:
    said = f"{row.value} {row.text}"
    if kind == "money":
        return bool(MONEY.search(said))
    if kind == "who":
        return bool(names & set(_words(row.value or row.text)))
    if kind == "when":
        return bool(MOMENT.search(said))
    counted = [ideas(m[1]) for m in re.finditer(r"\d[\d,.]*\s+((?:\w+\s*){1,2})", said)]  # "320 meals a day"
    return any(w in words for some in counted for w in some) or bool(counted or re.search(r"\d", row.value)) and not words

MOST_READ = 5000


class Topic:
    """What a question is about, compared with cards."""

    def __init__(self, text: str, wants: str | None = None, names: set[str] = frozenset()):
        self.wants, self.names = wants, names
        self.words = [w for w in ideas(text) if w not in ASKED_IDEAS][:40]  # a real question has fewer

    def score(self, row, rare, near, joined_words=()) -> float:
        """How much of the question this card covers, from 0 to 1. Rare words count for more."""
        fields = [(set(ideas(getattr(row, name))), weight) for name, weight in FIELDS]
        fields[0][0].update(joined_words)
        got = total = 0.0
        strong = False
        for word in self.words:
            value = rare(word)
            best = 0.0
            for have, weight in fields:
                like = 1.0 if word in have else max((v for h, v in near[word].items() if h in have), default=0.0)
                best = max(best, like * weight)
                strong = strong or like >= 0.7 and weight >= 0.95 and word not in GENERIC and rare.tells(word)
            got += value * best
            total += value
        score = got / total if total else 0.0
        # "Payment gateway" answers a question about payments better than "Kitchen payment terms" does.
        subject = [w for w in ideas(row.subject) if w not in GENERIC]
        lone = sum(1 for w in subject if not any(w == x or w in near[x] for x in self.words))
        score *= 1 - 0.06 * min(lone, 3)
        if self.wants:
            holds = _holds(self.wants, row, self.names, self.words)
            score = min(1.0, score * 1.15) if holds else min(score * 0.8, SURE - 0.01)  # never sure without that kind of answer
        return score if strong else score * 0.75


def _find(c, viewer: Viewer, topic: Topic, rows, least: float = MAYBE) -> list[tuple[float, object]]:
    joined = Joined(c, viewer.team_id)
    names: dict[str, set[str]] = {}
    for r in rows:
        names.setdefault(r.subject_key, set()).update(ideas(r.subject))
    held: dict[str, int] = {}
    for r in rows:
        for word in set(ideas(f"{r.subject} {r.value} {r.text}")):
            held[word] = held.get(word, 0) + 1

    def rare(word: str) -> float:
        usual = 0.4 if word in GENERIC else 1.0
        return usual * (0.35 + math.log(1 + len(rows) / (1 + held.get(word, 0))) / math.log(2 + len(rows)))

    # "Food" is in half the cards of a lunch company, so it does not point at one of them.
    rare.tells = lambda word: held.get(word, 0) <= max(4, len(rows) // 10)
    known = {w for r in rows for name, _ in FIELDS for w in ideas(getattr(r, name))}.union(*names.values())
    near = {word: {h: v for h in known if h != word and (v := close(word, h))} for word in topic.words}
    out = []
    for r in rows:
        also = set().union(*(names.get(k, ()) for k in joined.group(viewer.person_id, r.subject_key)))
        score = topic.score(r, rare, near, also)
        if score >= least:
            out.append((score, r))
    out.sort(key=lambda x: (-round(x[0], 2), not x[1].in_force, -(x[1].changed_at or 0)))
    return out


def find(store, viewer: Viewer, question: str, zone_name: str | None = None) -> dict:
    """The cards that answer a question, and how sure that is: "recorded", "unsure" or "nothing"."""
    now, k = store.clock(), db.card.c
    question = question[:500]
    with db.reading(store.engine) as c:
        me = c.execute(select(db.person).where(db.person.c.id == viewer.person_id)).one()
        where = when.zone(zone_name or me.zone)
        people = c.execute(select(db.person).where(db.person.c.team_id == viewer.team_id)).all()
        span = when.read(question, now, where)
        about = span.rest if span else question
        named, rest = _name_in(about, people)
        if re.search(r"(?i)\b(?:did|have|do) i\b|\bmy (?:own )?(?:decisions|cards|proposals)\b|\bmaine\b|मैंने|ഞാൻ", about) and me not in named:
            named.append(me)
            rest = re.sub(r"\b(?:i|my|maine)\b", " ", rest)
        open_, changed = bool(OPEN.search(about)), bool(CHANGED.search(about))
        topic = Topic(ASIDE.sub(" ", rest), wanted(question), {w for p in people for w in _words(p.name)[:1] if p not in named})
        rows = c.execute(access.cards(viewer, k.status != "deleted").order_by(k.in_force.desc(), k.changed_at.desc())
                         .limit(MOST_READ)).all()
        if len(rows) == MOST_READ:  # a large team: also the cards that hold a word of the question, however old
            have = {r.id for r in rows}
            for word in list(dict.fromkeys(w for w in _words(about) if len(w) > 1))[:15]:
                like = access.cards(viewer, k.status != "deleted", k.search.contains(word, autoescape=True))
                more = c.execute(like.order_by(k.in_force.desc(), k.changed_at.desc()).limit(300)).all()
                rows += [r for r in more if r.id not in have]
                have.update(r.id for r in more)

        def fits(r) -> bool:
            if span and not _between(_moment(r), span):
                return False
            if named:
                ids = {p.id for p in named}
                if not (r.owner_id in ids if OWNS.search(about) else r.agreed_by in ids if AGREED.search(about) else r.owner_id in ids or r.agreed_by in ids):
                    return False
            return True

        sure, plain = "recorded", False
        if topic.words:
            every = _find(c, viewer, topic, rows, 0)
            scored = [x for x in every if x[0] >= MAYBE]
            good = [(s, r) for s, r in scored if fits(r)]
            outside = bool(scored) and not good
            if outside:
                good = scored
            best = good[0][0] if good else 0.0
            sure = "nothing" if not good else "recorded" if best >= SURE and not outside else "unsure"
            many = span is not None and sure == "recorded"
            found = [r for s, r in good if s >= (max(SURE, best * 0.8) if sure == "recorded" else best * 0.85)]
            found = found[:MOST if many else 5 if sure == "recorded" else 3]
        elif span or named or open_ or changed:
            found = [r for r in rows if fits(r)]
            if open_:
                only = re.search(r"(?i)\bpropos", about)  # "only proposed" leaves out disputes and questions
                found = [r for r in found if r.status in ("proposed", "disputed") and r.type in ("decision", "question")
                         and (not only or r.status == "proposed" and r.type == "decision")]
            elif changed:
                found = _changed(c, viewer, rows, span)
            else:
                found = [r for r in found if r.type == "decision" and r.agreed_at is not None]
            found.sort(key=lambda r: _moment(r) or 0)
            total, found, sure = len(found), found[:MOST], "recorded" if found else "nothing"
        else:
            plain = True
            found = sorted((r for r in rows if r.in_force), key=lambda r: -(r.agreed_at or 0))[:20]
            sure = "recorded" if found else "nothing"
        cards = record.show(c, viewer, found)
        sent = {}
        fitting = {r.id for r in rows if fits(r)} if span or named else set()
        if (topic.words or plain and len(rows) <= ALL and about.strip()) and rows and helper.on(store, c, viewer):
            likely = [r for _, r in every if fits(r)] + [r for _, r in every if not fits(r)] if topic.words else rows
            may = {r.id for r in helper.may_send(c, viewer, likely)}
            if all(x["id"] in may for x in cards):  # the rules' own answer is not a card that the model would never see
                sent = {x["id"]: x for x in record.show(c, viewer, [r for r in likely if r.id in may][:ALL if len(rows) <= ALL else SENT])}
    helped = ""
    if sent:
        try:
            began, given = time.monotonic(), (question, f"{me.name} asks on {day(now, where)}", [_told(x, where) for x in sent.values()])
            ids, fit = hosted.pick(helper.of(store).asker(viewer), *given)
            left = helper.PATIENCE - (time.monotonic() - began)
            if fit == "none" and left > 2:  # both together stay inside the time for one answer
                try:
                    ids, fit = hosted.pick_again(helper.of(store).asker(viewer, left), *given)
                except hosted.Failed:
                    pass  # the first answer stands
        except hosted.Failed:
            pass
        else:
            if len(ids) > 1 and fitting & set(ids):  # "agreed by Rehana in November" is for code to check
                ids = [i for i in ids if i in fitting]
            helped, sure = hosted.COMPANY, {"answers": "recorded", "related": "unsure", "none": "nothing"}[fit]
            with db.reading(store.engine) as c:  # as they are now. Someone may have changed them meanwhile
                there = c.execute(access.cards(viewer, k.id.in_(ids), k.status != "deleted")).all() if ids else []
                there.sort(key=lambda r: (not _says(question, r.value), ids.index(r.id)))  # "Why MongoDB?" is about MongoDB, not about what replaced it
                cards = record.show(c, viewer, there[:MOST if len(ids) > 5 else 5 if sure == "recorded" else 3])
            sure = sure if cards else "nothing"
    if not helped and sure == "unsure" and models.of(store):
        for card in cards:
            note = f"{card['subject']}: {card['value']}. {card['text']} {card['reason']}"
            said = models.answers(models.of(store), question, note, 2)
            if said and said[1] and said[2] >= models.SURE:
                helped, sure, cards = said[0], "recorded", [card]
                break
    return {"helped": helped, "sure": sure, "say": _say(sure, cards, span, topic.words, where), "cards": cards,
            "time": span.label if span else None, "names": [p.name for p in named]}


def _says(question: str, value: str) -> bool:
    """The question names this very choice."""
    return len(value) > 2 and re.search(rf"(?<!\w){re.escape(value.casefold())}(?!\w)", question.casefold()) is not None


def _told(card: dict, where) -> dict:
    """What the model reads about one card. Not its proof or source."""
    state = "in force" if card["in_force"] else card["status"]
    return {"id": card["id"], "subject": card["subject"], "choice": card["value"], "text": card["text"], "reason": card["reason"], "type": card["type"],
            "state": state + (", but disputed" if card["in_force"] and card["status"] == "disputed" else ""), "from": card["owner"],
            "agreed_by": card["agreed_by"], "agreed_on": day(card["agreed_at"], where) if card["agreed_at"] else None}


def _changed(c, viewer: Viewer, rows, span) -> list:
    e = db.event.c
    ids = {x.card_id for x in c.execute(select(e.card_id, e.at).where(
        access.visible_events(viewer), e.kind.in_(("card_replaced", "card_dropped")))) if span is None or _between(x.at, span)}
    return [r for r in rows if r.id in ids]


def day(at: int, where) -> str:
    local = datetime.fromtimestamp(at / 1000, where)
    return f"{local.day} {local.strftime('%b %Y')}"


def _line(card: dict, where) -> str:
    choice = f"{card['subject']}: {card['value']}" if card["value"] else f"{card['subject']}: {card['text']}"
    if card["in_force"]:
        state = "still in force, but disputed" if card["status"] == "disputed" else "in force"
    else:
        state = {"proposed": "not agreed yet" if card["type"] == "decision" else card["type"], "agreed": "agreed",
                 "disputed": "disputed, not agreed"}.get(card["status"], card["status"])
    who = f", agreed by {card['agreed_by']} on {day(card['agreed_at'], where)}" if card["agreed_by"] else f", from {card['owner']}"
    return f"{choice} ({state}{who})."


def _say(sure: str, cards: list[dict], span, topic, where) -> str:
    time = f" ({span.label})" if span else ""
    if sure == "nothing":
        return f"Nothing about this is recorded{time}."
    if sure == "unsure":
        return f"Nothing recorded clearly answers this{time}. These come closest:"
    if len(cards) == 1:
        card = cards[0]
        why = f" Why: {card['reason']}" if card["reason"] else " No reason was recorded."
        return _line(card, where) + why
    if topic and not span:
        return _line(cards[0], where) + (f" Why: {cards[0]['reason']}" if cards[0]["reason"] else "")
    return f"{len(cards)} recorded{time}."


# Lists

def week(store, viewer: Viewer, zone_name: str | None, back: int) -> dict:
    """Decided, changed and still open. back=1 is the last whole week, back=0 is this week so far."""
    now, k, e = store.clock(), db.card.c, db.event.c
    with db.reading(store.engine) as c:
        me = c.execute(select(db.person.c.zone).where(db.person.c.id == viewer.person_id)).one()
        where = when.zone(zone_name or me.zone)
        first = when.monday(when.local_day(now, where)) - timedelta(7 * back)
        span = when.Span(when.ms(first, where), when.ms(first + timedelta(7), where), "", "")
        inside = lambda column: (column >= span.start) & (column < span.end)
        decided = c.execute(access.cards(viewer, k.type == "decision", inside(k.agreed_at), k.status != "deleted")
                            .order_by(k.agreed_at)).all()
        gone = {}
        for x in c.execute(select(e.card_id, e.at).where(access.visible_events(viewer), inside(e.at),
                                                         e.kind.in_(("card_replaced", "card_dropped"))).order_by(e.seq)):
            gone[x.card_id] = x.at
        changed = c.execute(access.cards(viewer, k.id.in_(gone), k.status.in_(CLOSED), k.shared_at.is_not(None))).all() if gone else []
        open_ = c.execute(access.cards(viewer, k.shared_at.is_not(None), k.status.in_(("proposed", "disputed")),
                                       k.type.in_(("decision", "question"))).order_by(k.shared_at).limit(MOST)).all()
        changed.sort(key=lambda r: gone[r.id])
        return {"from": span.start, "to": span.end - 1, "back": back, "decided": record.show(c, viewer, decided),
                "changed": record.show(c, viewer, changed), "open": record.show(c, viewer, open_)}


def leaving(store, viewer: Viewer, person_id: str) -> dict:
    """Shared cards that only this person can explain: no reason or no proof, and nobody else took part in them.

    Private cards appear only when a person looks at their own list. Nobody else learns that they exist.
    """
    k, l, o = db.card.c, db.link.c, db.objection.c
    with db.reading(store.engine) as c:
        person = access.person_in(c, viewer, person_id)
        rows = c.execute(access.cards(viewer, k.owner_id == person_id, k.status.in_(record.LIVE)).order_by(k.changed_at.desc())).all()
        ids, known = [r.id for r in rows], set()
        for i in range(0, len(ids), 500):
            some = ids[i:i + 500]
            known |= set(c.scalars(select(o.card_id).where(o.card_id.in_(some), o.person_id != person_id)))
            # Someone wrote down more about it, in a card that relies on it.
            known |= set(c.scalars(select(l.to_card).join(db.card, k.id == l.from_id).where(
                l.to_card.in_(some), l.kind == "relies_on", l.from_kind == "card", access.visible_cards(viewer),
                k.type == "fact", k.status.in_(record.LIVE))))
        out = []
        for r in rows:
            gaps = [name for name in ("reason", "proof") if not getattr(r, name)]
            if r.shared_at is None:
                gaps.insert(0, "private")
            alone = r.agreed_by in (None, person_id) and r.id not in known
            if r.id not in known and (gaps and (alone or "reason" in gaps)):
                out.append((r, gaps))
        cards = {x["id"]: x for x in record.show(c, viewer, [r for r, _ in out[:MOST]])}
        return {"person": {"id": person.id, "name": person.name}, "total": len(out),
                "cards": [{"card": cards[r.id], "missing": gaps} for r, gaps in out[:MOST]]}
