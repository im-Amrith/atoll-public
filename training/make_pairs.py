"""Makes practice pairs of cards that disagree or do not, to train a small model on Atoll's unclear disagreements.

    python training/make_pairs.py        writes training/pairs.jsonl. Costs nothing and sends nothing

Every row is made here from lists of made-up choices. The pairs in eval/data are used only to leave out a row that
happens to hold one of their sentences, without showing it. The answer follows from how a pair is built, so no model labelled it.
"""

import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from atoll import hosted  # noqa: E402

# (names for the matter, choices that exclude each other, sentence)
CHOICES = [
    (("Database", "Where data is stored", "Main data store"), ("Postgres", "MySQL", "MongoDB", "Firestore"), "We keep the app's data in {}."),
    (("Hosting", "Where the server runs", "Cloud provider"), ("Hetzner", "AWS", "Azure", "Fly.io"), "The server runs on {}."),
    (("Mobile framework", "Phone app", "How we build the app"), ("Flutter", "React Native", "Kotlin", "Ionic"), "The phone app is written in {}."),
    (("Payment provider", "Taking payments", "Checkout payments"), ("Razorpay", "Stripe", "PayU", "Cashfree"), "Customers pay through {}."),
    (("Team chat", "Where we talk", "Messages at work"), ("Slack", "Discord", "Zulip", "Teams"), "Work talk happens in {}."),
    (("Task board", "Tracking work", "To-do list"), ("Linear", "Trello", "Asana", "Notion"), "Tasks are tracked in {}."),
    (("Main font", "Typeface", "Font on the site"), ("Inter", "Poppins", "Lato", "Mukta"), "All pages use {}."),
    (("Email sender", "Sending mail", "Mail service"), ("Postmark", "SendGrid", "Mailgun", "Amazon SES"), "Mail to customers goes out through {}."),
    (("Courier", "Delivery partner", "Who ships orders"), ("Delhivery", "Blue Dart", "India Post", "DTDC"), "Orders are shipped with {}."),
    (("Sign-in", "How people log in", "Login method"), ("Email link", "Phone code", "Password", "Google account"), "People sign in with this: {}."),
    (("Packaging", "Box material", "What we pack in"), ("Paper boxes", "Cloth bags", "Tin boxes", "Reused cartons"), "Every order is packed in {}."),
    (("Release day", "When we ship", "Day of release"), ("Tuesday", "Wednesday", "Thursday", "Monday"), "New versions go out every {}."),
    (("Main colour", "Brand colour", "Colour of the logo"), ("Teal", "Orange", "Maroon", "Navy"), "The brand colour is {}."),
    (("Office lunch", "Food at work", "Lunch supplier"), ("Annapurna Mess", "Green Leaf", "Home tiffin", "Udupi Cafe"), "Lunch comes from {}."),
    (("Language of the server", "Backend language", "Server code"), ("Python", "Go", "Java", "Elixir"), "The server is written in {}."),
    (("Workshop venue", "Place for the workshop", "Where we meet in June"), ("Kochi", "Pune", "Jaipur", "Mysuru"), "The June workshop is in {}."),
]
# (names, unit, numbers, sentence)
NUMBERS = [
    (("Refund time", "Refund window", "Days to return"), "{} days", (7, 10, 14, 30, 45), "Customers can return an item within {}."),
    (("Trial length", "Free trial", "Trying it for free"), "{} days", (7, 14, 21, 30), "The free trial lasts {}."),
    (("Monthly price", "Price of the plan", "Subscription price"), "₹{} a month", (199, 299, 499, 799, 999), "The basic plan costs {}."),
    (("Support reply time", "Answering customers", "First reply"), "{} hours", (2, 4, 8, 24, 48), "We answer every customer within {}."),
    (("Backup age", "Keeping backups", "How long backups stay"), "{} days", (15, 30, 60, 90), "Backups are kept for {}."),
    (("Discount for students", "Student offer", "Student price"), "{}% off", (10, 20, 25, 40, 50), "Students get {}."),
    (("Meeting length", "Weekly call", "Length of the Monday call"), "{} minutes", (15, 30, 45, 60), "The Monday call takes {}."),
    (("Notice period", "Leaving the team", "Notice before leaving"), "{} weeks", (2, 4, 6, 8), "Someone who leaves tells us {} before."),
    (("Photos per listing", "Pictures of a product", "Number of photos"), "{} photos", (3, 5, 8, 10), "Every listing shows {}."),
]
# (limit names, limit sentence, choice names, choice sentence, unit, numbers)
LIMITS = [
    (("Hosting budget", "Cloud spend"), "Hosting may cost at most {} a month.", ("Server plan", "Bigger server"), "We take the server that costs {} a month.", "₹{}", (2000, 3500, 5000, 8000, 12000)),
    (("File size", "Largest upload"), "An upload may be at most {}.", ("Video uploads", "Clip size"), "Customers can upload clips of {}.", "{} MB", (10, 25, 50, 100, 250)),
    (("Event budget", "Spend on the event"), "The launch event may cost at most {}.", ("Launch hall", "Hall for the launch"), "We book the hall for {} for the launch event.", "₹{}", (15000, 25000, 40000, 60000)),
    (("Page weight", "Size of a page"), "A page may load at most {}.", ("Home page video", "Film on the home page"), "The home page loads a film of {}.", "{} MB", (1, 2, 4, 6, 9)),
    (("Working hours", "Hours in a week"), "Nobody works more than {} a week.", ("Support shifts", "Shift plan"), "Each support person works {} a week.", "{} hours", (30, 36, 40, 45, 50)),
]
RULES = [
    (("Working from home", "Remote work"), "People may work from home on any day.", "Allowed", "Everybody comes to the office on every working day.", "Not allowed"),
    (("Cash on delivery", "Paying at the door"), "Customers can pay in cash at the door.", "Yes", "We take no cash at the door.", "No"),
    (("Customer data in tests", "Real data for testing"), "Tests may use real customer data.", "Allowed", "Real customer data never goes into tests.", "Never"),
    (("Ads in the app", "Showing ads"), "The app shows ads to free users.", "Yes", "The app never shows ads to anybody.", "None"),
    (("Merging code", "Code review"), "Everyone can merge their own code without a review.", "No review needed", "No code is merged before another person has read it.", "Always reviewed"),
    (("Pets in the office", "Dogs at work"), "Dogs are welcome in the office.", "Welcome", "No animals in the office.", "Not allowed"),
    (("Gift wrapping", "Wrapping presents"), "Gift wrapping is free.", "Free", "Gift wrapping costs ₹40 for each item.", "₹40"),
    (("Weekend work", "Working on Sundays"), "Nobody is asked to work on Sundays.", "None", "The support team works every Sunday.", "Every Sunday"),
    (("Recording calls", "Call recordings"), "All customer calls are recorded.", "Always", "Customer calls are never recorded.", "Never"),
    (("Publishing prices", "Prices on the website"), "Prices are shown on the website.", "Shown", "Prices are given only on request, never on the website.", "Hidden"),
]
PEOPLE = ("Anu", "Farhan", "Divya", "Joseph", "Leela", "Imran", "Nisha", "Tomas")
JOBS = ("Paying invoices", "Answering press", "Approving designs", "Ordering stock", "Hiring", "Running the newsletter", "Checking translations", "Keeping the keys")
PLACES = (("in India", "in Nepal"), ("for the web shop", "for the wholesale shop"), ("in test", "in production"), ("until March", "from April on"),
          ("for new customers", "for old customers"), ("at the Kochi office", "at the Pune office"))
REASONS = ("", "", "", "It costs less.", "The team knows it well.", "Customers asked for it.", "The old way took too long.", "The auditor wants it.", "It worked last year.")
DETAILS = ("The contract is in the shared folder.", "Farhan keeps the account.", "We look at this again in June.", "It took us two weeks to choose.", "The invoice comes on the first of the month.")
AGAIN = ("As agreed: {}", "Settled. {}", "{} That stays.", "To confirm: {}", "Reminder: {}")


def card(r, subject, value, text, kind="decision", reason=True):
    return {"type": kind, "subject": subject, "value": value, "text": text, "reason": r.choice(REASONS) if reason else ""}


def place(text, where):
    return text.rstrip(".") + " " + where + "."


def pair(r) -> tuple[str, dict, dict, bool]:
    kind = r.choice(DISAGREE if r.random() < 0.5 else FINE)
    names, options, line = r.choice(CHOICES)
    a, b = r.sample(options, 2)
    s, t = r.choice(names), r.choice(names)
    num, unit, many, says = r.choice(NUMBERS)
    x, y = (unit.format(n) for n in r.sample(many, 2))
    if kind == "other choice":
        return kind, card(r, s, a, line.format(a)), card(r, t, b, line.format(b)), True
    if kind == "other number":
        return kind, card(r, r.choice(num), x, says.format(x)), card(r, r.choice(num), y, says.format(y)), True
    if kind in ("limit broken", "limit kept"):
        ln, ls, cn, cs, u, ns = r.choice(LIMITS)
        low, high = sorted(r.sample(ns, 2))
        most, used = (low, high) if kind == "limit broken" else (high, low)
        if kind == "limit kept" and r.random() < 0.2:
            used = most
        return (kind, card(r, r.choice(ln), u.format(most), ls.format(u.format(most)), "limit"), card(r, r.choice(cn), u.format(used), cs.format(u.format(used))),
                kind == "limit broken")
    if kind == "yes and no":
        ns, yes, v, no, w = r.choice(RULES)
        return kind, card(r, r.choice(ns), v, yes), card(r, r.choice(ns), w, no), True
    if kind == "other person":
        job, (p, q) = r.choice(JOBS), r.sample(PEOPLE, 2)
        return kind, card(r, job, p, f"{p} alone is in charge of this: {job.lower()}."), card(r, job, q, f"{q} alone is in charge of this: {job.lower()}."), True
    if kind == "same place, other choice":
        w = r.choice(r.choice(PLACES))
        return kind, card(r, s, a, place(line.format(a), w)), card(r, t, b, place(line.format(b), w)), True
    if kind == "same in other words":
        return kind, card(r, s, a, line.format(a)), card(r, t, a, r.choice(AGAIN).format(line.format(a))), False
    if kind == "same number":
        return kind, card(r, r.choice(num), x, says.format(x)), card(r, r.choice(num), x, r.choice(AGAIN).format(says.format(x))), False
    if kind == "other place or time":
        w, v = r.sample(r.choice(PLACES), 2)
        if r.random() < 0.5:
            return kind, card(r, s, a, place(line.format(a), w)), card(r, s, b, place(line.format(b), v)), False
        n = r.choice(num)
        return kind, card(r, n, x, place(says.format(x), w)), card(r, n, y, place(says.format(y), v)), False
    if kind == "adds a detail":
        return kind, card(r, s, a, line.format(a)), card(r, t, a, r.choice(DETAILS), "fact"), False
    if kind == "yes twice":
        ns, yes, v, no, w = r.choice(RULES)
        z, val = r.choice(((yes, v), (no, w)))
        return kind, card(r, ns[0], val, z), card(r, ns[1], val, r.choice(AGAIN).format(z)), False
    if kind == "other jobs":
        (j, k), (p, q) = r.sample(JOBS, 2), r.sample(PEOPLE, 2)
        return kind, card(r, j, p, f"{p} alone is in charge of this: {j.lower()}."), card(r, k, q, f"{q} alone is in charge of this: {k.lower()}."), False
    names2, options2, line2 = r.choice([c for c in CHOICES if c[0] != names])
    c = r.choice(options2)
    return "other matter", card(r, s, a, line.format(a)), card(r, r.choice(names2), c, line2.format(c)), False


DISAGREE = ("other choice", "other number", "limit broken", "yes and no", "other person", "same place, other choice")
FINE = ("same in other words", "same number", "other place or time", "limit kept", "adds a detail", "yes twice", "other jobs", "other matter")


def main(most: int = 2000) -> None:
    r, rows, seen, kinds = random.Random(20261230), [], set(), Counter()
    taken = {json.loads(line)[k]["text"] for f in (ROOT / "eval" / "data").glob("*/clashes.jsonl") for line in f.read_text(encoding="utf-8").splitlines() for k in "ab"}
    while len(rows) < most:
        kind, a, b, disagree = pair(r)
        a, b = (a, b) if r.random() < 0.5 else (b, a)
        words = hosted.pair_words(*({k: x[k] for k in ("type", "subject", "value", "text")} for x in (a, b)))
        if words in seen or a["text"] in taken or b["text"] in taken:
            continue
        seen.add(words)
        kinds["disagree" if disagree else "fine", kind] += 1
        rows.append({"prompt": hosted.JUDGE_RULES + " " + hosted.NOTE + "\n\n" + words, "completion": json.dumps({"answer": "disagree" if disagree else "fine"})})
    (ROOT / "training" / "pairs.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    print(len(rows), "rows,", sum(len(x["prompt"]) for x in rows) // 4, "tokens or so")
    for (truth, kind), n in sorted(kinds.items()):
        print(f"{n:5} {truth:9}{kind}")


if __name__ == "__main__":
    main()
