"""Finds passwords and codes that people say in ordinary sentences, in English, Hindi and Malayalam.

redact.py finds what looks like a key by itself. Here a word counts because of the words around it.
"sure" findings are always removed. "doubtful" ones are hidden only in imports, where a person can bring them back.
"""

import re
from bisect import bisect_left, bisect_right

# Words that say a password is near. Spelling mistakes such as "passwrod" count too.
PASSWORD = (r"(?<![\w-])(?:p[as]{2,4}w[ord]{2,5}s?|pass(?:code|phrase|key)?|pwd?|creds?|credentials?|log ?in|sign ?in|"
            r"unlock|wi-?fi|ssid|router|admin)(?![\w-])|"
            r"पासवर्ड|पासकोड|लॉगिन|लॉग ?इन|वाई-?फाई|राउटर|"
            r"പാസ്\u200c?\s?വേ[ഡർ]\w*|പാസ്\u200c?‌?വേഡ്|ലോഗിൻ|വൈ-?ഫൈ|റൂട്ടർ")
# The same without the words that only hint at one.
SAYS_PASSWORD = (r"(?<![\w-])(?:p[as]{2,4}w[ord]{2,5}|pass(?:code|phrase|key)?|pwd?|creds?|credentials?)(?![\w-])|"
                 r"पासवर्ड|पासकोड|പാസ്\S{0,2}വേ[ഡർ]\S*")
PHRASE = (r"(?:pass|login |log-in |secret |recovery |seed )phrase|\bmnemonic\b|\bseed (?:words|phrase)|\bwallet\b|"
          r"वाक्य|വാചകം|വാക്യം")
# Words that say a short number is a code. A bare "code" needs a door, a safe or the like in the sentence.
CODE = (r"(?<![\w-])(?:pin(?!\s?-?code)|puk|otp|mpin|passcode|(?:un)?lock(?!\s(?:the|in|it|down|this|that|a|an|our|your|my|to|all)\b)|locker|keypad|alarm|safe|combination)(?![\w-])|"
        r"पिन(?!\s?कोड)|ओटीपी|तिजोरी|लॉक|പിൻ(?!\s?കോഡ്)|ഒടിപി|ഒ\.?ടി\.?പി|സേഫ്|ലോക്ക്(?!\s?ചെയ്)|"
        r"(?<!\w)gate\s(?:pe|par|il|la|ka|ki|nte|inte|code)(?!\w)|(?:door|gate|locker|lift|entry|entrance)\s(?:pass)?code|"
        r"(?:दरवा|गेट|ताल|लॉकर)\S*\s[^\n]{0,20}?कोड|(?:വാതി|ഗേറ്റ|പൂട്ട|ലോക്കറ)\S*\s[^\n]{0,20}?കോഡ്")
SAY_IT = (r"(?<![\w-])(?:try|type|types|typing|enter|use|put|give|daal\w*|dal(?:o|kar|na)|likh\w*|dab\w+|adi(?:kk|ch)\w*|"
          r"kod(?:uth|ukk)\w*|njekk\w*|njek\w*)(?![\w-])|"
          r"डाल\S*|लिख\S*|दबा\S*|टाइप|घुमा\S*|അടി\S*|അമർ\S*|ടൈപ്പ്|ഉപയോഗി\S*|കൊടു\S*|തിരി\S*")

_password, _says_password, _phrase, _code, _say_it = (
    re.compile(f"(?i){p}") for p in (PASSWORD, SAYS_PASSWORD, PHRASE, CODE, SAY_IT))

WORD = re.compile(r"\S{1,200}")
EDGES = "\"'`“”‘’()[]{}<>,;:।"
# Things with letters, digits and signs in them that are not passwords.
HARMLESS = re.compile(
    r"(?i)^(?:\[?secret|removed\]?$|https?:|www\.|[\w.+-]+@[\w-]+\.[\w.-]+$|[@#][\w-]+$|\S*[/\\=<>|]\S*$|"
    r"v?\d+(?:[.,:-]\d+)*\w{0,3}$|[A-Z]{1,8}-?\d{1,6}$|\d+\w{1,3}$|"
    r"(?:ctrl|alt|shift|cmd)\+\S+$|[\w-]+\.(?:\w{2,4}|local|yaml|toml|json|html|example)(?::\d+)?$|"
    r"[\w.]+\(\)?\S*$|-\S*$|(?-i:\S*\$\{?[A-Z_]{3,}\S*$)|\S*sha\d+[:-]\S*$|\d{4}-\d\d-\d\d\S*$|"
    r"\S+\.(?:gguf|safetensors|jsonl|ipynb|lock|config|service|onrender|sqlite|properties)$|[0-9a-f]{7,40}$|[₹$€£]\S*$|\S*…\S*$|\S*\.\.\.\S*$|\*+$|x{4,}$|"
    r"(?:argon|sha|md|aes|rsa|ed|utf|base|oauth|ipv|http|tls|ssl|bcrypt|web|log|step|day|week|room|phase|sprint|"
    r"node|python|postgres|psql|sqlite|windows|win|mp|h|s|ec|k|q)-?\d+\w{0,6}$|[0-9]fa$|\d+(?:st|nd|rd|th)$)")
IDENTIFIER = re.compile(r"^(?:[A-Z0-9]+(?:_[A-Z0-9]+)+|[a-z0-9]+(?:_[a-z0-9]+)+|(?:[A-Z][a-z]+){3,}\d?|[a-z]+(?:[A-Z][a-z]+)+)$")
SIGN = re.compile(r"\w[@!#$%^&*?+~]\w|\w[!#$%^*](?=$)|^[!#$%^*]\w+[!#$%^*@]")
JOINED = re.compile(r"^(?:[^\W\d_]{3,}[._-]){1,5}(?:\d{1,6}|[^\W\d_]{3,})$")

COMMON = set("""a about account add admin after again all also always and any app are ask at auth back backup be because
before being broken but by can case change changed changes chat check choose code common contact correct could create
created default different do does done email empty encrypted enter everyone expire expired expires expiry failed field
file for forgot from generator generic get give given good google group hash hashed have here hidden hint how in
incorrect input into invalid is it item its just keep key know last late length less letter letters like link list local
lock log login logged logic long longer lost mail make manager may member members message minimum missing mobile must my
name need needed needs never new next no nobody none not nothing now number of off office old on once one only open
option or other our out owner page password passwords people person phone pin please policy printed private prompt
protected public put ready reminder remember required reset right rotate rotated rule rules safe same save saved screen
secret secure see send sent server set settings share shared short should show shown sign site small some somebody
someone something soon staging standup still store stored strength strong sync team tell temporary test that the their
them then there they thing this time to today together token tomorrow too true try type under unique unknown until
update updated use used user username users using valid value vault verify very via was we weak wait waiting web what
when where which who why wifi will with without word words work working works would wrong yes yesterday yet you your
hai hain ho hoga hogi tha thi the ka ke ki ko kya kar karo karna karke kiya mein me main pe par se aur ya nahi nahin
abhi phir fir bhi wala wali wale naya nayi purana bhool gaya gayi do de dena raha rahi rakha batao pata pooch poocho
sabko sab kisi koi ek yeh woh yahi hum tum aap mera meri tera apna badal badalna badla diya likha lagega chahiye
aanu alla und undo illa ennu ennanu entha enthaanu evide njan nammal ningal avan aval athu ithu puthiya pazhaya mathi
maati maatti maattanam maranu marannu paranju parayu ayakku ayakkamo venam venda cheyyu cheyyanam cheythu kazhinju
varunnilla kittunnilla ellarkkum aarkum innale naale ippo ini oru ella
figma canva github gitlab gmail google outlook slack zoom notion netflix hotstar jenkins postgres database vercel
render neon supabase aws azure stripe razorpay laptop printer hostel guest network android iphone windows linux
great thanks thank done nice super cool perfect wow sorry congrats hello hi yay finished fixed merged
cloudflare kubernetes doppler hardcoded simple random temporary leaked easy hard
chrome dashboard notebook notebooks warehouse localhost production autofocused bitwarden keepass lastpass instagram facebook whatsapp youtube
""".split())
ENDINGS = re.compile(r"(?i)(?:ed|ing|ings|tion|tions|able|ible|ary|ory|ment|ments|ness|ful|less|ous|ity|ally|ly|ance|"
                     r"ence|ive|ised|ized|word|words|unnu|unnilla|anam|ikkanam|unna|er|ers|or|ors|al|als|ate|ates|age|ages|ure|ures|ism|"
                     r"ist|ists|ship|hood|ward|wards|ic|ics|ies|ses|ent|ents|ant|ants|ize|ise|ify|body|thing|where|self|selves|"
                     r"side|line|lines|room|point|points|time|times|work|works|out|down|over|end|ends|date|dates)$")
AFTER_CODE = set("""hai hain aanu aan ennu then and for only quick quickly now please valid expires use enter dont hurry
jaldi vegam but not till until from with was that the this your you are dabana dabao daalo dalo likho laga kar thaa
njekkiyal adikku mathi maati pinne ini aakki aayi shared works""".split())
UNIT = re.compile(r"(?i)^\s*(?:ms|s|sec\w*|min\w*|h|hours?|days?|digits?|characters?|chars?|tokens?|times|users|people|"
                  r"metres?|meters?|seats|errors|requests|calls|lines|words|cards|rows|files|points|(?:a|per) (?:day|week|month|year)|%|kb|mb|gb|px|rs|rupees|am|pm|pages?|लोग|मिनट|अंक|अक्षर|രൂപ|മിനിറ്റ്|അക്ഷരം|തവണ)(?!\w)")
NUMBERED = re.compile(r"(?i)(?:number|no\.?|num|nos|room|order|bill|invoice|ticket|issue|error|line|port|flat|table|step|"
                      r"version|http|rs\.?|₹|\$|#|ref|id|नंबर|संख्या|कमरा|कमरे|നമ്പർ|റൂം|बिल|ബിൽ)[\s:.-]*$")
NUMBERS = re.compile(r"(?<![\w.,:/+₹$#-])(?:\d{4,8}|\d{3}[ -]\d{3}|\d{2}-\d{2}-\d{2})(?![\w:/-]|[.,]\d)")


def _core(match: re.Match) -> tuple[int, int, str]:
    """A word without the quotes and commas around it."""
    raw, start = match[0], match.start()
    left = len(raw) - len(raw.lstrip(EDGES + "/="))
    word = raw[left:].rstrip(EDGES)
    if word.endswith("."):
        word = word.rstrip("." + EDGES)
    return start + left, start + left + len(word), word


def _harmless(word: str) -> bool:
    return len(word) < 5 or bool(HARMLESS.match(word)) or word.casefold().strip("!?.") in COMMON


def _typed(word: str) -> bool:
    """Looks made up to be typed: Monsoon@24, chaiPeeLo99, Tota-Maina-5, lanternBoat."""
    if _harmless(word) or not re.search(r"[^\W\d_]", word):
        return False
    if re.fullmatch(r"[^\W\d_]+[!?]+", word):
        return len(word) > 7 and not ENDINGS.search(word.rstrip("!?")) and word[-1] != "?" and word[0].isupper()
    if SIGN.search(word):
        return not all(p.casefold() in COMMON for p in re.split(r"[^\w]+", word) if p)
    if IDENTIFIER.match(word) and not re.fullmatch(r"[a-z]+[A-Z][a-z]+", word):
        return False
    if re.search(r"\d", word):
        return bool(re.fullmatch(r"[\w.-]+", word)) and not re.fullmatch(r"[A-Z]+-?\d+", word)
    capitals = re.match(r"^(?:[A-Z][a-z]+)+(?:[._-](?:[A-Z][a-z]+)+)+$", word)
    return bool(re.fullmatch(r"[a-z]{3,}[A-Z][a-z]{2,}", word) or capitals and "-" not in word)


def _odd(word: str) -> bool:
    """A long word that is not an ordinary one: mangotreehouse, kattanchaaya."""
    return bool(re.fullmatch(r"[A-Za-z]{9,40}", word)) and word.casefold() not in COMMON \
        and not ENDINGS.search(word) and not IDENTIFIER.match(word)


def _near(places: list[tuple[int, int]], start: int, end: int, before: int, after: int) -> bool:
    """Is one of the places at most `before` characters before, or `after` characters after? They are in order."""
    i = bisect_right(places, start, key=lambda p: p[1])  # the last one that ends before the word
    if i and start - places[i - 1][1] <= before:
        return True
    i = bisect_left(places, end, key=lambda p: p[0])
    return i < len(places) and places[i][0] - end <= after


def _inside(places: list[tuple[int, int]], start: int, end: int) -> bool:
    i = bisect_right(places, start, key=lambda p: p[1])
    return i < len(places) and places[i][0] < end


def ordinary_word(word: str) -> bool:
    return word.casefold() in COMMON or bool(ENDINGS.search(word)) and len(word) > 5


def ordinary_number(text: str, start: int, end: int) -> bool:
    """A year, an amount, or a count of something: "4000 requests"."""
    if re.fullmatch(r"(?:19|20)\d\d", text[start:end]) and not re.search(r"(?i)(?:\bis|[:=]|pin|otp|code)\s*$", text[max(0, start - 12):start]):
        return True
    if UNIT.match(text[end:end + 20]) or NUMBERED.search(text[max(0, start - 14):start]):
        return True
    after = re.match(r"\s([a-z]{3,})", text[end:end + 30])
    return bool(after) and after[1] not in AFTER_CODE and (after[1] in COMMON or after[1].endswith("s")) \
        and "-" not in text[start:end]


def phrases(text: str) -> list[tuple[int, int]]:
    """Several words together: passphrase: seven quiet otters."""
    found = []
    for cue in _phrase.finditer(text):
        after = text[cue.end():cue.end() + 400]
        said = re.search(r"[\"“](?P<s>[^\"”\n]{8,200})[\"”]", after) or \
            re.search(r"^[^\n.]{0,60}?(?P<how>[:=]|\bis\b)\s*(?P<s>(?:[^\W\d_]\w{0,20}[ ,-]+){2,24}[^\W\d_]\w{0,20})", after)
        if said and (said.groupdict().get("how") != "is" or
                     sum(w.casefold() in COMMON for w in re.findall(r"\w+", said["s"])) <= 1):
            found.append((cue.end() + said.start("s"), cue.end() + said.end("s")))
    return found


def find(text: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Returns the sure and the doubtful places in the text."""
    sure: list[tuple[int, int]] = []
    doubtful: list[tuple[int, int]] = []

    def places(pattern: re.Pattern) -> list[tuple[int, int]]:
        return [m.span() for m in pattern.finditer(text)]

    hints, passwords, codes, says = (places(p) for p in (_password, _says_password, _code, _say_it))
    native = bool(re.search(r"[\u0900-\u097f\u0d00-\u0d7f]", text))

    for match in WORD.finditer(text):
        start, end, word = _core(match)
        if len(word) < 5 or _inside(passwords, start, end):
            continue
        typed = _typed(word)
        if typed:
            strong = bool(re.search(r"[^\W\d_][$^][^\W\d_]", word) or re.search(r"[^\W\d_]@[A-Z]", word)
                          and re.search(r"\d", word))
            if _near(passwords, start, end, 130, 45) or _near(hints, start, end, 45, 45) and SIGN.search(word) \
                    or strong or _near(hints, start, end, 45, 0) and text[:start].endswith(" / ") \
                    or _near(says, start, end, 6, 6) and SIGN.search(word) and re.search(r"[\d@]", word):
                sure.append((start, end))
            elif hints or SIGN.search(word) or says and re.search(r"\d|\W", word):
                doubtful.append((start, end))
        elif _odd(word):
            before, after = text[max(0, start - 60):start], text[end:end + 12]
            value = re.search(r"(?i)(?:\b(?:is|now|to|be)|[:=/(-]|(?<!\w)(?:pass|pw|pwd|password))\s*[\"'(“]?$", before)
            closes = re.match(r"(?i)[\"')”]?\s*(?:$|[,.;।\n)]|(?:hai|hain|aanu|aan|ennu|ennaanu|rakha|है|आहे|ആണ്|എന്ന)|all\b)", after)
            name = word[0].isupper() and word[1:].islower()  # Kubernetes, Priyadarshini
            if not name and _near(passwords, start, end, 60, 30) and (value and (closes or not native) or closes or native):
                sure.append((start, end))
            elif hints and (value or closes) and not name:
                doubtful.append((start, end))

    for match in NUMBERS.finditer(text):
        start, end = match.span()
        if ordinary_number(text, start, end):
            continue
        year = re.fullmatch(r"(?:19|20)\d\d", match[0])
        if _near(codes, start, end, *((12, 5) if year else (45, 30))):
            sure.append((start, end))
        elif not year and (codes or _near(passwords, start, end, 40, 20)):
            doubtful.append((start, end))

    sure += phrases(text)
    for run in re.finditer(r"(?<![\w-])[a-z]{3,8}(?: [a-z]{3,8}){11,23}(?![\w-])", text):  # a wallet's 12 to 24 words
        words = run[0].split()
        ordinary = sum(w in COMMON or w in ("and", "the", "are", "was", "has") for w in words)
        (sure if ordinary <= 2 and len(set(words)) >= 11 else doubtful if ordinary <= 3 else []).append(run.span())

    # "login? <word> and see", when the word itself is Hindi or Malayalam.
    if native and hints:
        for match in re.finditer(r"(?P<w>[\u0900-\u097f\u0d00-\u0d7f\u200c\u200d]{5,40})\s+"
                                 r"(?:डालकर|डालो|डालें|टाइप|लिखकर|(?:എന്ന്|എന്നു)\s*(?:അടി|ടൈപ്പ്|കൊടു))", text):
            if not _password.search(match["w"]) and not _code.search(match["w"]):
                doubtful.append(match.span("w"))
    if passwords or hints and says:
        for match in re.finditer(r"[\"“](?P<s>[^\"”\n]{5,80})[\"”]", text):
            if not match["s"].startswith(("<", "$", "{", "[")) and any(_core(w)[2].casefold() not in COMMON for w in WORD.finditer(match["s"])):
                doubtful.append(match.span("s"))
    return sure, doubtful
