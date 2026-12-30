"""Writes backend/atoll/demo.json: the made-up team of the demo, ready to be copied for each visitor.

    python scripts/make_demo.py

Run it after a change to backend/atoll/demo_story.py. Playing the story takes seconds of a fast processor, and the free
server has a tenth of one. A copy of the finished story takes a moment.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from atoll import db, demo, demo_story, record, talk  # noqa: E402


def make() -> str:
    engine = db.connect("sqlite://")
    then = demo_story.Then(time.time_ns() // 1_000_000)
    store = record.Store(engine, "only for writing the story", then)
    store.direct = True
    store.helper = type("NoModel", (), {"key": ""})()
    said, digest = {}, record._digest

    def remember(*parts) -> str:
        """Keeps what each hash was made of, so that a copy can have true hashes of its own."""
        made = digest(*parts)
        said[made] = list(parts)
        return made
    record._digest = talk._digest = remember
    try:
        team_id = demo_story.tell(store, then)
    finally:
        record._digest = talk._digest = digest
    tables = demo_story.rows(store)
    for row in tables["event"]:
        row["said"] = said[row["item_hash"]] if row["item_hash"] else None
    return json.dumps({"end": then.end, "team": team_id, "tables": {k: v for k, v in tables.items() if v}}, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    text = make()
    demo.TEMPLATE.write_text(text, encoding="utf-8", newline="\n")
    print(f"{demo.TEMPLATE.name}: {len(text) // 1000} KB")
