"""Invites, personal keys, agent keys, PINs and sessions. Only hashes are stored.

Events are written through record.py.
"""

import hashlib
import hmac
import os
import re
import secrets
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress

from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from . import access, db, imports, record, ripple, when
from .access import Refused, Viewer, digest
from .record import Store, change, new_id, tidy

DAY = 86_400_000
INVITE_LIFE = 7 * DAY
SESSION_LIFE = 7 * DAY
PIN_LIFE = 30 * 60_000
PIN_TRIES = 5
PIN_WAIT = 15 * 60_000
PIN_COST = 2**14  # 16 MB and about 0.1 s of one fast CPU. Changing it makes every saved PIN wrong
PIN_LINE = 20  # requests that may wait for the slow hash at once. The server has 40 threads for everyone
SAY_AGAIN = 10 * 60_000  # how long a new key can be shown again to the very same request
TOOLS = ("claude-code", "claude", "codex", "antigravity", "other")


def _new(kind: str) -> str:
    return f"atl_{kind}_{secrets.token_hex(32)}"


def _personal_key(store: Store, *request: str) -> str:
    """The same request gives the same key, so an answer lost on its way can be given again. Without the server's
    secret and the request's own random key nobody can work it out. A short request key could be guessed, so then
    the new key is random and is shown only once."""
    return "atl_p_" + record.keyed(store.secret, "personal key", *request) if len(request[-1]) >= 20 else _new("p")


def _say_again(c, store: Store, key: str) -> str | None:
    """A new session, if this key was just made, nobody has used it to choose a PIN, and its answer was lost."""
    p, now = db.person.c, store.clock()
    person = c.execute(select(db.person).where(p.key_hash == digest(key), p.left_at.is_(None), p.pin_hash.is_(None))).first()
    return _start_session(c, person.team_id, person.id, now) if person else None


def _name(text: str) -> str:
    name = " ".join(tidy("name", text).split())
    if not name:
        raise Refused(422, "empty", "The name is empty. Write a name.")
    return name


# Sessions

def _start_session(c, team_id: str, person_id: str, now: int, life: int = SESSION_LIFE) -> str:
    c.execute(delete(db.session).where(db.session.c.expires_at <= now))
    token = _new("s")
    c.execute(insert(db.session).values(team_id=team_id, token_hash=digest(token), person_id=person_id,
                                        expires_at=now + life))
    return token


def sign_in(store: Store, key: str) -> str:
    with db.writing(store.engine) as c:
        p = db.person.c
        person = c.execute(select(db.person).where(p.key_hash == digest(key), p.left_at.is_(None))).first()
        if person is None:
            raise Refused(401, "wrong_key", "This key does not work. Check that you copied all of it. If you lost it, "
                                            "ask your team owner for a new invite.")
        return _start_session(c, person.team_id, person.id, store.clock())


def sign_out(store: Store, token: str) -> None:
    with db.writing(store.engine) as c:
        c.execute(delete(db.session).where(db.session.c.token_hash == digest(token)))


# Teams and people

def new_team(store: Store, team_name: str, person_name: str, request: str) -> tuple[str, str]:
    """Returns the owner's personal key and their session."""
    team_name, person_name = _name(team_name), _name(person_name)
    key, team_id, person_id = _personal_key(store, team_name, person_name, request), new_id(), new_id()
    try:
        with db.writing(store.engine) as c:
            now = store.clock()
            c.execute(insert(db.team).values(id=team_id, name=team_name, owner_id=person_id, created_at=now, events=0))
            c.execute(insert(db.person).values(team_id=team_id, id=person_id, name=person_name, key_hash=digest(key),
                                               pin_tries=0, joined_at=now))
            c.execute(insert(db.request_key).values(team_id=team_id, actor_id="new team", key=record.keyed(store.secret, request),
                                                    action="new_team", result_id=team_id, at=now))
            token = _start_session(c, team_id, person_id, now)
            w = record.Change(c, c.execute(select(db.team).where(db.team.c.id == team_id)).one(), now, store.secret)
            w.event("team_created", ("person", person_id), person_id=person_id)
            w.save()
    except IntegrityError:
        k = db.request_key.c
        with db.writing(store.engine) as c:
            fresh = c.scalar(select(k.at).where(k.actor_id == "new team", k.key == record.keyed(store.secret, request),
                                                k.at > store.clock() - SAY_AGAIN))
            token = _say_again(c, store, key) if fresh else None
        if token is None:
            raise Refused(409, "already_done", "This team was already created.") from None
    return key, token


def _invite(w, viewer: Viewer, name: str, person_id: str | None, request: str) -> str:
    token = _new("i")
    invite_id = new_id()
    record.once(w, viewer.person_id, request, f"invite {person_id or 'new'}", invite_id)
    w.c.execute(insert(db.invite).values(team_id=viewer.team_id, id=invite_id, token_hash=digest(token), name=name,
                                         person_id=person_id, expires_at=w.now + INVITE_LIFE))
    return token


def _need_owner(w, viewer: Viewer) -> None:
    if w.team.owner_id != viewer.person_id:
        raise Refused(403, "not_owner", "Only the team owner can do this.")


def invite(store: Store, viewer: Viewer, name: str, request: str) -> str:
    name = _name(name)
    with change(store, viewer.team_id, viewer) as w:
        _need_owner(w, viewer)
        token = _invite(w, viewer, name, None, request)
        w.event("invite_made", viewer.actor, only_for=viewer.person_id)
        return token


def _cut_off(w, actor: tuple[str, str], person_id: str, reconnect: bool) -> None:
    """Ends the key, PIN and sign-ins of a person, and all their AIs. A thief could have connected one of those."""
    c, a = w.c, db.agent.c
    c.execute(update(db.person).where(db.person.c.id == person_id).values(
        key_hash=None, pin_hash=None, pin_tries=0, pin_locked_until=None))
    c.execute(delete(db.session).where(db.session.c.person_id == person_id))
    for agent_id in c.scalars(select(a.id).where(a.owner_id == person_id, a.stopped_at.is_(None))
                              .order_by(a.created_at)).all():
        c.execute(update(db.agent).where(a.id == agent_id).values(stopped_at=w.now, reconnect=reconnect))
        w.event("agent_stopped", actor, agent_id=agent_id)


def invite_again(store: Store, viewer: Viewer, person_id: str, request: str) -> str:
    """For a lost key. The old key, PIN, sign-ins and AIs stop at once, in case someone else has them."""
    with change(store, viewer.team_id, viewer) as w:
        person = access.person_in(w.c, viewer, person_id)
        _need_owner(w, viewer)
        if person.left_at or person_id == viewer.person_id:
            raise Refused(409, "not_possible", "This works only for another person who is still in the team.")
        i = db.invite.c
        w.c.execute(update(db.invite).where(i.person_id == person_id, i.used_at.is_(None)).values(used_at=w.now))
        token = _invite(w, viewer, person.name, person_id, request)
        w.event("key_replaced", viewer.actor, person_id=person_id)
        _cut_off(w, viewer.actor, person_id, reconnect=True)
        return token


def join(store: Store, token: str, request: str = "") -> tuple[str, str]:
    """Uses an invite once. Returns a new personal key and a session. The same request gets the same answer again."""
    wrong = Refused(404, "bad_invite", "This invite does not work. It may be used already, older than 7 days, or "
                                       "copied wrongly. Ask your team owner for a new one.")
    i = db.invite.c
    with store.engine.connect() as c:
        team_id = c.scalar(select(i.team_id).where(i.token_hash == digest(token)))
    if team_id is None:
        raise wrong
    with change(store, team_id) as w:
        found = w.c.execute(select(db.invite).where(i.token_hash == digest(token), i.used_at.is_(None),
                                                    i.expires_at > w.now)).first()
        key = _personal_key(store, token, request)
        if found is None:
            used = w.c.scalar(select(i.used_at).where(i.token_hash == digest(token)))
            again = _say_again(w.c, store, key) if used and used > w.now - SAY_AGAIN else None
            if again is None:
                raise wrong
            return key, again
        w.c.execute(update(db.invite).where(i.id == found.id).values(used_at=w.now))
        if found.person_id:
            person_id = found.person_id
            w.c.execute(update(db.person).where(db.person.c.id == person_id).values(key_hash=digest(key)))
        else:
            person_id = new_id()
            w.c.execute(insert(db.person).values(team_id=team_id, id=person_id, name=found.name, key_hash=digest(key),
                                                 pin_tries=0, joined_at=w.now))
        w.event("person_returned" if found.person_id else "person_joined", ("person", person_id), person_id=person_id)
        return key, _start_session(w.c, team_id, person_id, w.now)


def remove_person(store: Store, viewer: Viewer, person_id: str) -> None:
    with change(store, viewer.team_id, viewer) as w:
        person = access.person_in(w.c, viewer, person_id)
        _need_owner(w, viewer)
        if person_id == viewer.person_id:
            raise Refused(409, "not_possible", "The team owner cannot leave the team.")
        if person.left_at:
            return
        w.c.execute(update(db.person).where(db.person.c.id == person_id).values(left_at=w.now))
        i = db.invite.c
        w.c.execute(update(db.invite).where(i.person_id == person_id, i.used_at.is_(None)).values(used_at=w.now))
        w.event("person_left", viewer.actor, person_id=person_id)
        jobs = db.import_job.c
        gone = list(w.c.scalars(select(jobs.id).where(jobs.owner_id == person_id).with_for_update()))  # waits for a part being saved
        for table in (db.import_part, db.import_find):  # nobody else may ever see them
            w.c.execute(delete(table).where(table.c.job_id.in_(select(jobs.id).where(jobs.owner_id == person_id))))
        w.c.execute(delete(db.import_job).where(jobs.owner_id == person_id))
        _cut_off(w, viewer.actor, person_id, reconnect=False)
    imports.removed(store, gone)


def remember_zone(store: Store, viewer: Viewer, zone: str) -> None:
    """The person's time zone, so that their AIs understand "last week" as they do. Not a change to the record."""
    p = db.person.c
    if zone and when.zone(zone).key == zone:
        with store.engine.connect() as c:
            same = c.scalar(select(p.zone).where(p.id == viewer.person_id)) == zone
        if not same:
            with db.writing(store.engine) as c:
                c.execute(update(db.person).where(p.id == viewer.person_id).values(zone=zone))


def delete_team(store: Store, viewer: Viewer, name: str) -> None:
    """Removes every row of the team, its log included. This is the one case where events go."""
    with change(store, viewer.team_id, viewer) as w:
        _need_owner(w, viewer)
        if name.strip() != w.team.name:
            raise Refused(422, "wrong_name", "Type the team's name exactly to delete it.")
    wipe(store, viewer.team_id, viewer)


def wipe(store: Store, team_id: str, viewer: Viewer | None = None) -> None:
    """Whoever calls this has checked that it may go: its owner said so, or it is a demo copy that ended."""
    with change(store, team_id, viewer) as w:
        gone = list(w.c.scalars(select(db.import_job.c.id).where(db.import_job.c.team_id == w.team.id).with_for_update()))
        crews = list(w.c.scalars(select(db.crew_run.c.id).where(db.crew_run.c.team_id == w.team.id)))
        ripples = list(w.c.scalars(select(db.ripple.c.id).where(db.ripple.c.team_id == w.team.id)))
        for table in reversed(db.metadata.sorted_tables):
            w.c.execute(delete(table).where((table.c.id if table is db.team else table.c.team_id) == w.team.id))
    store.live.tell(team_id, [None])
    imports.removed(store, gone)
    ripple.removed(store, ["ripple-" + x for x in ripples] + ["crew-" + x for x in crews])


def new_owner_key(store: Store, team_id: str) -> str:
    """For scripts/new_owner_key.py, when the team owner lost their key."""
    with change(store, team_id) as w:
        key, server = _new("p"), ("server", "server")
        w.event("key_replaced", server, person_id=w.team.owner_id)
        _cut_off(w, server, w.team.owner_id, reconnect=True)
        # Only owners make invites, so whoever had the old key could have made these.
        i = db.invite.c
        w.c.execute(update(db.invite).where(i.team_id == team_id, i.used_at.is_(None)).values(used_at=w.now))
        w.c.execute(update(db.person).where(db.person.c.id == w.team.owner_id).values(key_hash=digest(key)))
        return key


# AIs

def new_agent(store: Store, viewer: Viewer, name: str, tool: str, request: str, again: str | None = None) -> tuple[str, str]:
    """again: the AI this one takes the place of, after a lost key."""
    name = _name(name)
    if tool not in TOOLS:
        raise Refused(422, "bad_tool", "Choose one of the listed tools.")
    with change(store, viewer.team_id, viewer) as w:
        agent_id, key = new_id(), _new("a")
        record.once(w, viewer.person_id, request, "new_agent", agent_id)
        if again:
            _settle_reconnect(w, viewer, again)
        w.c.execute(insert(db.agent).values(team_id=viewer.team_id, id=agent_id, owner_id=viewer.person_id, name=name,
                                            tool=tool, key_hash=digest(key), may_share=False, created_at=w.now))
        w.event("agent_added", viewer.actor, agent_id=agent_id)
        return agent_id, key


def _settle_reconnect(w, viewer: Viewer, agent_id: str) -> bool:
    agent = access.agent_in(w.c, viewer, agent_id)
    if agent.owner_id != viewer.person_id:
        raise access.missing()
    w.c.execute(update(db.agent).where(db.agent.c.id == agent_id).values(reconnect=False))
    return agent.reconnect


def leave_disconnected(store: Store, viewer: Viewer, agent_id: str) -> None:
    """The person does not want this AI back, so stop reminding them."""
    with change(store, viewer.team_id, viewer) as w:
        if _settle_reconnect(w, viewer, agent_id):
            w.event("agent_left_off", viewer.actor, only_for=viewer.person_id, agent_id=agent_id)


def stop_agent(store: Store, viewer: Viewer, agent_id: str) -> None:
    with change(store, viewer.team_id, viewer) as w:
        agent = access.agent_in(w.c, viewer, agent_id)
        if viewer.person_id not in (agent.owner_id, w.team.owner_id):
            raise Refused(403, "not_yours", "Only the owner of this AI or the team owner can disconnect it.")
        if agent.stopped_at is None:
            w.c.execute(update(db.agent).where(db.agent.c.id == agent_id).values(stopped_at=w.now))
            w.event("agent_stopped", viewer.actor, agent_id=agent_id)


def allow_sharing(store: Store, viewer: Viewer, agent_id: str, allowed: bool) -> None:
    with change(store, viewer.team_id, viewer) as w:
        agent = access.agent_in(w.c, viewer, agent_id)
        if viewer.person_id != agent.owner_id:
            raise Refused(403, "not_yours", "Only the owner of this AI can change what it may share.")
        if agent.may_share != allowed:
            w.c.execute(update(db.agent).where(db.agent.c.id == agent_id).values(may_share=allowed))
            w.event("agent_sharing", viewer.actor, only_for=viewer.person_id, agent_id=agent_id,
                    detail="on" if allowed else "off")


def choose_look(store: Store, viewer: Viewer, look: str | None, agent_id: str | None = None) -> None:
    """The character of one's own AI, or of oneself. Everybody in the team sees it. None: Atoll picks one."""
    with change(store, viewer.team_id, viewer) as w:
        if agent_id is None:
            table, row = db.person, access.person_in(w.c, viewer, viewer.person_id)
        else:
            table, row = db.agent, access.agent_in(w.c, viewer, agent_id)
            if viewer.person_id != row.owner_id:
                raise Refused(403, "not_yours", "Only the owner of this AI can choose its character.")
        if row.look != look:
            w.c.execute(update(table).where(table.c.id == row.id).values(look=look))
            w.event("look_changed", viewer.actor, agent_id=agent_id, detail=look)


# PINs

def _step_aside() -> None:
    if sys.platform == "linux":  # there, this lowers only the thread that calls it
        with suppress(OSError):  # not allowed here: the hash still runs, only less politely
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)


# The hash is slow on purpose and takes 16 MB. One at a time, behind all other work, so a small server stays usable.
_pins = ThreadPoolExecutor(1, "pin", initializer=_step_aside)


_line, _choosing, _guard = threading.BoundedSemaphore(PIN_LINE), set(), threading.Lock()


@contextmanager
def _in_line():
    """Waiting for the hash holds one of the server's threads. Never let that be all of them."""
    if not _line.acquire(blocking=False):
        raise Refused(429, "busy", "Many people are entering a PIN right now. Wait a few seconds, then try again.")
    try:
        yield
    finally:
        _line.release()


def _pin_hash(store: Store, pin: str, salt: bytes) -> str:
    # Mixed with the server's secret: a stolen database alone is not enough to guess a short PIN.
    mixed = hmac.digest(store.secret, pin.encode(), "sha256")
    hashed = _pins.submit(hashlib.scrypt, mixed, salt=salt, n=PIN_COST, r=8, p=1, dklen=32).result()
    return salt.hex() + ":" + hashed.hex()


def set_pin(store: Store, viewer: Viewer, token: str, pin: str) -> None:
    if not re.fullmatch(r"[0-9]{6,64}", pin):
        raise Refused(422, "bad_pin", "Choose a PIN of at least 6 digits.")
    steps = {(int(b) - int(a)) % 10 for a, b in zip(pin, pin[1:])}
    if len(steps) == 1 and steps <= {0, 1, 9}:
        raise Refused(422, "bad_pin", "That PIN is too easy to guess. Avoid repeats like 000000 and runs like 123456.")
    exists = Refused(409, "pin_exists", "You already have a PIN. If you forgot it, ask your team owner for a new invite.")
    p = db.person.c
    with store.engine.connect() as c:
        if c.scalar(select(p.pin_hash).where(p.id == viewer.person_id)):
            raise exists
    with _guard:
        if viewer.person_id in _choosing:
            raise Refused(409, "pin_saving", "Your PIN is being saved already. Wait a moment.")
        _choosing.add(viewer.person_id)
    try:
        with _in_line():
            hashed = _pin_hash(store, pin, secrets.token_bytes(16))
    finally:
        with _guard:
            _choosing.discard(viewer.person_id)
    with db.writing(store.engine) as c:
        person = c.execute(select(db.person).where(p.id == viewer.person_id).with_for_update()).first()
        # The key may have been replaced during the slow hash. Then this sign-in must not choose the PIN.
        if person is None or not access.still_allowed(c, viewer):
            raise Refused(401, "signed_out", "Your access ended before this was saved, so nothing was changed.")
        if person.pin_hash:
            raise exists
        c.execute(update(db.person).where(p.id == viewer.person_id).values(pin_hash=hashed))
        c.execute(update(db.session).where(db.session.c.token_hash == digest(token)).values(pin_at=store.clock()))


def check_pin(store: Store, viewer: Viewer, token: str, pin: str) -> None:
    # Count the try before checking it, so many tries at the same moment cannot slip past the limit.
    with _in_line():
        _check_pin(store, viewer, token, pin)


def _check_pin(store: Store, viewer: Viewer, token: str, pin: str) -> None:
    p = db.person.c
    with db.writing(store.engine) as c:
        now = store.clock()
        person = c.execute(select(db.person).where(p.id == viewer.person_id).with_for_update()).one()
        owed = person.id in store.right_pins
        if person.pin_hash is None:
            raise Refused(409, "no_pin", "Choose a PIN first.")
        if person.pin_locked_until and person.pin_locked_until > now and not owed:
            minutes = -(-(person.pin_locked_until - now) // 60_000)
            raise Refused(429, "pin_locked", f"Too many wrong tries. Wait {minutes} minutes, then try again.")
        tries = (0 if person.pin_locked_until or owed else person.pin_tries) + 1
        c.execute(update(db.person).where(p.id == person.id).values(
            pin_tries=tries, pin_locked_until=now + PIN_WAIT if tries >= PIN_TRIES else None))
    store.right_pins.discard(person.id)
    salt = bytes.fromhex(person.pin_hash.split(":")[0])
    if not hmac.compare_digest(_pin_hash(store, pin, salt), person.pin_hash):
        left = PIN_TRIES - tries
        after = f"Tries left: {left}." if left else "Wait 15 minutes, then try again."
        raise Refused(403, "pin_wrong", f"That PIN is not right. {after}")
    store.right_pins.add(person.id)  # until it is saved, so that a database that goes away does not cost a try
    with db.writing(store.engine) as c:
        c.execute(update(db.person).where(p.id == person.id).values(pin_tries=0, pin_locked_until=None))
        c.execute(update(db.session).where(db.session.c.token_hash == digest(token)).values(pin_at=store.clock()))
    store.right_pins.discard(person.id)


def pin_is_fresh(session, now: int) -> bool:
    return session.pin_at is not None and now - session.pin_at <= PIN_LIFE
