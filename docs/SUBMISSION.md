# Text for the submission page

Change it as you like. Every number is from `docs/EVALUATION.md`.

**Name:** Atoll

**One line:** Atoll remembers what your team decided and keeps every AI working from it.

**The problem.** In a small remote team, everybody has an AI of their own, and no AI knows what the others were told. The team moves from MongoDB to Postgres, and two AIs keep writing for MongoDB until somebody notices.

**What it does.** AIs connect over MCP and propose decisions. A person agrees them. When a decision changes, Atoll finds which work relies on it, works out the best order, and tells each AI when it is its turn. A 3D island shows all of it as it happens, and a slider replays the night. You can also ask "why did we choose this?", import old chats, move a long chat to a new AI with a quiz, and check a risky step or a pull request against the decisions.

**Real agents, not only a plan.** In the live demo, a person approves a change and three AI agents then do the work by themselves. Each reads its brief over MCP, finds what is out of date in its file, rewrites it and asks before risky steps. Agents that do not depend on each other work at the same time. A Critic checks every file, first with plain code, then with a model. An agent may confirm only kinds of change that code knows how to check. Anything else goes to a person. Judges can also connect their own Claude Code to their copy with one line.

**We broke it on purpose.** 20 unseen changes with 79 faults: model timeouts, "too many requests", spoiled answers, a killed server and lost connections. The first drill confirmed 8 files wrongly. We changed the rule and repeated it with 20 new changes: none wrongly confirmed, none stuck, 9 finished without a person and 11 handed to one, for 5 cents.

**How it is built.** FastAPI, the MCP Python SDK, SQLite or Postgres, React and three.js. LangGraph runs three jobs that must survive a restart: imports, changes and the crew's work. In a real team, a hosted model at Adaption only suggests: it picks cards, finds quotes and compares two cards. In the demo it also does the crew's work. Plain code decides what a change affects, and only a person can agree.

**What we measured, once each, on unseen made-up data.** With the hosted model, 42 of 44 risky steps were caught, against 19 for word search. 45 of 60 questions were answered right, against 9, but our target was 54. The ripple gave the same result as a separate solver on 1,500 random teams. Moving a chat only tied with a plain summary. 2 of 60 secrets were missed on the newest set, and 16 of 60 on the one before.

**Simulated or not tested.** The demo team is made up. Its people and two of its AIs are a script. Its other three are real model-driven agents with small made-up files, and nobody runs the code that they write. If the model is down, a script does their work and is labelled "Simulated". Codex and Antigravity were tested only against stand-ins. No model was trained.

**Try it:** https://atoll-vdk3.onrender.com, press "Try the demo". No sign-up.
