"""How alike two texts are when their words differ. It only suggests. Only a person can join two subjects."""

import re
from functools import lru_cache

from .subjects import WORDS as SPELLINGS, _single, _words, subject_key

# One line for each idea. The first word stands for all of them. Words, or phrases of several words.
IDEAS = """
database | db, data store, datastore, where we store data, data storage, डेटाबेस, ഡാറ്റാബേസ്, डाटाबेस
hosting | host, server, servers, cloud provider, cloud, deploy, deployment, where we run, सर्वर, होस्टिंग, സെർവർ, ഹോസ്റ്റിംഗ്, where the site runs, where it runs, where the app runs, runs on, infra provider
payment | payments, pay gateway, payment gateway, checkout, collect money, billing gateway, paise lena, भुगतान, पेमेंट, പേയ്മെന്റ്, പേയ്‌മെന്റ്, pay online, pay us, accept money, take money, take payments, collect payments, paisa lena, paise lene, card payments, pay, pays, paid, paying
invoice | bill, bills, billing, invoicing, gst bill, बिल, ഇൻവോയ്സ്, ബിൽ
login | signin, sign in, log in, logon, auth, authentication, लॉगिन, ലോഗിൻ
signup | registration, register, onboarding form, sign up
password | passcode, पासवर्ड, പാസ്‌വേഡ്
leave | holiday, holidays, vacation, time off, pto, chhutti, chutti, छुट्टी, छुट्टियां, avadhi, അവധി, ലീവ്, chuttiyan, avadhikal, leaves, paid leave
salary | wages, payroll, compensation, stipend, वेतन, सैलरी, tankhwah, shambalam, ശമ്പളം, pay day, payday, tankha, tankhwa, shampalam, salaries, sambalam, earning, earnings
price | pricing, cost, costs, fee, fees, charge, charges, rate, rates, tariff, daam, keemat, कीमत, दाम, vila, വില, price of, amount to pay, cost of
discount | offer, coupon, promo, concession, छूट, ഡിസ്കൗണ്ട്, കിഴിവ്, first order offer, referral bonus, referral, referrals, kizhivu
refund | money back, return money, रिफंड, റീഫണ്ട്
delivery | shipping, courier, shipment, logistics, डिलीवरी, ഡെലിവറി, കൊറിയർ, deliver, delivers, delivering, dispatch, send parcels, drop off, rider, riders, delivery boy, delivery partner, courier company, ship orders
packaging | packing, box, boxes, carton, पैकेजिंग, പാക്കേജിംഗ്, wrap orders, wrap orders in, wrapping
supplier | vendor, provider, partner, seller, सप्लायर, വെണ്ടർ
customer | client, clients, buyer, buyers, consumer, ग्राहक, grahak, ഉപഭോക്താവ്, കസ്റ്റമർ, users, user, subscriber, subscribers, shoppers, guest, guests, यूज़र, ഉപയോക്താവ്
support | helpdesk, help desk, customer care, customer service, सहायता, സപ്പോർട്ട്, support hours, when support is open, complaints, complaint, shikayat, शिकायत, പരാതി, escalation
chat | messaging, messenger, im, instant messaging, talk to each other, चैट, ചാറ്റ്, team chat, internal messages, group chat, whatsapp group, slack channel
meeting | standup, stand up, sync, call, catchup, catch up, daily, scrum, बैठक, मीटिंग, യോഗം, മീറ്റിംഗ്, weekly call, team call, weekly meeting, all hands, retro, retrospective
office | workspace, coworking, co working, workplace, दफ्तर, ऑफिस, ഓഫീസ്
remote | work from home, wfh, home working, hybrid
hiring | recruitment, recruiting, hire, recruit, bharti, भर्ती, നിയമനം, റിക്രൂട്ട്മെന്റ്
intern | interns, internship, trainee, इंटर्न, ഇന്റേൺ
logo | brand mark, emblem, लोगो, ലോഗോ
color | colour, colors, colours, palette, theme, रंग, niram, നിറം
font | typeface, typography, lettering, फ़ॉन्ट, ഫോണ്ട്
nda | non disclosure agreement, nondisclosure agreement, confidentiality agreement
onboarding | on boarding, joining process
name | naming, title, called, naam, नाम, peru, പേര്
homepage | home page, landing page
website | site, web site, webpage, वेबसाइट, വെബ്സൈറ്റ്
domain | web address, url, डोमेन, ഡൊമെയ്ൻ
app | application, mobile app, ऐप, ആപ്പ്
frontend | front end, ui framework, client side, web framework
backend | back end, server side, api framework, server programming, server language
language | programming language, lang, bhasha, भाषा, bhasha, ഭാഷ, languages, which language, bolna
translation | localisation, localization, languages supported, अनुवाद, പരിഭാഷ
email | mail, mails, newsletter, ईमेल, ഇമെയിൽ
notification | notifications, alert, alerts, push, reminder, reminders, सूचना, അറിയിപ്പ്
backup | backups, snapshot, snapshots, बैकअप, ബാക്കപ്പ്
monitoring | observability, uptime, error tracking, logs, logging, metrics, crash reporting, crash reports, error monitoring, error reports, bug reports, crashes
analytics | tracking, usage stats, statistics, reporting tool, एनालिटिक्स
test | testing, tests, qa, quality check, टेस्ट, ടെസ്റ്റ്
review | code review, pr review, approval, approvals, sign off, समीक्षा, ok a, has to ok, give the ok, manzoori, मंजूरी, permission, sign offs, signoff
release | launch, go live, going live, ship date, rollout, roll out, लॉन्च, ലോഞ്ച്, റിലീസ്, ship new versions, new versions, version, versions, ship new version, push to users, deploy day, release day, shipping day
deadline | due date, last date, cutoff, cut off, अंतिम तिथि, അവസാന തീയതി
date | तारीख, tareekh, തീയതി, theeyathi, theeyati, tithi, on which date, which date
time | timing, timings, hours, hour, slot, samay, समय, samayam, സമയം, time limit, period, duration, how long, how early, baje, manikku, मणि, बजे, മണി, മണിക്ക്
budget | spend, spending, money for, बजट, ബജറ്റ്
expense | expenses, reimbursement, reimbursements, claims, kharcha, खर्च, ചെലവ്
tax | gst, vat, taxes, कर, നികുതി, gst rate, tax rate
bank | banking, current account, बैंक, ബാങ്ക്, bank account, khata, खाता
accountant | ca, accounting, bookkeeping, accounts, लेखा, അക്കൗണ്ടന്റ്
insurance | mediclaim, health cover, cover, बीमा, ഇൻഷുറൻസ്
health | medical
laptop | laptops, computer, machine, hardware, device, लैपटॉप, ലാപ്ടോപ്പ്
repository | repo, code hosting, git host, source control, version control, रिपॉजिटरी
branch | branching, git flow, trunk, branches, branching strategy, git branching
documentation | docs, doc, wiki, knowledge base, notes, handbook, दस्तावेज़, ഡോക്യുമെന്റേഷൻ
task | tasks, issue tracker, bug tracker, project management, ticket, tickets, to do, todo, kanban
design | mockup, mockups, wireframe, wireframes, prototype, डिज़ाइन, ഡിസൈൻ
storage | file storage, files, uploads, object storage, bucket, स्टोरेज, സ്റ്റോറേജ്
security | encryption, protection, सुरक्षा, സുരക്ഷ
privacy | personal data, gdpr, dpdp, data protection, गोपनीयता, സ്വകാര്യത
retention | how long we keep, keep data, data deletion, delete old
license | licence, licensing, open source
contract | agreement, legal papers, करार, കരാർ
trial | free trial, free period, demo period, ट्रायल, ട്രയൽ
subscription | membership, सदस्यता, സബ്സ്ക്രിപ്ഷൻ
marketing | promotion, advertising, ads, ad, campaign, मार्केटिंग, മാർക്കറ്റിംഗ്
social | instagram, social media, सोशल, സോഷ്യൽ
event | conference, meetup, expo, कार्यक्रम, പരിപാടി
travel | trip, flights, offsite, off site, retreat, यात्रा, യാത്ര
food | lunch, meals, snacks, khana, खाना, bhakshanam, ഭക്ഷണം, dinner, breakfast, meal, tiffin, tiffins, lunches, khaana, oonu, ഊണ്, cook, cooked, cooking, cooks, kitchen, रसोई, അടുക്കള, पकाना, pakta
currency | money unit, mudra, मुद्रा, കറൻസി
limit | cap, maximum, max, ceiling, quota, सीमा, പരിധി, biggest, largest, highest, most allowed, at most, zyada se zyada
minimum | min, least, smallest, lowest, at least, kam se kam
size | length, dimensions, आकार, വലിപ്പം
owner | incharge, in charge, lead, responsible, zimmedar, जिम्मेदार, ചുമതല
team | teams, squad, टीम, ടീം
map | maps, location service, नक्शा, മാപ്പ്
search | find, lookup, खोज, തിരയൽ
cache | caching
queue | background jobs, job runner, worker
model | ai model, llm, language model, मॉडल, മോഡൽ
sms | text message, otp provider, text messages, otp, text customers
phone | mobile, handset, फोन, ഫോൺ
video | videos, reel, reels, वीडियो, വീഡിയോ
photo | photos, picture, pictures, image, images, फोटो, ഫോട്ടോ
staging | test server, pre production, preprod, uat
production | prod, live server
probation | trial period for staff, confirmation period
notice | notice period, resignation period, leaving early, announce leaving, before leaving, resign, quitting, quit
investor | investors, funding, fundraise, fundraising, vc, निवेशक, നിക്ഷേപകൻ
warranty | guarantee, वारंटी, വാറന്റി
stock | inventory, godown, warehouse, स्टॉक, സ്റ്റോക്ക്
prize | award, reward, winner, winners, gift, inaam, इनाम, സമ്മാനം
contest | competition, giveaway, quiz
menu | dishes, dish, items on offer, मेनू, മെനു
change | changes, badalna, badalne, badlna, maattam
ci | build and test, build server, continuous integration, build pipeline, pipeline
shirt | t shirt, tshirt, t shirts, tshirts, tee, merch, merchandise, swag, hoodie
print | printing, printer
material | stuff used, wrap, wrapping, bubble wrap, filler paper
interview | interviews, interview rounds, rounds, hiring rounds, साक्षात्कार, അഭിമുഖം
editor | ide, code editor
order | orders, ऑर्डर, ഓർഡർ
deposit | security deposit, security money, caution money, advance, जमा, ഡെപ്പോസിറ്റ്
purchase | purchases, buying, buy, procurement, spend approval, kharidna, खरीद, വാങ്ങൽ
oil | tel, तेल, എണ്ണ, enna
city | cities, town, shahar, शहर, nagaram, നഗരം, expand, expansion, expand next, new location, location, locations
founder | founders, cofounder, co founder
equity | shares, esop, stock options, vesting, ownership split
company | firm, startup, business
legal | lawyer, law firm, vakil, वकील, വക്കീൽ
api | endpoint, endpoints, rest, graphql
format | layout, structure
code | coding, source code, कोड, കോഡ്
style | formatting, linter, lint, code style, conventions
framework | library, libraries
experiment | ab test, a b test, trial run
survey | feedback, feedback form, nps, poll, सर्वे, സർവേ
target | goal, goals, okr, kpi, lakshya, लक्ष्य, ലക്ഷ്യം
roadmap | what we build next, next feature, next features, priorities, priority
feature | features, functionality, फीचर, ഫീച്ചർ
bug | bugs, defect, defects, issue, issues
incident | outage, downtime, on call, oncall, rota, pager
access | permissions, admin rights, admin, who can see, अनुमति
timezone | time zone, common hours, overlap hours, core hours, working hours, office hours, work timings, office timing, office timings, kaam ka samay, joli samayam
dress | uniform, dress code, clothes
camera | webcam
blog | articles, article, posts, post, content
press | media, news coverage, press release
slogan | tagline, motto, headline
icon | icons, favicon
loan | credit, borrow, उधार, വായ്പ
rent | lease, kiraya, किराया, വാടക
furniture | chairs, chair, desks, desk, tables
internet | wifi, broadband, इंटरनेट
vehicle | bike, bikes, van, scooter, scooters, truck, गाड़ी, വണ്ടി
fuel | petrol, diesel
quality | hygiene, cleaning, cleanliness, सफाई, ശുചിത്വം
allergy | allergies, allergen, nuts
vegetarian | veg, veggie, shakahari, शाकाहारी
water | paani, पानी, വെള്ളം
festival | त्योहार
return | returns, exchange, वापसी
cancel | cancellation, cancelling, skip, pause a subscription, रद्द, റദ്ദാക്കൽ
number | phone number, contact number, whatsapp number
day | days, din, dino, divasam, दिन, दिनों, ദിവസം, ദിവസങ്ങൾ
year | years, yearly, annual, annually, saal, साल, varsham, വർഷം, prativarsh
sick | ill, illness, sickness, medical leave, beemar, bimar, बीमार, അസുഖം
month | months, monthly, mahina, mahine, maasam, masam, महीने, महीना, മാസം, പ്രതിമാസം
week | weeks, weekly, hafta, hafte, हफ्ते, हफ्ता, aazhcha, azhcha, ആഴ്ച
diwali | deepavali, दिवाली, दीवाली, ദീപാവലി
onam | ഓണം, ओणम
contact | contacts, reach, sampark, संपर्क
""".strip()
# Words that say little about which decision it is.
GENERIC = set("""day year month week people team term terms policy rule tool choice option provider supplier system name type kind plan service company software app
platform format style process way method setup main default final new current standard official product
project general thing decision partner solution approach stack brand supported per for with number amount count
नीति नियम नियम कंपनी नीति ചട്ടം നയം kaun kya""".split())
FILLER = set("""सा सी से sa si se a an the our your my their his her its this that these those which what who whom whose when where why how
is are was were be been do does did done to of on in at by as or and not no it we you they i us them me he she from into
about there here should shall will would can could may might must have has had get got go going let lets keep kept today went took take after before
choose chose chosen pick picked decide decided decision decisions agree agreed final finalise finalised finalize finalized
settle settled confirm confirmed select selected want wanted need needed ne ka ke ki ko se mein me hai hain tha thi
the kya kaun kab kyun kyu kyon kaise kahan liye hua hui hue kiya karna karenge kar raha gaya gayi apna apne hum humne
hamara hamare tay faisla enthu enthanu entha evide eppo eppol eppozha ethu ethanu aaru aara engane enthinu enthukond namma
nammal nammude aanu aan undo undu vendi theerumanichu theerumanichath theerumanam cheythu cheyyan edutha eduthu
का के की को से में है हैं था थी थे क्या कौन कब क्यों कैसे कहाँ कहां लिए हुआ हुई हुए किया करना हम हमने हमारा हमारे तय फैसला फ़ैसला
पर और ने यह वह कौनसा कौनसी किस किसने എന്ത് എന്താണ് എന്തിന് എവിടെ എപ്പോൾ എപ്പോഴാണ് ഏത് ഏതാണ് ആര് ആരാണ് എങ്ങനെ എന്തുകൊണ്ട്
നമ്മൾ നമ്മുടെ ഞങ്ങൾ ഞങ്ങളുടെ ആണ് ആയിരുന്നു ഉണ്ടോ വേണ്ടി തീരുമാനിച്ചു തീരുമാനിച്ചത് തീരുമാനം ചെയ്തു
tell say said please again still now ever any all anyone someone everyone something record recorded reason because
just also than then so if up out over after before during since while much many long old only own new one two three enthokke ethokke ethra kitna kitne some use uses used using run runs running
work works working happens tarika tareeka तरीका तरीके तरीक़ा रीत രീതി way ways thing things people us per each every take takes
make makes made give gives given put puts allow allowed stop stopped start started called kaunsa kaunsi konsa wala wali
vaale vale milti milta milega hoga hogi honge aayegi aayega aata aati jaata jaati edukkum varum kodukkum cheyyum cheyyam cheyyunnath
मिलती मिलता मिलेगा होगा होगी होंगे ഏതൊക്കെ എന്തൊക്കെ ചെയ്യാം വരെ മുതൽ ആരൊക്കെ whn wat wht hw ennanu ennan ennu ethra ethrayanu aarokke evideyanu kitni kitne कितनी कितना कितने കितना എത്ര എന്നാണ് എന്ന് ഇന്നത്തെ aaj maximum_ times once""".split())
# Two subjects that differ in one of these are different decisions, however alike the rest is.
APART = [set(x.split()) for x in """staging production development local test
frontend backend
android ios web desktop
login signup
primary secondary backup
internal external public private
month year week daily quarterly
sick year casual maternity paternity
diwali onam christmas eid holi
gateway terms
basic pro premium enterprise team
material team
partner charge price
channel time
minimum maximum
junior senior
buy sell
start end
inbound outbound
free paid
morning evening
color font size name
logo website app packaging
customer supplier employee intern
email sms phone chat
salary budget price
india us europe germany dubai uk
kochi bangalore mumbai delhi pune chennai hyderabad berlin
photo video
read write
domestic international""".splitlines()]

IDEA: dict[str, str] = {}
PHRASES: list[tuple[str, str]] = []
for _line in IDEAS.splitlines():
    _main, _, _rest = _line.partition(" | ")
    for _one in [_main, *_rest.split(", ")]:
        _tidy = " ".join(_words(_one))
        if " " in _tidy:
            PHRASES.append((_tidy, _main))
        elif _tidy:
            IDEA.setdefault(_tidy, _main)
PHRASES.sort(key=lambda p: -len(p[0]))
_PHRASE = re.compile(r"(?<!\S)(?:" + "|".join(re.escape(p) for p, _ in PHRASES) + r")(?!\S)")
_PHRASE_IDEA = dict(PHRASES)
# Endings of Malayalam and Hindi words, so that "ഡാറ്റാബേസിന്റെ" is found as "ഡാറ്റാബേസ്".
ENDINGS = re.compile("(?:ിന്റെ|ിനെ|ിന്|ിൽ|ുടെ|യുടെ|യിൽ|യ്ക്ക്|ക്ക്|ത്തിന്റെ|ത്തിൽ|ത്തിന്|ങ്ങൾ|കൾ|ാണ്|ो|ों|ें|ां)$")


def _one_slip(a: str, b: str) -> bool:
    """One letter missing, added, changed, or two swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    i = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    x, y = a[i:], b[i:]
    return x[1:] == y[1:] or x[1:] == y or x == y[1:] or (x[:2] == y[:2][::-1] and x[2:] == y[2:])


@lru_cache(20_000)
def idea(word: str) -> str:
    """The word that stands for this one."""
    for form in (word, _single(word), SPELLINGS.get(word, word), SPELLINGS.get(_single(word), word)):
        if form in IDEA:
            return IDEA[form]
    if not word.isascii():
        for form in (ENDINGS.sub("", word), ENDINGS.sub("", word) + "്"):
            if form in IDEA:
                return IDEA[form]
        return ENDINGS.sub("", word) if len(ENDINGS.sub("", word)) > 4 else word
    for ending in ("ing", "ed"):
        if word.endswith(ending) and len(word) > len(ending) + 3:
            for form in (word[:-len(ending)], word[:-len(ending)] + "e"):
                if form in IDEA:
                    return IDEA[form]
    if len(word) >= 6 and word.isalpha() and word not in GENERIC:
        for known in IDEA:
            if len(known) >= 6 and known[0] == word[0] and _one_slip(word, known):
                return IDEA[known]
    return SPELLINGS.get(_single(word), _single(word))


@lru_cache(20_000)
def ideas(text: str) -> tuple[str, ...]:
    """What a text is about: one word for each idea, in order, without filler."""
    tidy = _PHRASE.sub(lambda m: _PHRASE_IDEA[m[0]], " ".join(_words(text)))
    return tuple(dict.fromkeys(idea(w) for w in tidy.split() if w not in FILLER))


@lru_cache(50_000)
def _threes(word: str) -> frozenset[str]:
    padded = f"  {word} "
    return frozenset(padded[i:i + 3] for i in range(len(padded) - 2))


@lru_cache(100_000)
def close(a: str, b: str) -> float:
    """1 for the same word, less for a similar spelling, 0 for another word."""
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 4 or a[0] != b[0] or a.isdigit() or b.isdigit():
        return 0.0
    x, y = _threes(a), _threes(b)
    alike = 2 * len(x & y) / (len(x) + len(y))
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)):
        alike = max(alike, 0.8)
    return 0.9 * alike if alike >= 0.6 else 0.0


def weight(word: str) -> float:
    return 0.35 if word in GENERIC else 1.0


def _set_apart(a: set[str], b: set[str]) -> bool:
    for group in APART:
        x, y = a & group, b & group
        if x and y and x != y:
            return True
    x, y = {w for w in a if w[0].isdigit()}, {w for w in b if w[0].isdigit()}
    return x != y


def alike(a: str, b: str) -> float:
    """How likely two subjects are the same decision, from 0 to 1."""
    x, y = ideas(a), ideas(b)
    if set(x) == set(y) or subject_key(a) == subject_key(b):
        return 1.0
    if not x or not y or _set_apart(set(x), set(y)):
        return 0.0
    left, found = list(y), 0.0
    lone_x = 0.0
    for word in x:
        best = max(left, key=lambda w: close(word, w), default=None)
        score = close(word, best) if best else 0.0
        if score:
            found += score * (weight(word) + weight(best)) / 2
            left.remove(best)
        else:
            lone_x += weight(word)
    lone_y = sum(weight(w) for w in left)
    total = found + (lone_x + lone_y) / 2
    score = found / total if total else 0.0
    if found < 0.6:  # only a word such as "policy" is shared
        score *= 0.5
    if lone_x >= 1 and lone_y >= 1:  # each says something that the other does not
        score *= 0.7
    return round(score, 3)


SUGGEST = 0.6


def named(text: str, cards) -> list:
    """The cards whose subject or choice this text names, best first. A single general word, such as "plan", names nothing."""
    words, exact, found = set(ideas(text)), set(_words(text)), []
    for card in cards:
        subject = [w for w in ideas(card.subject)]
        strong = sum(weight(w) for w in subject)
        by_subject = bool(subject) and strong >= 1 and all(w in words for w in subject)
        choice = [w for w in _words(card.value) if w not in FILLER]
        by_choice = 0 < len(choice) <= 4 and any(len(w) > 3 and w.isalpha() and weight(w) == 1 for w in choice) and all(w in exact for w in choice)
        if by_subject or by_choice:
            found.append((-(by_subject + by_choice), -strong, card))
    return [c for *_, c in sorted(found, key=lambda x: x[:2])]
