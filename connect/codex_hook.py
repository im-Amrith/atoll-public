"""Tells Atoll that Codex did something. Codex runs this as a command hook.

It sends the name of the event only: never the prompt, a file or any output.
It stays silent and always succeeds, so Codex works the same when Atoll is not running.
"""

import json
import os
import sys
import urllib.request


def main() -> None:
    event = json.load(sys.stdin).get("hook_event_name")
    request = urllib.request.Request(
        os.environ.get("ATOLL_URL", "http://127.0.0.1:8000").rstrip("/") + "/hook",
        data=json.dumps({"hook_event_name": event}).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["ATOLL_CODEX_KEY"]})
    with urllib.request.urlopen(request, timeout=2) as response:
        answer = response.read().decode()
    if json.loads(answer):
        print(answer)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
