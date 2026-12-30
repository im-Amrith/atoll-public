"""Measures Atoll under the limits of a free host: 0.1 CPU and 512 MB. Windows only. Needs the test Postgres.

    python scripts/small_server.py            0.1 CPU
    python scripts/small_server.py --cpu 1

It is this computer slowed down by Windows, not the real host. It adds a "small_server" part to eval/results.json.
"""

import argparse
import ctypes
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests"), str(ROOT / "eval")]
import httpx  # noqa: E402

MB = 1024 * 1024
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.restype = w.HANDLE
kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
kernel.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]


class CpuRate(ctypes.Structure):
    _fields_ = [("flags", w.DWORD), ("rate", w.DWORD)]


class Basic(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("processes", w.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]


class Extended(ctypes.Structure):
    _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


class Limited:
    """Starts a command that can never use more CPU or memory than allowed. It ends with this script."""

    def __init__(self, cpu: float, memory: int, command: list[str], env: dict):
        self.job = kernel.CreateJobObjectW(None, None)
        limits = Extended()
        limits.basic.flags, limits.job_memory = 0x200 | 0x2000, memory  # job memory, end with this script
        rate = CpuRate(1 | 4, max(1, round(cpu / os.cpu_count() * 10_000)))  # on, hard cap
        for kind, info in ((9, limits), (15, rate)):
            if not kernel.SetInformationJobObject(self.job, kind, ctypes.byref(info), ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
        # The starter waits until the limits are on it. What it starts is held by the same limits.
        starter = "import subprocess, sys; sys.stdin.readline(); sys.exit(subprocess.call(sys.argv[1:]))"
        self.process = subprocess.Popen([sys.executable, "-c", starter, *command], stdin=subprocess.PIPE, env=env,
                                        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if not kernel.AssignProcessToJobObject(self.job, int(self.process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.started = time.perf_counter()
        self.process.stdin.write(b"\n")
        self.process.stdin.flush()

    def peak_mb(self) -> int:
        info = Extended()
        kernel.QueryInformationJobObject(self.job, 9, ctypes.byref(info), ctypes.sizeof(info), None)
        return round(info.peak_job / MB)

    def stop(self) -> None:
        kernel.TerminateJobObject(self.job, 0)
        self.process.wait(10)


def real_share(cpu: float) -> float:
    """Checks that the limit works: the part of one CPU that a busy program really got."""
    burn = "import time; s = time.perf_counter()\nwhile time.perf_counter() - s < 6: pass\nprint(time.process_time() / 6)"
    test = Limited(cpu, 512 * MB, [sys.executable, "-c", burn], dict(os.environ))
    return round(float(test.process.communicate()[0]), 3)


def ms(times: list[float]) -> dict:
    return {"median_ms": round(statistics.median(times) * 1000), "slowest_ms": round(max(times) * 1000), "calls": len(times)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", type=float, default=0.1)
    cpu = parser.parse_args().cpu
    from run import machine, postgres_engine
    found = postgres_engine()
    if not found:
        sys.exit("The test Postgres is not running. Run scripts/testdb.py start")
    make, clean = found
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    site = f"http://127.0.0.1:{port}"
    server = None
    try:
        engine = make(0)
        url = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
        engine.dispose()
        env = {**os.environ, "DATABASE_URL": url, "ATOLL_SECRET": secrets.token_hex(16), "ATOLL_HOSTED": "1",
               "ATOLL_SETUP_CODE": "measure"}
        out = {"date": datetime.now().astimezone().isoformat(timespec="minutes"), "machine": machine(), "cpu": cpu,
               "memory_limit_mb": 512, "cpu_really_given": real_share(cpu),
               "note": "This computer slowed down by Windows, with Postgres beside it. Not the real host."}
        server = Limited(cpu, 512 * MB, [sys.executable, "-m", "uvicorn", "atoll.api:app", "--app-dir", "backend", "--port",
                                         str(port), "--no-access-log", "--log-level", "warning"], env)
        page_up = None
        while True:
            if server.process.poll() is not None:
                sys.exit(server.process.stdout.read().decode(errors="replace"))
            try:
                reply = httpx.get(site + "/api/health", timeout=30)
                page_up = page_up or time.perf_counter() - server.started
                if reply.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        out["start_seconds"] = {"page_answers": round(page_up, 1), "ready": round(time.perf_counter() - server.started, 1)}

        def browser() -> httpx.Client:
            return httpx.Client(base_url=site, timeout=90, headers={"Origin": site})

        def timed(client, method, path, **more):
            start = time.perf_counter()
            reply = client.request(method, path, headers={"Idempotency-Key": secrets.token_hex(8)}, **more)
            reply.raise_for_status()
            return time.perf_counter() - start, reply

        def first_page(client) -> float:
            start = time.perf_counter()
            html = timed(client, "GET", "/")[1].text
            for part in html.split('"'):
                if part.startswith("/assets/"):
                    timed(client, "GET", part)
            timed(client, "GET", "/api/state")
            return time.perf_counter() - start

        asha, ravi = browser(), browser()
        key = timed(asha, "POST", "/api/teams", json={"team": "T", "name": "Asha", "code": "measure"})[1].json()["key"]
        timed(asha, "POST", "/api/pin", json={"pin": "493817"})
        invite = timed(asha, "POST", "/api/invites", json={"name": "Ravi"})[1].json()["invite"]
        timed(ravi, "POST", "/api/join", json={"invite": invite})
        for i in range(12):
            timed(asha, "POST", "/api/cards", json={"type": "decision", "subject": f"Subject {i}", "value": "Yes",
                                                    "text": "We picked this one.", "shared": True})
        out["idle_memory_peak_mb"] = server.peak_mb()
        out["sign_in"] = ms([timed(asha, "POST", "/api/signin", json={"key": key})[0] for _ in range(8)])
        out["first_page"] = ms([first_page(ravi) for _ in range(8)])
        out["pin_check"] = ms([timed(asha, "POST", "/api/pin/check", json={"pin": "493817"})[0] for _ in range(8)])

        def state() -> float:
            return timed(ravi, "GET", "/api/state")[0]

        out["another_person_quiet"] = ms([state() for _ in range(15)])
        stop, done = threading.Event(), []

        def keep_checking() -> None:
            with browser() as mine:
                mine.cookies = asha.cookies
                while not stop.is_set():
                    timed(mine, "POST", "/api/pin/check", json={"pin": "493817"})
                    done.append(1)

        checkers = [threading.Thread(target=keep_checking) for _ in range(3)]
        for t in checkers:
            t.start()
        time.sleep(1)
        out["another_person_during_nonstop_pin_checks"] = ms([state() for _ in range(15)])
        stop.set()
        for t in checkers:
            t.join()
        if len(done) < 3:
            sys.exit("The PIN checks in the background failed, so the numbers mean nothing.")
        out["another_person_during_nonstop_pin_checks"]["pin_checks_done"] = len(done)
        out["memory_peak_mb"] = server.peak_mb()
    finally:
        if server:
            server.stop()
        clean()
    print(json.dumps(out, indent=2))
    file = ROOT / "eval" / "results.json"
    results = json.loads(file.read_text(encoding="utf-8"))
    results["small_server"] = out
    file.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
