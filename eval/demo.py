"""Asks every question that the demo's guide offers, with the hosted model on, in a real demo copy.

    python eval/demo.py

It costs less than a cent. backend/tests/test_demo.py asks the same questions without the model.
"""

import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]
import hosted  # noqa: E402

os.environ |= {"ADAPTION_API_KEY": hosted.key(), "ATOLL_HOSTED_MODELS": "adaption"}
from sqlalchemy import select  # noqa: E402

from atoll import ask, db, demo, helper, record, ripple  # noqa: E402
from atoll.access import Viewer  # noqa: E402

store = record.Store(db.connect("sqlite://"), "only for this check")
store.direct = True  # LangGraph saves its place in a file, and this database has none
store.demo = demo.Stage(store, 1e9)
demo.start(store, "here", secrets.token_hex(12))
with store.engine.connect() as c:
    team = c.execute(select(db.team)).one()
    old, new = (c.execute(select(db.card).where(db.card.c.value == v)).one() for v in ("MongoDB", "Postgres"))
asha = Viewer(team.id, team.owner_id)
text = (ROOT / "frontend" / "src" / "questions.ts").read_text(encoding="utf-8")
wrong = 0
for changed in (False, True):
    if changed:
        with db.reading(store.engine) as c:
            versions = {x.value: record.show_one(c, asha, x.id)["version"] for x in (old, new)}
        record.agree(store, asha, new.id, versions["Postgres"], secrets.token_hex(12), [{"id": old.id, "version": versions["MongoDB"]}])
        with db.reading(store.engine) as c:
            plan = next(x for x in ripple.listed(c, asha) if x["state"] == "planned")
        ripple.tell(store, asha, plan["id"], plan["seen"], [], secrets.token_hex(12))
        while demo.tick(store, team.id):
            pass
    for question, right in json.loads(re.search(r"= (\[.*?\]) as const", text, re.S)[1]):
        start = time.perf_counter()
        said = ask.find(store, asha, question, "Asia/Kolkata")
        good = said["sure"] == "recorded" and right in [x["value"] for x in said["cards"]][:3 if "week" in question else 1]
        wrong += not good
        print("ok   " if good else "WRONG", "after the change" if changed else "before", "|", question, "|", said["helped"] or "rules", f"| {time.perf_counter() - start:.1f} s |", said["say"][:90])
with store.engine.connect() as c:
    left = helper.demo_left(store, c, team.id)[0]
    cost = sum(c.scalars(select(db.helper_use.c.cost).where(db.helper_use.c.team_id == "demo"))) / helper.BILLION
print(f"{wrong} wrong, {helper.of(store).demo_calls - left} calls, at most {cost:.4f} dollars")
