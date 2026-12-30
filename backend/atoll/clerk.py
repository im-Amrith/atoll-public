"""Reads chats and notes, and proposes decisions with an exact quote. Works without a model.

It is a set of plain rules: who said what, words that settle something, and words that leave it open. A person
reviews every proposal, so a wrong one costs a click. Nothing here writes to the database.
"""

import re
from dataclasses import dataclass, field

DAY = r"\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}"
CLOCK = r"\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:[\s\u202f]?[AaPp]\.?[Mm]\.?)?"
# "03/11/26, 9:12 am - Aditi: text" and "[2026-10-24 19:31] Anju: text"
STAMPED = re.compile(rf"^\u200e?\[?(?P<day>{DAY})[,\s]+(?P<clock>{CLOCK})\]?\s*(?:[-–]\s*)?(?P<rest>.*)$")
SPEAKER = re.compile(r"^(?P<who>[^:\n]{1,60}):\s?(?P<text>.*)$")
ONLY_TIME = re.compile(rf"^\s*(?:(?P<day>{DAY})[,\s]+)?(?P<clock>{CLOCK})\s*$")
NAME_AND_TIME = re.compile(rf"^(?P<who>[^\s:][^:\n]{{0,58}}?)\s{{1,4}}(?P<clock>{CLOCK})\s*$")
# "You said:", "ChatGPT said:", "User:", "Assistant:"
TURN = re.compile(r"(?i)^\W{0,4}(?P<who>you|user|human|me|chatgpt|gpt[\w. -]{0,10}|claude|gemini|copilot|assistant|ai|bot|model)"
                  r"(?:\s+said)?\s*\W{0,3}:\W{0,3}\s*(?P<text>.*)$")
MACHINE = re.compile(r"(?i)^(?:chatgpt|gpt|claude|gemini|copilot|assistant|ai\b|bot\b|model)")
HEADING = re.compile(r"^(?:#{1,6} (?P<a>.+?) ?#*|\*\*(?P<b>[^*]{2,80})\*\*:?|(?P<c>[^\W\d_][^.!?।:]{1,60})) ?:?$")
NUMBERED = re.compile(r"^\s*\d{1,2}[.)]\s+(?P<a>[^.!?।]{2,70})$")
BULLET = re.compile(r"^\s*(?:[-*•–]|\d{1,2}[.)])\s+(?:\[(?P<box>[ xX])\]\s*)?")
TASKS = re.compile(r"(?i)\b(?:action items?|actions|to[ -]?dos?|tasks|next steps|follow[ -]?ups?)\b|अगले काम|कार्य सूची|അടുത്ത (?:പണി|ജോലി|കാര്യ)")
IDEAS_ONLY = re.compile(r"(?i)\b(?:ideas|parking lot|parked|brainstorm|open questions?|questions)\b")
SENTENCE = re.compile(r"[^.!?।\n]+(?:[.!?।]+(?=\s|$)|\n|$)|[^\n]+?(?:(?<![.!?।])[.!?।]+(?=\s|$)|\n|$)")
LONGEST = 800  # nobody settles something in a longer sentence, and odd text of that kind takes long to read

# Words that settle something.
STRONG = [re.compile(p) for p in (
    r"(?i)\b(?:we(?:'ve| have)?|i(?:'ve| have)?|team|they)?\s*(?:have |has )?(?:decided|finali[sz]ed|settled on|agreed on|agreed to|chosen|signed off)\b",
    r"(?i)^\W*(?:final(?:ly)?|decision|decided|outcome|agreed|conclusion|resolved|verdict|approved)\b\s*[:,-]",
    r"(?i)\blet(?:'|’)?s (?:go (?:with|for|ahead with)|use|do|stick (?:with|to)|keep|take|pick|make it|settle on|stay with|drop|move to|switch to)\b",
    r"(?i)\b(?:we|i)(?:(?:'|’)?ll| will| are going to| shall)? (?:go|going|went) (?:with|for|ahead with)\b",
    r"(?i)\b(?:we|i)(?:(?:'|’)ll| will| shall) (?:use|take|do|keep|stick|stay|pick|move to|switch to|charge|offer|support|launch|ship|drop|only)\b",
    r"(?i)\bfrom now on\b|\bfrom (?:today|tomorrow|next (?:week|month|sprint)|monday|january) (?:on|onwards?)\b|\bgoing forward\b",
    r"(?i)^\W*(?:ok(?:ay)?|then|so|great|cool|alright|fine|right|yes)?[\s,]*(?:then )?(?:it(?:'|’)?s|it is|that(?:'|’)?s) (?!a |the worst|too|not|ok|fine|good|great|free|true|what|why|how|very|so )[\w₹$][^?]*(?:then|final|,)",
    r"(?i)\b(?:is|are) (?:final|decided|settled|confirmed|fixed|approved|locked|off the table|out|in)\b(?! the)",
    r"(?i)\b(?:will not|won(?:'|’)?t|no longer|will no longer) (?:be |support|use|offer|accept|take|have|do|ship|allow|build)",
    r"(?i)\bwe(?: only)? (?:take|use|accept|charge|ship|support|pay|offer|keep|stay)\b.{3,}",
    r"(?i)\bthat settles it\b|\bsold on\b|\bgoing with\b|\bapproved\b[,.:]|\bdone deal\b|\blocked in\b",
    r"(?i)\bpakka\b|\bfinal (?:hai|h|kar|kiya|raha|hua)\b|\bfix (?:hai|h|kar|kiya|hua|raha)\b|\bfix\s*[,.]|\btay (?:hai|hua|kiya)\b|\btoh? .{2,40} (?:hi )?(?:rakhte|rakhenge|lenge|karenge|karte) (?:hai|hain|h)?\b",
    r"(?i)\bhi (?:\w+ )?(?:lenge|le lenge|le jaayenge|le jayenge|rakhenge|karenge|use karenge|chalega|rahega|rahegi|jaayenge|lete hain|karte hain|rakhte hain)\b",
    r"ही (?:\S+ )?(?:लेंगे|रखेंगे|करेंगे|रहेगा|रहेगी|चलेगा|जाएंगे)|तय (?:हुआ|किया|हो गया|है|रहा)|फ़?ाइनल|फैसला (?:हुआ|किया|लिया)|पक्का|(?:रहेगी|रहेगा|रहेंगे|जाएगा|जाएगी|लेंगे|रखेंगे|होगी|होगा|मिलेगा|मिलेगी)\s*[।.]",
    r"(?i)\b(?:theerumanich\w*|theerumaanich\w*|urappich\w*|urapich\w*|fix (?:aakki|aayi|cheythu)|final (?:aayi|aakki))\b",
    r"(?i)\b(?:enna|ennal|appo|appol|sheri|sari|ok|okay)\b[,\s].*\b(?:mathi|aakkam|aakam|edukkam|vekkam|cheyyam|venda|aayikkotte)\b",
    r"തീരുമാനിച്ചു|തീരുമാനമായി|ഉറപ്പിച്ചു|ഫൈനൽ|ആയിരിക്കും\s*[.।]?$|(?:^|\s)മതി(?=\s|[.,!]|$)|ആക്കാം|എടുക്കാം|ഉപയോഗിക്കാം",
)]
# Words that often settle something, but need more: a question before, or a yes after.
WEAK = [re.compile(p) for p in (
    r"(?i)\b(?:is|are) enough\b|\bworks best\b|\binstead of\b|\bevery (?:mon|tues|wednes|thurs|fri|satur|sun)?day\b|\bonly\b|\beverywhere\b|\bfor (?:everyone|all)\b",
    r"(?i)\b(?:gets?|costs?|starts?|ends?|moves?|presents?|owns?|leads?|runs?|stays?|goes|handles?|writes?|has the)\b",
    r"(?i)^\W*(?:ok(?:ay)?|then|so|great|alright|fine|yes|sheri|sheriya|enna|toh|chalo|achha|theek hai|thik hai)\b[\s,]+\S+",
    r"(?i)\b(?:fix|set|done|final|confirmed|booked)\b|\bhi\b|\bmathi\b|\bvenda\b|\bmaathram\b|\bmathram\b|\bsirf\b|\bsabke liye\b|\bbaaki\b",
    r"(?i)\b(?:edukkam|aakkam|vekkam|kodukkam|cheyyam|lenge|karenge|rakhenge)\b|വേണ്ട|മാത്രം|എല്ലാവർക്കും|सिर्फ|केवल|सबके लिए",
    r"(?i)\bno (?!one|idea|problem|worries|need|signal|network|memes)\w+",
)]
# Words that leave it open.
OPEN = [(re.compile(p), w) for p, w in (
    (r"\?", 3), (r"(?i)\b(?:maybe|perhaps|might|could|should we|shall we|what about|how about|i think|i guess|not sure|probably|wonder|suggest|recommend|prefer|would like|wish)\b", 1.2),
    (r"(?i)\b(?:shayad|lagta hai|sochte|soch raha|dekhte hain|dekhenge|dekhta|baad mein|kal baat)\b|शायद|देखते हैं|बाद में|अधूरी|डर है|സാധ്യത|നോക്കാം|പിന്നെ", 1.2),
    (r"(?i)\b(?:nokkam|pinne|ariyilla|chodich\w*|vicharich\w*|thonnunnu)\b", 1.2),
    (r"(?i)\b(?:not now|not yet|nothing (?:is )?(?:fixed|decided|final)|later|tomorrow|next (?:quarter|time)|sleep on it|let me|first|come back to|pick this up|check with|ask (?:the|him|her|them)|undecided|open|pending|tbd|parked)\b", 1),
    (r"(?i)\b(?:haha|lol|lmao|joking|kidding|just kidding)\b|😂|🤣|😜", 0.8),
    (r"(?i)\bif (?:we|you|i|they|he|she|it)\b|\bagar\b|\bunless\b", 0.8),
    (r"(?i)\bi(?:'|’)?(?:ll| will| can| have to| need to|m going to) (?!take|go with|use\b)(?:\w+ )?(?:send|check|book|call|ask|change|share|draft|look|bring|write|set up|update|talk|speak|do\b|tell|fix|try|be\b)", 0.9),
    (r"(?i)\b(?:bhej (?:deti|deta|dunga|dungi)|kar (?:dunga|dungi|deta|deti))\b", 0.3),
    (r"(?i)\b(?:showed|compared|asked|mentioned|said|discussed|wants?|likes?|is on leave|joined)\b", 0.6),
    (r"^\s*[\"“„].*|[\"“][^\"”]{25,}[\"”]", 3),
)]
YES = re.compile(r"(?i)^\W*(?:ok(?:ay|ey|e)?|k|done|yes|yep|yeah|yup|sure|agreed?|works(?: for me)?|perfect|great|good|nice|cool|super|fine(?: by me)?|sounds good|\+1|:\+1:|thik hai|theek hai|"
                 r"haan|ha|sahi|badhiya|sheri|sheriya|athe|adipoli|:thumbsup:)\b|^\s*[👍✅👌🎉💯🙌]|^\W*(?:ठीक|हाँ|हां|ശരി|അതെ|അത് നല്ലത്|ഓക്കേ)")
TAKES_BACK = re.compile(r"(?i)\b(?:instead|actually|wait|on second thought|change of plan|scrap that|forget|not .{1,20} anymore|never ?mind|mathi|venda|pakka|nahi)\b|വേണ്ട|മതി|ആക്കാം|नहीं|रुको")
FILLER_START = re.compile(r"(?i)^\W*(?:(?:ok(?:ay)?|so|then|and|but|also|next|last one|great|nice|hmm+|fine|alright|btw|toh|enna|appo|about|one more|oru karyam|achha|yes|morning|hi all)\b[\s,:-]*)+")


LIKELY = 0.75  # for the second group, which the page shows as Maybe
MACHINE_YES = re.compile(r"(?i)^\W*(?:good choice|great|perfect|understood|got it|sounds good|noted|nice|ok)\b")
ENOUGH, MAYBE = 0.95, 0.4  # scores: a proposal, and worth asking a model about


@dataclass
class Said:
    """One thing that someone said, and where it is in the text."""
    who: str
    at: str
    text: str
    start: int
    heading: str = ""
    machine: bool = False
    skip: bool = False
    joined: int = 0  # how many characters at the front were not said: a bullet, for example


@dataclass
class Find:
    subject: str
    value: str
    quote: str
    who: str
    at: str
    start: int
    score: float
    topic: int = 0
    turn: int = 0
    reason: str = ""
    flags: list[str] = field(default_factory=list)
    type: str = "decision"


def _lines(text: str):
    at = 0
    for line in text.splitlines(keepends=True):
        yield at, line.rstrip("\r\n")
        at += len(line)


def _day_first(days: list[str]) -> bool:
    """Is it 24/12 or 12/24? Look for a number that cannot be a month."""
    parts = [re.split(r"[/.-]", d) for d in days]
    return not any(len(p[0]) <= 2 and int(p[1]) > 12 for p in parts if len(p) == 3)


def _date(day: str | None, clock: str | None, day_first: bool) -> str:
    """2026-12-24 or 2026-12-24 19:31. Empty when it cannot be read."""
    out = ""
    if day:
        a, b, c = (int(x) for x in re.split(r"[/.-]", day))
        y, m, d = (a, b, c) if a > 31 else (c, b, a) if day_first else (c, a, b)
        y += 2000 if y < 100 else 0
        if not (1 <= m <= 12 and 1 <= d <= 31 and 2000 <= y <= 2100):
            return ""
        out = f"{y:04}-{m:02}-{d:02}"
    if out and clock and (t := re.match(r"(\d{1,2})[:.](\d{2})", clock)):
        hour = int(t[1])
        if re.search(r"(?i)p\.?m", clock):
            hour = hour % 12 + 12
        elif re.search(r"(?i)a\.?m", clock):
            hour %= 12
        if hour < 24:
            out += f" {hour:02}:{t[2]}"
    return out


def said(text: str) -> list[Said]:
    """Splits any of the known layouts into who said what. Plain notes come back line by line, with no name."""
    lines = list(_lines(text))
    stamped = [m for _, line in lines if (m := STAMPED.match(line))]
    if len(stamped) >= 2 or stamped and len(lines) <= 3:
        return _stamped(lines, _day_first([m["day"] for m in stamped]))
    if sum(bool(MACHINE.match(m["who"])) for _, line in lines if (m := TURN.match(line))) >= 1 and \
            len({m["who"].casefold() for _, line in lines if (m := TURN.match(line))}) >= 2:
        return _turns(lines)
    names = [i for i, (_, line) in enumerate(lines) if _name_at(lines, i)]
    if len(names) >= 2:
        return _pasted(lines, set(names))
    spoken = [m["who"] for _, line in lines if (m := SPEAKER.match(line)) and len(m["who"].split()) <= 3 and not BULLET.match(line)]
    if len(spoken) >= 4 and len(spoken) >= 0.6 * sum(bool(line.strip()) for _, line in lines) and len(set(spoken)) < len(spoken):
        out = []
        for at, line in lines:
            m = SPEAKER.match(line)
            if m and len(m["who"].split()) <= 3:
                out.append(Said(m["who"].strip(), "", m["text"], at + m.start("text")))
            elif out and line.strip():
                out.append(Said(out[-1].who, "", line, at))
        return out
    return _notes(lines)


def _stamped(lines, day_first) -> list[Said]:
    out: list[Said] = []
    for at, line in lines:
        m = STAMPED.match(line)
        if m:
            who = SPEAKER.match(m["rest"])
            if who:  # without a name it is a system line, such as "Asha joined"
                out.append(Said(who["who"].strip(), _date(m["day"], m["clock"], day_first), who["text"],
                                at + m.start("rest") + who.start("text")))
        elif out and line.strip():
            out.append(Said(out[-1].who, out[-1].at, line, at))
    return out


def _turns(lines) -> list[Said]:
    out, who = [], ""
    for at, line in lines:
        m = TURN.match(line)
        if m:
            who, line, at = m["who"], m["text"], at + m.start("text")
        if line.strip():
            out.append(Said("You" if who.casefold() in ("you", "user", "human", "me") else who, "", line, at, machine=bool(MACHINE.match(who))))
    return out


def _name_at(lines, i: int) -> bool:
    """A name on its own line with the time under it or behind it, as copied from Slack or Teams."""
    line = lines[i][1]
    if NAME_AND_TIME.match(line):
        return True
    return bool(line.strip()) and len(line) <= 60 and i + 1 < len(lines) and bool(ONLY_TIME.match(lines[i + 1][1])) and not ONLY_TIME.match(line)


def _pasted(lines, names: set[int]) -> list[Said]:
    out, who, when = [], "", ""
    for i, (at, line) in enumerate(lines):
        if i in names:
            m = NAME_AND_TIME.match(line)
            who = (m["who"] if m else line).strip()
        elif ONLY_TIME.match(line):
            m = ONLY_TIME.match(line)
            when = _date(m["day"], m["clock"], True)
        elif line.strip() and who:
            out.append(Said(who, when, line, at))
    return out


def _heading(line: str):
    words = " ".join(line[:200].split())
    return HEADING.match(words) if len(line) <= 200 and len(line) - len(line.lstrip()) <= 3 else None


def _numbered(lines, i: int):
    """"1) Opening days" is a heading when the lines below it are indented further."""
    line = lines[i][1]
    m = NUMBERED.match(line)
    after = next((x for _, x in lines[i + 1:i + 4] if x.strip()), "")
    return m if m and len(line) <= 80 and len(after) - len(after.lstrip()) > len(line) - len(line.lstrip()) else None


def _notes(lines) -> list[Said]:
    out, heading, skip = [], "", False
    for i, (at, line) in enumerate(lines):
        if not line.strip():
            continue
        bullet, head = BULLET.match(line), _heading(line) or _numbered(lines, i)
        after = next((x for _, x in lines[i + 1:] if x.strip()), "")
        if head and head.re is NUMBERED:
            heading, skip = head["a"].strip(), bool(TASKS.search(head["a"]) or IDEAS_ONLY.search(head["a"]))
            continue
        if head and not bullet and (head["a"] or head["b"] or BULLET.match(after)):
            heading = re.sub(r"^\d+[.)]\s*", "", (head["a"] or head["b"] or head["c"]).strip())
            skip = bool(TASKS.search(heading) or IDEAS_ONLY.search(heading))
            continue
        front = bullet.end() if bullet else 0
        out.append(Said("", "", line[front:], at + front, heading, skip=skip or bool(bullet and bullet["box"])))
    return out


def _sentences(s: Said):
    for m in SENTENCE.finditer(s.text):
        part = m[0].strip()
        if len(part) > 1:
            yield s.start + m.start() + len(m[0]) - len(m[0].lstrip()), part


def _short(text: str, most: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rsplit(" ", 1)[0].rstrip(",;:- ") + "…"


# "Let's go with Razorpay, UPI works well on it": the choice is what follows the first words, up to a reason
LEAD = re.compile(r"(?i)^\W*(?:(?:final(?:ly)?|decision|decided|outcome|agreed|conclusion|resolved|verdict|approved)\s*[:,-]\s*)?"
                  r"(?:(?:let(?:'|’)?s|we(?:(?:'|’)ll| will| are going to| have| shall)?|i(?:(?:'|’)ll| will| have)?)\s+(?:all )?"
                  r"(?:decided (?:to (?:use |go with |take )?|on )|agreed (?:to (?:use )?|on )|settled on |chose |chosen |go(?:ing)? (?:with|for|ahead with) |went with |use |take |pick |"
                  r"keep |stick (?:with|to) |stay with |switch to |move to )|(?:it|that)(?:(?:'|’)s| is) |going with )")
WHY = re.compile(r"(?i)\s*(?:[,;(]\s*|\s[-–]\s*|\s)(?:because|since|as it|so that|kyunki|kyonki|क्योंकि|കാരണം)\b\s*:?\s*(?P<a>.{5,})$|\s*,\s+(?P<b>(?!and\b|or\b|not\b|but\b|then\b|from\b|until\b|till\b|except\b|only\b|max\b|plus\b|\d|\w+ (?:and|or) \w+$)\w+(?:\s+\S+){2,})$")


def _choice(sentence: str) -> tuple[str, str]:
    """The choice in a few words and the reason, if the sentence is plain enough. The person can change both."""
    words = FILLER_START.sub("", sentence).strip(" .।!*_") or sentence
    reason = ""
    lead = LEAD.match(words)
    if lead and len(words) - lead.end() > 1:
        words = words[lead.end():]
        if why := WHY.search(words):
            if why.start() > 1:
                words, reason = words[:why.start()], why["a"] or why["b"]
    elif "," in words and len(words.split(",")[0].split()) >= 2:
        words = words.split(",")[0]  # the whole sentence stays in the card's text
    return _short(words[:1].upper() + words[1:], 120), _short(reason[:1].upper() + reason[1:], 300)


def _subject(words: str) -> str:
    words = FILLER_START.sub("", words).strip(" ?.!,।-:*_").strip()
    words = re.sub(r"(?i)\s+(?:(?:should|shall|do|can|will|would|must) (?:we|i|you)\b.*|(?:kaunsa|kaunsi|kya|kab|kitna|kitne|ethra|entha|enthu|venam|vekkano|chahiye)\b.*)$", "", words) or words
    words = re.sub(r"(?i)^how (?:long|much|many|often) (?:is|are|should|will|does|do) (?:the |our |we )?", "", words)
    words = words.split(",")[0] if len(words.split(",")[0]) > 3 else words
    words = re.sub(r"(?i)^(?:should we (?:use|do|have|also have)|do we (?:need|want|have)|shall we|what (?:should|do) (?:i|we) (?:use|do) for|"
                   r"what about|how about|who is|who(?:'s| will)|which|what is|what's|when is|when do we|where do we|the)\s+", "", words)
    words = re.sub(r"(?i)^(?:the|a|an|our)\s+", "", words)
    return _short(words[:1].upper() + words[1:], 80)


def _weight(text: str) -> float:
    score = 1.0 if any(p.search(text) for p in STRONG) else 0.0
    weak = sum(bool(p.search(text)) for p in WEAK)
    score += min(weak, 2) * 0.45
    return score - sum(w for p, w in OPEN if p.search(text))


# The shape of the talk, for people who settle things without saying so
LEADS = re.compile(r"(?i)^\W*(?:ok(?:ay|k)?|fine|cool|good|great|right|alright|done|deal|perfect|then|so|forget|scrap|do that|chalo|theek|thik|toh|enna|ennal|appo|sheri|ok da|haan|accha|ठीक|तो|चलो|എന്നാൽ|ശരി)\b")
ENDS = re.compile(r"(?i)\b(?:then|it is|for now|onwards?|that's it|lock(?:ed)?|settled|hi|mathi|venam|venda|banwao|rakho|rakhte hain|rakhenge|karo|cheyyam|aakkam)\b\W*(?:$|[,.!])|(?:ാം|ാം|മതി|वाओ|रखो|करो|रहेगा|रहेगी|मिलेगा|भेजेंगे|करेंगे)\s*(?:$|[,.!।])")
FIXED = re.compile(r"(?i)\d|\b(?:every|only|always|never|nobody|no one|everyone|everywhere|both|all|will|must|opens?|closes?|stays?|yours|mine)\b|केवल|सिर्फ|हर |एക|എല്ലാ")
ASIDES = re.compile(r"(?i)^\W*(?:i (?:can|could|will|'ll|have|think|am|was|need|don't)|i'(?:ll|m|ve)|my |we have|there (?:is|are)|because|it depends|they |he |she |you |thanks|thank you|hi\b|hello|good (?:morning|evening|night))|\b(?:asked|said|says|offered|wrote|checked|reported|complain\w*|last (?:week|month|year)|yesterday)\b|^\W*[^\s:]{2,20}(?: [^\s:]{2,20})?:\s")


def maybe(text: str, start_at: int = 0, but=()) -> list[Find]:
    """The last clear thing somebody said before a yes, a new question or the end of a topic. Less sure than read()."""
    talk = said(text)
    chat = any(s.who for s in talk)
    found, question, asked, topic = [], "", -99, 0
    best: dict[int, tuple[float, Find]] = {}
    quotes = [q.casefold() for q in but]
    for i, s in enumerate(talk):
        for at, part in _sentences(s):
            if part.rstrip("\"' )😅🙂😂").endswith("?") or "??" in part:
                if not s.machine and len(part) > 5:
                    question, asked, topic = part, i, topic + 1
                continue
            words = part.split()
            if s.machine or s.skip or not (2 <= len(words) and 6 <= len(part) <= 260) or YES.search(part) and len(words) < 3:
                continue
            open_ = sum(w for p, w in OPEN if p.search(part))
            if open_ >= 1.2:
                continue
            score = 0.35 * bool(LEADS.search(part)) + 0.45 * bool(ENDS.search(part)) + 0.2 * bool(FIXED.search(part)) - 0.4 * bool(ASIDES.search(part)) - 0.4 * open_
            score += 0.35 * min(1.0, max(0.0, _weight(part) + open_))
            if chat:
                after = [t for t in talk[i + 1:i + 4]]
                score += 0.4 * any(YES.search(t.text) and (t.who != s.who) or t.machine and MACHINE_YES.search(t.text) for t in after[:2])
                score += 0.2 * (not after or any("?" in t.text for t in after)) + 0.25 * (0 < i - asked <= 8)
                group = topic
            else:
                last = i + 1 == len(talk) or talk[i + 1].heading != s.heading
                score += 0.45 * (last and bool(s.heading)) + 0.15 * part.endswith((".", "।"))
                group = -1 - i
            if score < LIKELY:
                continue
            value, reason = _choice(part)
            subject = _subject(s.heading) if s.heading and not chat else _subject(question if question and 0 <= i - asked <= 14 else part)
            f = Find(subject, value, part[:300], s.who, s.at, at, round(score, 2), group, i, reason, ["maybe"])
            if any(part.casefold() in q or q in part.casefold() for q in quotes):
                continue
            if group not in best or score >= best[group][0] - 0.05 and chat:
                if group in best and score < best[group][0] + 0.35 and i - best[group][1].turn > 4:
                    found.append(best[group][1])  # the talk went on for long, so this may be about something else
                best[group] = (score, f)
    found += [f for _, f in best.values()]
    return sorted((f for f in found if f.start >= start_at), key=lambda f: f.start)


def find(text: str) -> list[Find]:
    """Every sentence that seems to settle something."""
    return read(text)[0]


def together(text: str, start_at: int, told: list[dict], ours: list[Find], more: list[dict] = ()) -> list[Find]:
    """What the hosted model found, with who said it and when. What only the rules found comes as "maybe"."""
    talk, out = said(text), []
    who = lambda start: next((s for s in reversed(talk) if s.start <= start), None)
    for n, x in enumerate(told):
        start = start_at + x["start"]
        by = who(start)
        why = [y["quote"] for y in more if y["kind"] == "why" and y["about"] == n and y["quote"] != x["quote"]]
        reason = _short(" ".join(why), 400) or _choice(x["quote"])[1]
        out.append(Find(x["subject"], x["value"], x["quote"], by.who if by else "", by.at if by else "", start, 1.0, reason=reason))
    apart = lambda f: all(f.start + len(f.quote) <= x.start or x.start + len(x.quote) <= f.start for x in out)
    rest = [f for f in ours if apart(f) and "maybe" not in f.flags]
    for f in rest:
        f.flags.append("maybe")
    for x in more:
        if x["kind"] != "why" and all(x["quote"] != f.quote for f in out):
            by = who(start_at + x["start"])
            subject = _short(("Ruled out: " if x["kind"] == "ruled_out" else "") + x["about"], 80)
            out.append(Find(subject, "", x["quote"], by.who if by else "", by.at if by else "", start_at + x["start"], 1.0,
                            type="fact" if x["kind"] == "ruled_out" else "question"))
    return sorted(out + rest, key=lambda f: f.start)


AIM = re.compile(r"(?i)\b(?:goal|aim|dream|want(?:s|ed)? to|need(?:s|ed)? to|need help|trying to|planning|plan to|(?:am|are|is|'m|'re) (?:making|building|opening|planning|writing|organi[sz]ing|moving)|chahiye|have to)\b")
NEXT = re.compile(r"(?i)\b(?:next|first (?:job|thing|task|step)|tomorrow|tonight|today i|so now|kal|naale|then i|first tickets|will start|start with)\b")


def ends(text: str) -> tuple[str, str]:
    """What a person said early about the goal, and late about the next step. Only a suggestion, in their own words. May be empty."""
    turns = [s for s in said(text) if not MACHINE.match(s.who) and not s.machine]
    own = [part for s in turns for _, part in _sentences(s) if len(part) <= LONGEST]
    goal = next((x for x in own[:12] if AIM.search(x) and "?" not in x), "")
    if 0 < len(goal.split()) < 9:  # "I need help." says little without the rest of that message
        goal = next((s.text for s in turns if goal in s.text), goal)
    then = next((x for x in reversed(own[-14:]) if NEXT.search(x) and "?" not in x and len(x.split()) > 3), "")
    return _short(goal, 300), _short(then, 300)


def doubtful(text: str, start_at: int = 0) -> list[Find]:
    """Sentences that may settle something, but not clearly enough for plain rules. Only a model looks at them."""
    return [f for f in _every(text, MAYBE) if f.score < ENOUGH and f.start >= start_at]


def read(text: str, start_at: int = 0) -> tuple[list[Find], list[str]]:
    """What the text settles from start_at on. What is before that is only context. Also the quotes in the context that
    are no longer true, because people changed their mind after it."""
    every = _every(text)
    last = _latest(every) if any(f.who for f in every) else every
    return [f for f in last if f.start >= start_at], [f.quote for f in every if f.start < start_at and f not in last]


def _every(text: str, least: float = ENOUGH) -> list[Find]:
    talk = said(text)
    chat = any(s.who for s in talk)
    found: list[Find] = []
    question, asked, topic, topic_at = "", -99, 0, 0
    for i, s in enumerate(talk):
        parts = list(_sentences(s))
        for n, (at, part) in enumerate(parts):
            if part.rstrip("\"' )😅🙂").endswith("?") or "??" in part:
                if not s.machine and len(part) > 5:
                    question, asked, topic = part, i, topic + 1
                    topic_at = i
                continue
            if s.machine or s.skip or not 6 <= len(part) <= LONGEST:
                continue
            score = _weight(part)
            if chat and score > 0:
                if i - asked <= 6:
                    score += 0.3
                followers = [t for t in talk[i + 1:i + 3] if t.who != s.who and not t.machine]
                if any(YES.search(t.text) for t in followers):
                    score += 0.35
            elif not chat and score > 0 and s.heading:
                score += 0.1
            if score < least:
                continue
            value, reason = _choice(part)
            if s.heading and not chat:
                subject = _subject(s.heading)
            elif question and i - asked <= 14:
                subject = _subject(question)
            else:
                subject = _subject(part)
            found.append(Find(subject, value, part[:300], s.who, s.at, at,
                              round(score, 2), topic if chat else -1 - i, i, reason))
    return found


def _latest(found: list[Find]) -> list[Find]:
    """When people change their mind while talking about one question, only the last word counts."""
    from .matcher import ideas
    out: list[Find] = []
    for f in found:
        for old in reversed(out[-4:]):
            if f.turn - old.turn > 30:
                break
            same = old.topic == f.topic
            shared = {w for w in set(ideas(old.quote)) & set(ideas(f.quote)) if len(w) > 2 or w.isdigit()}
            if same and (shared and f.topic or TAKES_BACK.search(f.quote)) or len(shared) >= 1 and TAKES_BACK.search(f.quote) and f.topic - old.topic <= 3:
                out.remove(old)
                break
        out.append(f)
    return out
