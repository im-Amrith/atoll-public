"""Runs the evaluations and writes eval/results.json.

    python eval/run.py            everything, about a minute
    python eval/run.py --quick    only the labelled data, writes nothing
    python eval/run.py --once     step 2 on its unseen data. Works once, then the set is spent

Data goes in eval/data/dev and eval/data/held_out. Only totals are ever printed
for held_out. eval/results.json is written only when something was measured.
"""

import argparse
import json
import os
import platform
import re
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "eval" / "data"
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]


# Labelled data

# held_out_2 was measured once, right after its rules were frozen. Its result is in results.json, under
# "secrets_measured_once". It is not run again, so that nobody tunes on it by accident.
SPLITS = ("dev", "held_out")

def rows(file: Path) -> list[dict]:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


def simple_redact(text: str) -> str:
    """The baseline: a handful of well-known key shapes, and password= or token= lines."""
    text = re.sub(r"\b(?:sk-|ghp_|gho_|AKIA|AIza|xox[a-z]-|glpat-)[\w-]+", "[x]", text)
    return re.sub(r"(?i)(password|secret|token|api_?key)(\s*[=:]\s*)\S+", r"\1\2[x]", text)


def simple_key(subject: str) -> str:
    """The baseline: ignore case and spaces at the ends."""
    return subject.strip().casefold()


def measure_secrets(data: list[dict], clean) -> dict:
    missed = wrong = 0
    for row in data:
        text, secret = "".join(row["parts"]), "".join(row["secret"] or [])
        after = clean(text)
        if secret:  # missed if any 6 characters in a row of it are left
            missed += any(secret[i:i + 6] in after for i in range(max(1, len(secret) - 5)))
        else:
            wrong += after != text
    held = sum(1 for r in data if r["secret"])
    return {"secrets": held, "missed": missed, "ordinary": len(data) - held, "wrongly_changed": wrong}


def measure_subjects(data: list[dict], key) -> dict:
    same = [key(r["a"]) == key(r["b"]) for r in data if r["same"]]
    different = [key(r["a"]) == key(r["b"]) for r in data if not r["same"]]
    return {"same_pairs": len(same), "missed_merges": same.count(False),
            "different_pairs": len(different), "wrong_merges": different.count(True)}


def labelled(data: Path) -> dict:
    from atoll.redact import hide, redact
    from atoll.subjects import subject_key
    jobs = {"secrets": (measure_secrets, redact, simple_redact), "subjects": (measure_subjects, subject_key, simple_key)}
    out = {}
    for split in SPLITS:  # secrets in imports: what might be one is hidden too
        items = [r for file in sorted((data / split).glob("secrets*.jsonl")) for r in rows(file)]
        if items:
            out.setdefault("secrets_import", {})[split] = {"atoll": measure_secrets(items, lambda t: hide(t)[0])}
    for name, (measure, ours, simple) in jobs.items():
        for split in SPLITS:
            items = [r for file in sorted((data / split).glob(f"{name}*.jsonl")) for r in rows(file)]
            if items:
                out.setdefault(name, {})[split] = {"atoll": measure(items, ours), "baseline": measure(items, simple)}
    return out


# Speed

def _ms(times: list[float]) -> dict:
    times = sorted(t * 1000 for t in times)
    return {"median_ms": round(statistics.median(times), 1), "slowest_ms": round(times[-1], 1), "calls": len(times)}


def _fill(engine, count: int) -> tuple[str, str]:
    """A made-up team with `count` cards, written straight to the tables. Returns an AI's key and a session."""
    from sqlalchemy import insert
    from atoll import db
    from atoll.access import digest
    from atoll.subjects import subject_key
    team, me, other, ai = (secrets.token_hex(8) for _ in range(4))
    key, token, now = secrets.token_hex(32), secrets.token_hex(32), time.time_ns() // 1_000_000
    areas = ["Database", "Hosting", "Login", "Payments", "Logo", "Pricing", "Hiring", "Email", "Search", "Backups"]
    cards = []
    for i in range(count):
        subject = f"{areas[i % 10]} for project {i // 20}"
        shared, agreed = i % 4 != 0, i % 5 == 1
        cards.append(dict(
            team_id=team, id=f"{i:016x}", owner_id=me if i % 2 else other, type="decision", subject=subject,
            subject_key=subject_key(subject), value=f"Choice {i % 7}", value_key=f"choice {i % 7}",
            text=f"We picked choice {i % 7} for {subject}.", reason="It is cheaper and the team knows it.",
            proof="Asha: let us go with this one", source="", salt=secrets.token_hex(16), version=secrets.token_hex(8),
            status="agreed" if shared and agreed else "proposed", in_force=shared and agreed,
            agreed_by=me if shared and agreed else None, agreed_at=now if shared and agreed else None,
            search=f"{subject} choice {i % 7}".casefold(), created_at=now - i, shared_at=now - i if shared else None, changed_at=now - i))
    with db.writing(engine) as c:
        c.execute(insert(db.team).values(id=team, name="Speed", owner_id=me, created_at=now, events=0))
        c.execute(insert(db.person), [dict(team_id=team, id=i, name=n, key_hash=None, pin_tries=0, joined_at=now)
                                      for i, n in ((me, "Asha"), (other, "Ravi"))])
        c.execute(insert(db.agent).values(team_id=team, id=ai, owner_id=me, name="AI", tool="other",
                                          key_hash=digest(key), may_share=False, created_at=now))
        c.execute(insert(db.session).values(team_id=team, token_hash=digest(token), person_id=me,
                                            expires_at=now + 10**9))
        c.execute(insert(db.card), cards)
    return key, token


def speed(make_engine) -> dict:
    """Whole requests, from the call to the answer, inside one process."""
    from fastapi.testclient import TestClient
    from atoll.api import create_app
    out = {}
    for count in (100, 1_000, 10_000):
        engine = make_engine(count)
        key, token = _fill(engine, count)
        app = create_app(engine=engine, secret="speed")
        with TestClient(app, base_url="http://127.0.0.1:8000") as web:
            def tool(name, **arguments):
                start = time.perf_counter()
                reply = web.post("/mcp", headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"},
                                 json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": name, "arguments": arguments}}).json()
                took = time.perf_counter() - start
                assert not reply["result"].get("isError"), "a call failed, so its time means nothing"
                return took

            def page():
                start = time.perf_counter()
                assert web.get("/api/state", headers={"Cookie": f"atoll_session={token}"}).status_code == 200
                return time.perf_counter() - start

            tool("get_brief")  # the first call also records that the AI connected
            questions = ["why did we choose the database for project 3?", "which hosting", "who picked the logo",
                         "what about payroll", "login for project 1"]
            out[str(count)] = {"get_brief": _ms([tool("get_brief") for _ in range(15)]),
                               "find_decision": _ms([tool("find_decision", question=questions[i % 5]) for i in range(15)]),
                               "the_page": _ms([page() for _ in range(10)])}
        engine.dispose()
    return out


# What the hooks add to one prompt

POST = """const [url, key, n] = process.argv.slice(1); const out = []
for (let i = 0; i < +n; i++) { const t = performance.now()
  await fetch(url, {method: 'POST', headers: {Authorization: 'Bearer ' + key, 'Content-Type': 'application/json', Connection: 'close'},
    body: JSON.stringify({hook_event_name: i % 2 ? 'Stop' : 'UserPromptSubmit', prompt: 'x'.repeat(4000)})}).then(r => r.text()).catch(() => {})
  out.push((performance.now() - t) / 1000) }
console.log(JSON.stringify(out))"""


def hook_cost() -> dict:
    import uvicorn
    from atoll import db
    from atoll.api import create_app

    def post(port: int, key: str, n: int) -> dict:
        done = subprocess.run(["node", "--input-type=module", "-e", POST, f"http://127.0.0.1:{port}/hook", key, str(n)],
                              capture_output=True, text=True, timeout=60, check=True)
        return _ms(json.loads(done.stdout))

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine = db.connect(f"sqlite:///{Path(folder, 'hooks.db').as_posix()}")
        key, _ = _fill(engine, 100)
        server = uvicorn.Server(uvicorn.Config(create_app(engine=engine, secret="x"), port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.02)
        on = post(port, key, 30)
        server.should_exit = True
        thread.join(10)
        engine.dispose()
    off = post(port, key, 6)
    return {"one_hook_atoll_running": on, "one_hook_atoll_stopped": off,
            "one_prompt_without_tools": {"hooks": 2, "running_ms": round(2 * on["median_ms"], 1),
                                         "stopped_ms": round(2 * off["median_ms"], 1)},
            "note": "Sent from Node, as Claude Code is a Node program. Each tool the AI uses adds one more hook. "
                    "Not measured inside a real Claude Code session."}


def machine() -> str:
    return f"{platform.system()} {platform.release()}, {platform.processor()}, {os.cpu_count()} threads, " \
           f"Python {platform.python_version()}"


def postgres_engine():
    """Our own test server, in a schema of its own that is removed afterwards. None if it is not set up."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError
    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    from conftest import _find_url
    from atoll import db
    url = _find_url()
    if url is None:
        return None
    main_engine = create_engine(url, connect_args={"connect_timeout": 5})
    made = []

    def make(count: int):
        name = f"eval_{os.getpid()}_{count}"
        with main_engine.begin() as c:
            c.execute(text(f"create schema {name}"))
        made.append(name)
        return db.connect(url.update_query_dict({"options": f"-csearch_path={name}"}))

    def clean() -> None:
        with main_engine.begin() as c:
            for name in made:
                c.execute(text(f"drop schema {name} cascade"))

    try:
        main_engine.connect().close()
    except OperationalError:
        return None
    return make, clean


def once() -> int:
    """Unseen questions, chats and subjects of step 2. Only totals, and only one time, so nobody can tune on them."""
    import remember
    file = ROOT / "eval" / "results.json"
    results = json.loads(file.read_text(encoding="utf-8"))
    if "step_2_measured_once" in results:
        print("This was measured already. The set is spent. Write a new one for a new measurement.")
        return 1
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    found = {"date": datetime.now().astimezone().isoformat(timespec="minutes"), "machine": machine(), "commit": commit,
             "questions": remember.questions(remember.new_engine(), "held_out_3"), "chats": remember.chats("held_out_3"),
             "same_subject_suggestions": remember.subjects("held_out_3")}
    if os.environ.get("ATOLL_LAYA_PYTHON"):
        helper = remember.laya()
        found["questions"] |= remember.questions(remember.new_engine(), "held_out_3", helper=helper)
        found["chats"] |= remember.chats("held_out_3", helper=helper)
        helper.close()
    results["step_2_measured_once"] = found
    file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(found, indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--once", action="store_true")
    options = parser.parse_args()
    if options.once:
        return once()

    files = [p for split in ("dev", "held_out", "held_out_2") if (options.data / split).is_dir()
             for p in (options.data / split).rglob("*") if p.is_file() and p.name != ".gitkeep"]
    if not files:
        print("No evaluation data yet. Nothing was measured and no results were written.")
        return 0
    unknown = sum(p.name not in ("secrets.jsonl", "secrets_more.jsonl", "subjects.jsonl", "subjects_more.jsonl", "history.json", "questions.jsonl",
                                 "chats.jsonl", "clashes.jsonl") for p in files)
    if unknown:
        print(f"{unknown} data files have no evaluation written for them yet.", file=sys.stderr)
        return 1

    step = labelled(options.data)
    for name, splits in step.items():
        for split, results in splits.items():
            for who, numbers in results.items():
                print(f"{name:14} {split:10} {who:9}", ", ".join(f"{k} {v}" for k, v in numbers.items()))
    if options.data == DATA:
        import remember
        step["remember"] = {"questions": remember.questions(remember.new_engine(), "dev"), "chats": remember.chats("dev"),
                            "same_subject_suggestions": remember.subjects("dev")}
        print("practice data for step 2:", json.dumps(step["remember"]))
    if options.quick or options.data != DATA:
        return 0

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        from atoll import db
        step["speed_sqlite"] = speed(lambda n: db.connect(f"sqlite:///{Path(folder, f'{n}.db').as_posix()}"))
    if found := postgres_engine():
        make, clean = found
        try:
            step["speed_postgres"] = speed(make)
        finally:
            clean()
    else:
        step["speed_postgres"] = "not tested: the test server is not running"
    step["hook_cost"] = hook_cost()
    for name in ("speed_sqlite", "speed_postgres", "hook_cost"):
        print(name, json.dumps(step[name], indent=1))

    file = ROOT / "eval" / "results.json"
    results = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    results["step_1b"] = {"date": datetime.now().astimezone().isoformat(timespec="minutes"), "machine": machine(), **step}
    file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print("Wrote eval/results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
