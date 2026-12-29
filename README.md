# Atoll

Atoll remembers what a small remote team decided, and keeps every person's AI working from it.

**Where it stands:** step 1 of 7. You can start a team, connect AIs, share decisions, agree them with a PIN and see it all in a live list. Asking in plain words, the ripple and the 3D island are not built yet. See `docs/PLAN.md`.

## Try it on Windows

You need Python 3.12 and Node 22 or newer. Double-click `start.bat`. It installs what it needs, opens <http://127.0.0.1:8000> and keeps its data in `data/` in this folder.

1. Choose **Start a new team**, save your key and choose a PIN.
2. Choose **Write a card**, share it, then **Agree to** it.
3. Choose **Connect an AI** and copy the steps for your tool.
4. Choose **Invite a person** and open the link in a private window to see a teammate's side.

## How it works

```
Claude Code, Codex, other AIs          People in a browser
   4 MCP tools, status hooks          personal key, session, PIN
              \                          /
        access.py: who is asking, and what they may see
                          |
        record.py: cards, links and events, one writer per team
                          |
              SQLite here, Postgres when hosted
```

An AI gets four tools: `get_brief`, `find_decision`, `share_card` and `update_status`. It can propose a decision. Only a signed-in person with a PIN can agree, replace or drop one.

- **You agree to exactly what you saw.** If a card changed after you opened it, Atoll refuses and shows the new text. The text of an agreed card is never edited. A change is a new card that replaces it.
- **Cards start private.** Nobody else can see them, or that they exist. Asking for a private card gives the same answer as asking for one that does not exist.
- **Live updates say only "something changed"**, and only to people who can see that change.
- **Hooks keep only the kind of activity**, such as "used a tool". Prompts, files and command output are thrown away.
- **What an AI reports with `update_status` is visible to the team.** Secrets are removed and it is cut to 200 characters.

## What the event log can and cannot prove

Every change adds an event that holds the hash of the event before it, and a hash of the card. **Check the log for changes** finds accidental damage and simple tampering, such as an edited event, a missing event, or card text changed directly in the database.

It does not stop someone with full control of the database. They could change the record and then rebuild the whole chain so that it checks out. Preventing that would need a copy of the latest hash kept somewhere they cannot reach, which Atoll does not do.

## Other honest limits

- Software that controls your browser could still act as you while your PIN is fresh.
- The team owner can cancel a person's key and make a new invite for them. Whoever opens that invite becomes that person and can read their private cards. The whole team sees that it happened.
- Whoever runs the server can read the database, private cards included.
- Secret removal misses some secrets. See the results below. Do not put passwords in cards.
- Deleted text is blanked in the database. On Postgres, old copies can stay on disk until the database cleans up, and in any backup.

## Results for step 1

RESULTS

## Tested, and not tested

TESTED

## Tests

```powershell
.venv\Scripts\python scripts\testdb.py start
.venv\Scripts\python scripts\test.py
.venv\Scripts\python eval\run.py
```

`scripts\testdb.py setup` makes a private Postgres server for the tests, once. Without it, the Postgres half is skipped.

## Credits

Built with FastAPI, SQLAlchemy, psycopg, the MCP Python SDK, React and Vite. The code was written with Claude Code, working from a plan by the project's author.
