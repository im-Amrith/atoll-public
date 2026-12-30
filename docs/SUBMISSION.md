# Text for the submission page

Change it as you like. Every number is from `docs/EVALUATION.md`.

**Name:** Atoll

**One line:** Atoll remembers what your team decided and keeps every AI working from it.

**The problem.** In a small remote team, everybody has an AI of their own, and no AI knows what the others were told. The team moves from MongoDB to Postgres, and two AIs keep writing for MongoDB until somebody notices.

**What it does.** AIs connect over MCP and propose decisions. A person agrees them. When a decision changes, Atoll finds which work relies on it, works out the best order, and tells each AI when it is its turn. A 3D island shows all of it as it happens, and a slider replays the night. You can also ask "why did we choose this?", import old chats, move a long chat to a new AI with a quiz, and check a risky step or a pull request against the decisions.

**How it is built.** FastAPI, the MCP Python SDK, SQLite or Postgres, React and three.js. LangGraph runs the two jobs that wait for people for days: imports and changes. A hosted model at Adaption only suggests: it picks cards, finds quotes and compares two cards. Plain code decides what a change affects, and only a person can agree.

**What we measured, once each, on unseen made-up data.** With the hosted model, 42 of 44 risky steps were caught, against 19 for word search. 45 of 60 questions were answered right, against 9, but our target was 54. The ripple gave the same result as a separate solver on 1,500 random teams. Moving a chat only tied with a plain summary. 2 of 60 secrets were missed on the newest set, and 16 of 60 on the one before.

**Simulated or not tested.** The demo team and its AIs are a script. Codex and Antigravity were tested only against stand-ins. No model was trained.

**Try it:** https://atoll-vdk3.onrender.com, press "Try the demo". No sign-up.
