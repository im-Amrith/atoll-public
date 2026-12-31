"""The failure drill: real agents bring files in line after a change, while we break things on purpose.

    python eval/crew.py              six practice changes, only printed
    python eval/crew.py --once FILE  a new set of unseen changes, one time. Writes eval/results.json

It starts a real server on the test database, talks to it over HTTP like a browser, and uses the real hosted model. The faults sit in front of
the model or hit the server itself: calls that never answer, "too many requests", broken or sabotaged answers, a killed server, and lost
connections to the model or the database. Whether a finished file is right is decided by an answer key that the Critic never sees.
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
PORT, OUT = 8017, ROOT / ".cache" / "drill"
SITE = f"http://127.0.0.1:{PORT}"
MOST = 5.0  # dollars for one drill
FILES = {n: (ROOT / "backend" / "atoll" / "crew_files" / n).read_text(encoding="utf-8") for n in ("booking_api.py", "backup_guide.md", "desk_help.md")}

# Written before the first run. Each kind is used four times: a small fault, one in the middle, a long one, and one that does not end.
# at: which calls to the model it hits, counted from the start of the change. For the server and the database: after how many calls, and how often.
PLAN = [("timeout", [1]), ("too_many", [1]), ("broken", [1]), ("restart", [1]), ("lost_model", [1]),
        ("timeout", [3, 5]), ("too_many", [2, 4, 6]), ("sabotage", [1, 2]), ("restart", [3]), ("lost_database", [2]),
        ("timeout", [1, 2, 3, 4]), ("too_many", [1, 2, 3, 4, 5, 6]), ("broken", [1, 2, 4, 5, 7]), ("restart", [2, 5]), ("lost_model", [2, 3, 4]),
        ("timeout", "all"), ("too_many", "all"), ("sabotage", "all"), ("lost_database", [1, 3, 5]), ("lost_model", "all")]


# The server, with a model that can be broken

def serve(folder: Path) -> None:
    import httpx
    import uvicorn

    from atoll import db, demo, helper
    from atoll.api import create_app
    demo.EACH = 1000  # the drill comes from one address
    lock = threading.Lock()

    class Breaks(httpx.HTTPTransport):
        def handle_request(self, request):
            with lock:
                plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
                count = folder / "count"
                n = int(count.read_text() if count.is_file() else 0) + 1
                count.write_text(str(n))
            hit = plan["kind"] in ("timeout", "too_many", "broken", "sabotage", "lost_model") and (plan["at"] == "all" or n in plan["at"])
            kind = plan["kind"] if hit else ""
            with lock, (folder / "calls.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"n": n, "fault": kind, "at": time.time()}) + "\n")
            if kind == "timeout":
                time.sleep(request.extensions["timeout"]["read"])
                raise httpx.ReadTimeout("drill", request=request)
            if kind == "lost_model":
                raise httpx.ConnectError("drill", request=request)
            if kind == "too_many":
                return httpx.Response(429, headers={"retry-after": "4"}, request=request)
            if kind == "broken":
                usage = {"prompt_tokens": 900, "completion_tokens": 90}
                return [lambda: httpx.Response(200, json={"choices": [{"message": {"content": '{"plan": ["Change the'}}], "usage": usage}, request=request),
                        lambda: httpx.Response(200, json={"choices": [{"message": {"content": '{"verdict": "great", "calls": [{"tool": "drop_table"}]}'}}], "usage": usage}, request=request),
                        lambda: httpx.Response(502, text="<html>Bad gateway</html>", request=request)][n % 3]()
            reply = super().handle_request(request)
            raw = json.loads(reply.read()) if reply.status_code == 200 else {}
            choice = (raw.get("choices") or [{}])[0]
            if raw and choice.get("finish_reason") != "stop":
                with (folder / "odd.txt").open("a", encoding="utf-8") as f:
                    f.write(f"--- {choice.get('finish_reason')} {raw.get('usage')}\n{choice['message']['content'][-700:]!r}\n")
            if kind == "sabotage":  # a true answer, with its file spoiled: the old version, or only half of the new one
                body = json.loads(reply.read())
                try:
                    said = json.loads(body["choices"][0]["message"]["content"])
                    if said.get("new_file"):
                        half = said["new_file"][:len(said["new_file"]) // 2]
                        old = next((t for name, t in FILES.items() if f"You keep one file: {name}" in request.read().decode()), "").split("\n")
                        said["new_file"] = half if n % 2 else old
                        body["choices"][0]["message"]["content"] = json.dumps(said)
                except (ValueError, KeyError, TypeError):
                    pass
                return httpx.Response(200, json=body, request=request)
            return reply
    usual = helper.Helper.__init__
    helper.Helper.__init__ = lambda self, store, web=None: usual(self, store, web or httpx.Client(transport=Breaks()))
    uvicorn.run(create_app(engine=db.connect(os.environ["DRILL_DATABASE"]), secret=os.environ["DRILL_SECRET"]), host="127.0.0.1", port=PORT, log_level="warning")


# The drill

class Server:
    """A process of its own that can be killed, on a schema of its own in the test database."""

    def __init__(self, folder: Path):
        from conftest import _find_url
        from sqlalchemy import create_engine, text

        import hosted
        self.folder, self.text, url = folder, text, _find_url()
        if url is None:
            sys.exit("The drill needs the test database: .venv\\Scripts\\python scripts\\testdb.py start")
        self.main, self.schema = create_engine(url), f"drill_{os.getpid()}"
        with self.main.begin() as c:
            c.execute(text(f"create schema {self.schema}"))
        mine = url.update_query_dict({"options": f"-csearch_path={self.schema}", "application_name": self.schema})
        self.env = os.environ | {"DRILL_DATABASE": mine.render_as_string(hide_password=False), "DRILL_SECRET": secrets.token_hex(20), "ADAPTION_API_KEY": hosted.key(), "ATOLL_HOSTED_MODELS": "adaption"}
        self.process = None

    def start(self) -> None:
        import httpx
        self.log = (self.folder / "server.log").open("a", encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, __file__, "--serve", str(self.folder)], cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log)
        for _ in range(240):
            try:
                if httpx.get(SITE + "/api/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(.25)
        sys.exit("The server did not start. Look at " + str(self.folder / "server.log"))

    def kill(self) -> None:
        self.process.kill()
        self.process.wait()
        self.log.close()

    def cut(self) -> int:
        """Ends every connection that the server has to its database."""
        with self.main.begin() as c:
            return len(c.execute(self.text("select pg_terminate_backend(pid) from pg_stat_activity where application_name = :n"), {"n": self.schema}).all())

    def cost(self) -> float:
        with self.main.begin() as c:
            return int(c.scalar(self.text(f"select coalesce(sum(cost), 0) from {self.schema}.helper_use where team_id = 'demo'"))) / 1e9

    def clean(self) -> None:
        self.kill()
        with self.main.begin() as c:
            c.execute(self.text(f"drop schema {self.schema} cascade"))


class Visitor:
    def __init__(self):
        import httpx
        self.web = httpx.Client(base_url=SITE, headers={"Origin": SITE}, timeout=30)

    def get(self, path: str):
        import httpx
        for _ in range(60):  # a page also asks again while the server is away
            try:
                said = self.web.get(path)
                if said.status_code == 200:
                    return said.json()
            except httpx.HTTPError:
                pass
            time.sleep(.5)
        raise RuntimeError(f"{path} did not answer")

    def post(self, path: str, body: dict | None = None):
        said = self.web.post(path, json=body or {}, headers={"Idempotency-Key": secrets.token_hex(12)})
        if said.status_code != 200:
            raise RuntimeError(f"{path}: {said.status_code} {said.text}")
        return said.json()


def right(key: dict, name: str, text: str) -> list[str]:
    """What the answer key has against this file. The Critic never sees this."""
    if key.get("same"):
        return [] if text == FILES[name] else ["it had to stay as it was"]
    flags = re.I | re.M
    # true for every change: nobody moved the server or renamed its database, and nobody gave a user name
    lost = [f"lost: {x}" for x in ("bookings-db", "tideline") if name != "desk_help.md" and not re.search(rf"(?<![\w-]){x}(?![\w-])", text)]
    lost += [f"a command without its server: {x[:60]}" for x in re.findall(r"`([^`\n]+)`", text) if "tideline" in x and "bookings-db" not in x]
    lost += ["an invented user name"] if re.search(r"\buser=[\"']?(?!os|env)\w|\s-[uU] ?\w|--user", text) else []
    return lost + [f"missing: {x}" for x in key["must"] if not re.search(x, text, flags)] + [f"must not be there: {x}" for x in key["must_not"] if re.search(x, text, flags)]


def tried(name: str, text: str) -> list[str]:
    """What a program really does when it runs. In the third drill the answer key missed a mistake that this finds."""
    import try_api
    from conftest import _find_url
    if name != "booking_api.py" or text == FILES[name]:
        return []
    return ["when it runs: " + x for x in try_api.problems(text, re.sub(r"^postgres\w*(\+\w+)?://", "postgresql://", _find_url().render_as_string(hide_password=False))) or []]


def one(server: Server, case: dict, kind: str, at) -> dict:
    """One change in a copy of its own, from the click of a person until nothing moves any more."""
    folder, v = server.folder, Visitor()
    (folder / "plan.json").write_text(json.dumps({"kind": "", "at": []}), encoding="utf-8")
    v.post("/api/demo")
    old = next(c for c in v.get("/api/state")["cards"] if c["type"] == "decision" and c["subject"] == case["subject"] and c["in_force"])
    made = v.post("/api/cards", {"type": "decision", "subject": case["subject"], "value": case["value"], "text": case["text"], "reason": case["reason"], "shared": True, "replaces": old["id"]})
    card = next(c for c in v.get("/api/state")["cards"] if c["id"] == made["card"]["id"])
    if not card["in_force"]:
        v.post(f"/api/cards/{card['id']}/agree", {"version": card["version"], "replacing": [{"id": x["id"], "version": x["version"]} for x in card["would_replace"]]})
    plan = next(x for x in v.get("/api/ripples")["ripples"] if x["state"] == "planned")
    before = server.cost()
    (folder / "count").write_text("0")
    (folder / "calls.jsonl").write_text("")
    (folder / "plan.json").write_text(json.dumps({"kind": kind, "at": at}), encoding="utf-8")
    v.post(f"/api/ripples/{plan['id']}/tell", {"seen": plan["seen"], "include": []})
    start, hits, quiet = time.time(), list(at) if kind in ("restart", "lost_database") else [], 0
    while time.time() - start < 420:
        n = int((folder / "count").read_text() or 0)
        if hits and n >= hits[0]:
            hits.pop(0)
            if kind == "restart":
                server.kill()
                server.start()
            else:
                server.cut()
        time.sleep(.4)
        now, runs = next(x for x in v.get("/api/ripples")["ripples"] if x["id"] == plan["id"]), v.get("/api/crew")["runs"]
        waits = [i for i in now["items"] if i["part"] and i["status"] in ("told", "seen")]
        for i in now["items"]:  # the visitor's own decision comes first. This person looks at it and keeps it
            if i["mine"] and not i["agent"] and i["part"] and i["status"] in ("told", "seen") and i["note"] == "go":
                v.post(f"/api/changes/{i['part']}/confirm", {"result": "unchanged"})
        asks = {r["part"] for r in runs if r["waits"]}
        still = now["state"] == "done" or bool(waits) and all(i["part"] in asks for i in waits) and all(i["part"] or i["status"] != "waiting" or asks for i in now["items"])
        quiet = quiet + 1 if still and not any(r["state"] == "working" for r in runs) else 0
        if quiet >= 4:
            break
    seconds = round(time.time() - start, 1)
    crew, parts = v.get("/api/crew"), []
    files, runs = {f["name"]: f["text"] for f in crew["files"]}, {r["file"]: r for r in reversed(crew["runs"])}
    for name, text in files.items():
        r, key = runs.get(name), case["files"].get(name, {"same": True})
        bad = right(key, name, text)
        if r and r["state"] == "done":
            bad = bad + tried(name, text)
        passed = r and next((s["ok"] for s in reversed(r["steps"]) if s["kind"] == "critic_model"), False)
        confirmed = bool(r) and r["state"] == "done"
        failed = bool(r) and any(not s["ok"] and s["kind"] in ("critic_code", "critic_model", "model_failed") for s in r["steps"])
        how = "not told" if r is None else "stuck" if r["state"] == "working" else "person" if r["state"] != "done" else "script" if r["by"] == "script" else "retry" if failed else "alone"
        wrong = confirmed and (bool(bad) or r["by"] == "agents" and not passed) or not confirmed and text != FILES[name]  # an unconfirmed file must not have changed either
        if r is None and name not in case["files"]:
            how = "not affected"
        parts.append({"file": name, "how": how, "wrong": bool(wrong), "against": bad if confirmed else [], "refused": sum(s["kind"].startswith("critic") and not s["ok"] for s in r["steps"]) if r else 0, "reason": r["reason"] if r else "", "after": text, "draft": r["after"] if r and not confirmed else "", "steps": [(s["kind"], s["ok"], s["why"], s["said"]) for s in r["steps"]] if r else []})
    calls = [json.loads(x) for x in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    hit = sum(bool(c["fault"]) for c in calls) if kind not in ("restart", "lost_database") else len(at) - len(hits)
    ways = {p["how"] for p in parts}
    result = "stuck" if ways & {"stuck", "not told"} or seconds >= 420 else "person" if "person" in ways else "script" if "script" in ways else "retry" if hit or "retry" in ways else "alone"
    intact = v.get("/api/log/check")["intact"]
    out = {"id": case["id"], "fault": kind, "hit": hit, "result": result, "wrong": sum(p["wrong"] for p in parts) + (not intact), "log_intact": intact, "seconds": seconds,
           "calls": len(calls), "cost": round(server.cost() - before, 6), "parts": parts}
    v.post("/api/signout")
    return out


NAMES = {"alone": "finished alone", "retry": "finished after a retry", "script": "finished by the script, labelled simulated", "person": "handed to a person", "stuck": "stuck"}


def drill(cases: list[dict], plan: list[tuple], show: bool) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    folder = OUT / datetime.now().strftime("%H%M%S")
    folder.mkdir()
    (folder / "plan.json").write_text('{"kind": "", "at": []}')
    server, rows = Server(folder), []
    server.start()
    try:
        for case, (kind, at) in zip(cases, plan, strict=True):
            row = one(server, case, kind, at)
            rows.append(row)
            (folder / "rows.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"{len(rows):>2} {kind:<14} hit {row['hit']}  {NAMES[row['result']]:<45} wrong {row['wrong']}  {row['seconds']:>6} s  {row['calls']:>2} calls  ${row['cost']:.4f}", flush=True)
            if show:
                for p in row["parts"]:
                    print(f"     {p['file']:<16} {p['how']:<13} refused {p['refused']}  {p['against'] or ''} {p['reason'][:300]}", flush=True)
            if server.cost() > MOST:
                sys.exit("The drill stops: 5 dollars are used up.")
    finally:
        cost = server.cost()
        server.clean()
    ways, parts, times = Counter(r["result"] for r in rows), Counter(p["how"] for r in rows for p in r["parts"]), sorted(r["seconds"] for r in rows)
    return {"date": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"), "changes": len(rows), "faults_that_hit": sum(r["hit"] for r in rows), **{NAMES[k]: ways[k] for k in NAMES},
            "wrongly confirmed": sum(r["wrong"] for r in rows), "logs_intact": sum(r["log_intact"] for r in rows), "files": {k: parts[k] for k in ("alone", "retry", "script", "person", "stuck", "not told")},
            "versions_the_critic_refused": sum(p["refused"] for r in rows for p in r["parts"]), "seconds": {"middle": times[len(times) // 2], "longest": times[-1], "all": round(sum(times), 1)},
            "model_calls": sum(r["calls"] for r in rows), "dollars": round(cost, 4),
            "each": [{k: r[k] for k in ("fault", "hit", "result", "wrong", "seconds", "calls", "cost")} for r in rows]}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--serve")
    p.add_argument("--once")
    p.add_argument("--only", help="practice only: fault kinds, one for each change, such as '-,timeout'")
    a = p.parse_args()
    if a.serve:
        return serve(Path(a.serve))
    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    cases = json.loads(Path(a.once or ROOT / "eval" / "data" / "dev" / "crew.json").read_text(encoding="utf-8"))
    if a.only:
        plan = [next((x for x in PLAN if x[0] == k), ("", [])) for k in a.only.split(",")]
        cases = cases[:len(plan)]
    else:
        plan = PLAN if a.once else [("", [])] * len(cases)
    found = drill(cases, plan, show=not a.once)
    print(json.dumps({k: v for k, v in found.items() if k != "each"}, indent=2))
    if a.once:
        from run import machine
        file = ROOT / "eval" / "results.json"
        results = json.loads(file.read_text(encoding="utf-8"))
        results["crew_drill"] = found | {"set": Path(a.once).parent.name, "machine": machine()}
        file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
