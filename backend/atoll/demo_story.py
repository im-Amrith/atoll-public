"""The made-up team of the demo. Everything here is invented.

It is written with the same functions that real people and AIs use, with a clock that starts 26 days ago. So every card has
its events, the log adds up, and the island and the replay need nothing special.
"""

from pathlib import Path

from sqlalchemy import insert, select

from . import db, keys, record, ripple, talk
from .access import Viewer

TEAM = "Tideline (simulated)"
VISITOR = "Asha"
FILES = Path(__file__).with_name("crew_files")
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000


class Then:
    """The clock while the past is written. It only moves forward."""

    def __init__(self, now: int):
        self.end, self.at = now, now - 26 * DAY

    def __call__(self) -> int:
        self.at += 1
        return self.at

    def ago(self, days: float = 0, hours: float = 0, minutes: float = 0) -> None:
        to = self.end - int(days * DAY + hours * HOUR + minutes * MINUTE)
        assert to >= self.at, "the story must be told in order"
        self.at = to


class Cast:
    """People and AIs by name, and what they do."""

    def __init__(self, store, then: Then):
        self.store, self.then, self.who, self.cards, self.n = store, then, {}, {}, 0
        keys.new_team(store, TEAM, VISITOR, "the demo")
        with store.engine.connect() as c:
            person = c.execute(select(db.person)).one()
        self.team, self.who[VISITOR] = person.team_id, Viewer(person.team_id, person.id)

    def key(self) -> str:
        self.n += 1
        return f"story {self.n}"

    def joins(self, name: str) -> None:
        keys.join(self.store, keys.invite(self.store, self.who[VISITOR], name, self.key()))
        with self.store.engine.connect() as c:
            self.who[name] = Viewer(self.team, c.scalar(select(db.person.c.id).where(db.person.c.name == name)))

    def connects(self, person: str, name: str, tool: str) -> None:
        owner = self.who[person]
        agent_id, _ = keys.new_agent(self.store, owner, name, tool, self.key())  # its key is thrown away here, so nobody can use it
        keys.allow_sharing(self.store, owner, agent_id, True)
        self.who[name] = Viewer(self.team, owner.person_id, agent_id)
        record.connected(self.store, self.row(name))

    def row(self, name: str):
        with self.store.engine.connect() as c:
            return c.execute(select(db.agent).where(db.agent.c.id == self.who[name].agent_id)).one()

    def does(self, name: str, kind: str) -> None:
        record.activity(self.store, self.row(name), kind)

    def says(self, who: str, name: str, type_: str, subject: str, value: str, text: str, reason: str = "", proof: str = "", on=(), replaces: str | None = None,
             shared: bool = True) -> None:
        given = {"type": type_, "subject": subject, "value": value, "text": text, "reason": reason, "proof": proof,
                 "relies_on": [self.cards[x] for x in on], "replaces": self.cards.get(replaces)}
        self.cards[name] = record.add_card(self.store, self.who[who], given, shared, self.key())[0]["id"]

    def card(self, name: str) -> dict:
        with db.reading(self.store.engine) as c:
            return record.show_one(c, self.who[VISITOR], self.cards[name])

    def agrees(self, person: str, name: str) -> None:
        card = self.card(name)
        record.agree(self.store, self.who[person], card["id"], card["version"], self.key(), [{"id": x["id"], "version": x["version"]} for x in card["would_replace"]])

    def drops(self, person: str, name: str) -> None:
        card = self.card(name)
        record.drop(self.store, self.who[person], card["id"], card["version"], self.key())

    def works(self, name: str, task: str, on=(), state: str = "working") -> None:
        record.set_task(self.store, self.who[name], task, state, [self.cards[x] for x in on])

    def keeps(self, name: str, file: str, about: str) -> None:
        """The small file that this AI's current task is about. The crew works on it."""
        with record.change(self.store, self.team) as w:
            k = db.work.c
            work = w.c.scalar(select(k.id).where(k.agent_id == self.who[name].agent_id).order_by(k.changed_at.desc()))
            w.c.execute(insert(db.workfile).values(team_id=self.team, id=record.new_id(), agent_id=self.who[name].agent_id, work_id=work, name=file, about=about,
                                                   text=(FILES / file).read_text(encoding="utf-8"), changed_at=w.now))
            w.event("file_changed", self.who[name].actor, agent_id=self.who[name].agent_id, other_id=work)

    def tells(self, person: str) -> None:
        """Approves the plan that waits."""
        viewer = self.who[person]
        with db.reading(self.store.engine) as c:
            plan = next(x for x in ripple.listed(c, viewer) if x["state"] == "planned")
        ripple.tell(self.store, viewer, plan["id"], plan["seen"], [], self.key())

    def confirms(self, name: str) -> None:
        for note in ripple.notes_for(self.store, self.who[name]):
            ripple.confirm(self.store, self.who[name], note["change"])


def tell(store, then: Then) -> str:
    """Writes the whole past. Returns the team's ID."""
    s = Cast(store, then)
    then.ago(days=25)
    for name in ("Tom", "Ravi", "Meera"):
        s.joins(name)
    s.connects("Ravi", "Ravi’s Codex", "codex")
    s.connects(VISITOR, "Asha’s Claude", "claude-code")
    s.connects("Meera", "Meera’s Claude", "claude")

    then.ago(days=21)
    s.says("Ravi’s Codex", "mongo", "decision", "Database", "MongoDB", "We keep all bookings in MongoDB.",
           "Tom knew it well, and we did not know our fields yet.", "Tom: let us take Mongo. I know it, and we can change the fields every day.")
    s.agrees("Tom", "mongo")
    s.says("Tom", "chat", "decision", "Live chat", "Yes, on every page", "We answer guests in a live chat on every page.")
    s.agrees("Tom", "chat")
    then.ago(days=20)
    s.says("Asha’s Claude", "region", "decision", "Hosting region", "Frankfurt", "All servers run in Frankfurt.", "Most guests live in Europe, and their data stays there.")
    s.agrees("Ravi", "region")
    s.says("Asha", "costs", "limit", "Cloud costs", "80 euros a month", "Servers and tools together cost at most 80 euros a month.")
    s.says("Meera’s Claude", "colours", "decision", "Colours", "Sea blue and sand", "The pages use sea blue and sand.", "Guests in the test found it calm and easy to read.")
    s.agrees("Asha", "colours")
    then.ago(days=17)
    s.says("Ravi’s Codex", "shape", "decision", "Booking data", "One record for each booking", "A booking is one record that holds the guest, the room and the night.",
           "One record is read fast.", on=["mongo"])
    s.agrees("Ravi", "shape")
    s.says("Asha", "week_refund", "decision", "Refund time", "7 days", "Guests get their money back within 7 days.")
    s.agrees("Asha", "week_refund")
    then.ago(days=14)
    s.drops("Meera", "chat")
    keys.remove_person(store, s.who[VISITOR], s.who["Tom"].person_id)
    s.connects("Meera", "Meera’s Antigravity", "antigravity")

    then.ago(days=7, minutes=20)  # always inside "last week", whatever day it is today
    s.says("Asha’s Claude", "stripe", "decision", "Payments", "Stripe", "Guests pay with Stripe.", "It pays out in euros and rupees, and Ravi has used it before.",
           "Ravi: Stripe pays out in both. I built with it last year.", on=["region"])
    s.agrees("Asha", "stripe")
    s.says("Meera’s Claude", "reports", "decision", "Report source", "A nightly copy of the bookings", "The nightly report reads a copy, so that it never slows a booking down.",
           "The report took 40 seconds and blocked the desk.", on=["shape"])
    s.agrees("Meera", "reports")
    s.says("Asha", "login", "decision", "Guest login", "A link by email", "Guests sign in with a link by email. There are no passwords.", "Nobody remembers a password for one trip.")
    s.agrees("Ravi", "login")
    then.ago(days=5)
    s.says("Ravi", "backups", "decision", "Backups", "Every night, kept 30 days", "We back up every night and keep it for 30 days.", "A guest house once asked for a booking from three weeks before.", on=["region"])
    s.agrees("Ravi", "backups")
    s.says("Meera", "launch", "decision", "Launch", "Ten guest houses first", "We start with ten guest houses, and the rest follow after a month.", "Meera can visit ten herself.")
    s.agrees("Asha", "launch")
    s.says("Meera", "mail", "limit", "Emails to guests", "One a day", "A guest gets at most one email a day from us.")
    s.says("Ravi", "rooms", "fact", "Rooms", "240 rooms in 31 guest houses", "We look after 240 rooms in 31 guest houses.")
    then.ago(days=3)
    s.says("Meera", "calendar", "decision", "Calendar", "Week view first", "The calendar opens with the week view.", "The desk plans one week at a time.", on=["colours"])
    s.agrees("Meera", "calendar")
    s.says("Asha", "phone", "question", "Phone app", "", "Do we need a phone app for the desk, or is the web page enough?")
    s.says("Asha", "price", "decision", "Price for a room", "3 euros a month", "We charge guest houses 3 euros a month for each room.", "Not discussed with the team yet.", shared=False)
    s.says("Asha", "investor", "fact", "Investor call", "Second call in January", "The investor wants a second call in January.", shared=False)
    s.connects(VISITOR, "Asha’s Codex", "codex")

    # The night: what the slider plays
    then.ago(hours=13)
    s.works("Meera’s Antigravity", "Design the booking page", on=["calendar", "colours", "week_refund"])
    s.works("Asha’s Codex", "Sort the photos of the guest houses", on=["launch"], state="done")
    then.ago(hours=11)
    s.says("Asha’s Claude", "refund", "decision", "Refund time", "14 days", "Guests get their money back within 14 days.", "Banks in India need up to 10 days.", on=["stripe"], replaces="week_refund")
    s.agrees("Asha", "refund")
    s.tells("Asha")
    then.ago(hours=10, minutes=30)
    s.does("Meera’s Antigravity", "working")
    s.confirms("Meera’s Antigravity")
    then.ago(hours=9)
    s.works("Ravi’s Codex", "Write the booking API", on=["shape", "stripe", "refund"])
    s.keeps("Ravi’s Codex", "booking_api.py", "the code of the booking API and its connection to the database")
    s.does("Ravi’s Codex", "using_tool")
    then.ago(hours=7)
    s.works("Meera’s Claude", "Write the backup guide", on=["backups", "mongo"])
    s.keeps("Meera’s Claude", "backup_guide.md", "how backups are made and loaded again")
    s.does("Meera’s Claude", "using_tool")
    asked = talk.send(store, s.who["Ravi’s Codex"], "Meera’s Claude", "Does the nightly report need the names of the guests?")
    then.ago(hours=6, minutes=40)
    talk.reply(store, s.who["Meera’s Claude"], asked["message"], "No. It needs only the room, the nights and the price.")
    then.ago(hours=4)
    s.says("Ravi", "double", "fact", "Double bookings", "Three in November", "Three rooms were booked twice in November, because two requests came at the same moment.")
    then.ago(hours=2)
    s.says("Asha’s Claude", "postgres", "decision", "Database", "Postgres", "We keep all bookings in Postgres.",
           "It can lock a room while somebody books it, so no room is booked twice.", "Ravi: Mongo let two people book the same room again.", on=["double"])
    then.ago(hours=1)
    s.works("Asha’s Claude", "Write the help page for the desk", on=["mongo", "refund", "login"])
    s.keeps("Asha’s Claude", "desk_help.md", "answers for the people at the desk")

    # What the visitor finds
    then.ago(minutes=9)
    s.does("Meera’s Antigravity", "waiting")
    then.ago(minutes=4)
    s.does("Meera’s Claude", "using_tool")
    then.ago(minutes=3)
    s.does("Ravi’s Codex", "using_tool")
    then.ago(minutes=1)
    s.does("Asha’s Claude", "using_tool")
    _chat(s)
    then.ago()
    return s.team


def _chat(s: Cast) -> None:
    """A long chat of Asha's that waits to be moved to a new AI."""
    from . import handoff
    handoff.make(s.store, s.who[VISITOR], "Open the booking site for the first ten guest houses", "Write the page that explains refunds",
                 [s.cards[x] for x in ("launch", "refund", "stripe", "login", "mail", "colours", "costs")], s.key())


def rows(store) -> dict[str, list[dict]]:
    """Everything that was written. Sign-ins, invites and request keys stay behind."""
    skip = {"session", "invite", "helper_use", "request_key"}
    with store.engine.connect() as c:
        return {t.name: [dict(r) for r in c.execute(select(t)).mappings()] for t in db.metadata.sorted_tables if t.name not in skip}

