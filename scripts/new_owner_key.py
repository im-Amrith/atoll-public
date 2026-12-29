"""Makes a new personal key for a team owner who lost theirs. Run it on the server.

    python scripts/new_owner_key.py              lists the teams
    python scripts/new_owner_key.py TEAM_ID      makes the key and shows it once

The old key, PIN and sign-ins of that owner stop working. Everyone in the team sees that it happened.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from atoll import db, keys, settings  # noqa: E402
from atoll.access import Refused  # noqa: E402


def main() -> None:
    store = settings.open_store()
    if len(sys.argv) != 2:
        with store.engine.connect() as c:
            teams = c.execute(select(db.team.c.id, db.team.c.name, db.person.c.name)
                              .join(db.person, db.person.c.id == db.team.c.owner_id)).all()
        for team_id, team, owner in teams:
            print(f"{team_id}  {team}, owned by {owner}")
        print("Run this again with a team ID from the list." if teams else "There are no teams yet.")
        return
    try:
        key = keys.new_owner_key(store, sys.argv[1])
    except Refused:
        sys.exit("There is no team with that ID. Run this without an ID to list the teams.")
    print(f"New key, shown only once:\n{key}\nSign in with it, then choose a new PIN.")


if __name__ == "__main__":
    main()
