"""Measures the removal of secrets on held_out_11, one time only. Prints totals, never an example.

    python eval/secrets_once.py
"""

import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
import run  # noqa: E402
from atoll.redact import hide, redact  # noqa: E402

RESULTS, NAME = ROOT / "eval" / "results.json", "secrets_measured_once_step7"
kept = json.loads(RESULTS.read_text(encoding="utf-8"))
if NAME in kept:
    sys.exit("This set was measured already, so it is spent.")
data = run.rows(ROOT / "eval" / "data" / "held_out_11" / "secrets.jsonl")
kept[NAME] = {"date": date.today().isoformat(), "set": "held_out_11, written by a separate agent that did not see the rules or older sets",
              "atoll": run.measure_secrets(data, redact), "atoll_in_imports": run.measure_secrets(data, lambda t: hide(t)[0]), "baseline": run.measure_secrets(data, run.simple_redact)}
RESULTS.write_text(json.dumps(kept, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print(json.dumps(kept[NAME], indent=2))
