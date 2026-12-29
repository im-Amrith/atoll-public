# Step 1 plan: record and connect

Status: approved on 30 December 2026, with the seven choices, the four added rules below, and one short real Claude Code session for testing.

## What you will have

A team can sign in, connect AIs, share and agree decisions, and watch it all in a live list. Every change is in a log that shows if someone tampers with it.

## Files

| File in `backend/atoll/` | Job |
| --- | --- |
| `db.py` | Tables and connections. SQLite uses `BEGIN IMMEDIATE`. Postgres takes one lock per team while it writes |
| `record.py` | The only file that writes cards, links and events |
| `access.py` | The governor: who is asking, what they may see, limits, stop button |
| `keys.py` | Makes and checks invites, keys and PINs |
| `redact.py` | Removes secrets. Called inside `record.py`, so nothing can skip it |
| `subjects.py` | One cleaned-up key per subject: "our database" = "Database" |
| `web.py`, `mcp_server.py`, `hooks.py`, `live.py` | The browser's API, the AI tools, the hook address, live updates |

Also `scripts/new_owner_key.py`, `connect/codex_hook.py`, copyable setup text for three tools, the list view in `frontend/src/`, and the first README.

## Data

team, person, invite, agent, card, link, work item, agent status, objection, event, and request keys (so a repeat does nothing twice).

- Card states: proposed, agreed, disputed, replaced, **dropped, deleted**, out of date. The two in bold are missing from the main plan.
- An event holds IDs, kind, time, salted hash, the previous hash and its own hash. One chain per team.

## Rules I chose where the plan is silent

1. **Agree your own proposal?** Yes, as "any team member" includes the author. The name is shown.
2. **Only shared cards can be agreed.** A private card must be shared first.
3. **AI cards start private.** The owner can switch on "may share directly" for each AI.
4. **AI status is visible to the team:** name, active or not, and the task it reports through `update_status`. Hooks add only the kind of activity. The tool tells the AI that its task text is visible.
5. **Clashes in this step are simple:** same cleaned subject, different value. Better matching comes in step 3.
6. **PIN:** at least 6 digits, 5 wrong tries, then a 15-minute wait. The hash is slow (scrypt) and mixed with a server secret, because short PINs are easy to guess from a stolen database.
7. **Browser session:** 7 days, in a cookie scripts cannot read. Requests from other sites are refused.

## Four rules added at approval

Each has its own test, written before the code.

| Rule | What it means here | Test |
| --- | --- | --- |
| **A. Agree to exactly what I saw** | An agreement names one version of a card. If the card changed after it was opened, Atoll refuses and shows the new text. The text of an agreed card can never be edited: a change is a new card that replaces it. The version is a random mark, not a number, because a number would show how often a card changed before it was shared | Edit, object or replace between opening and agreeing. Edit an agreed card as its owner |
| **B. Live updates** | "Something changed" goes only to people who can see that change. Private activity sends nothing to anyone else, not even an empty message | Two people listen while one of them does every kind of private action |
| **C. Same error** | "Does not exist" and "you may not see it" are the same words, code and shape, for people and for AIs | Every address and tool that takes an ID, with a made-up ID, a teammate's private card and another team's card |
| **D. Task text** | The team can see what an AI reports through `update_status`, so secrets are removed first and it is then cut to 200 characters. In that order, so a cut can never hide half a key | A key placed across the 200 character edge |

The README must also say that the event chain shows accidental or simple tampering, but that someone with full control of the database could rebuild it.

## Order of work

Each line is tested on SQLite and Postgres, then committed.

1. A subagent writes the hidden test data for secrets and subjects, before that code exists.
2. Failing tests for "Never break these" and "Mistakes already made once".
3. Tables, event chain, 30 writers at once.
4. Invites, keys, PIN, sessions.
5. Cards: share, agree, object, settle, drop, delete, private clashes.
6. MCP server with 4 tools, then hooks and the Codex script.
7. List view, "Connect an AI" dialog, live updates.
8. Test by a fresh subagent, then Evaluate, then README and results.

LangGraph is not used yet. Its first job is in step 2.

## Risks

| Risk | What I do |
| --- | --- |
| A private card leaks through a side door | One function decides what a person may see. Tests check every address and tool as another person and another team |
| Live updates leak | They only say "something changed". The page then asks again with its own permission |
| Two writers break the chain | A lock per team, and a test with 30 writers on both databases |
| Secret patterns miss something | Measured on hidden data. Misses are reported, not hidden |
| Claude Code hooks may not all support `http` | Test each one. Use a small script where they do not |
| Codex and Antigravity are not set up | Scripted MCP client, marked as not tested with the real tools |

## How I will prove it

- All tests pass on SQLite and Postgres.
- An agent key is refused on every action that needs a person.
- A changed event is noticed, and the chain still checks out after a card is deleted.
- A search of the whole database finds no fake key, prompt or command output sent in.
- A real Claude Code session, started for the test, reads and adds a card. This uses a little of your limit and a setup inside a temporary folder only, not your global settings.
- Every button is tried in a browser at 1280 px and 390 px.
