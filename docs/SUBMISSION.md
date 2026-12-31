# Text for the submission page

Change it as you like. Every number is from `docs/EVALUATION.md`.

**Name:** Atoll

**One line:** Atoll remembers what your team decided and keeps every AI working from it.

**The problem.** In a small remote team, everybody has an AI of their own, and no AI knows what the others were told. The team moves from MongoDB to Postgres, and two AIs keep writing for MongoDB until somebody notices.

**What it does.** AIs connect over MCP and propose decisions. A person agrees them. When a decision changes, Atoll finds which work relies on it, works out the best order, and tells each AI when it is its turn. A 3D island shows all of it as it happens, and a slider replays the night. You can also ask "why did we choose this?", import old chats, move a long chat to a new AI with a quiz, and check a risky step or a pull request against the decisions.

**Real agents, not only a plan.** In the live demo, a person approves a change and three AI agents then do the work by themselves. Each reads its brief over MCP, finds what is out of date in its file, rewrites it and asks before risky steps. Agents that do not depend on each other work at the same time. A Critic checks every file, first with plain code, then with a model. An agent may confirm only kinds of change that code knows how to check. Anything else goes to a person. Judges can also connect their own Claude Code to their copy with one line.

**We broke it on purpose.** 20 unseen changes with more than 70 faults: model timeouts, "too many requests", spoiled answers, a killed server and lost connections. We did this four times, with new changes each time, and fixed what we found in between. Nothing ever got stuck. Files wrongly confirmed: 8, then 0, 4 and 1. In the last drill the 25 files that agents confirmed were all right, and the one mistake came from the stand-in script, which we fixed since. 10 changes finished without a person and 10 were handed to one, for 5 cents.

**How it is built.** FastAPI, the MCP Python SDK, SQLite or Postgres, React and three.js. LangGraph runs three jobs that must survive a restart: imports, changes and the crew's work. In a real team, a hosted model at Adaption only suggests: it picks cards, finds quotes and compares two cards. In the demo it also does the crew's work. Plain code decides what a change affects, and only a person can agree.

**What we measured, once each, on unseen made-up data.** With the hosted model, 42 of 44 risky steps were caught, against 19 for word search. 55 of 60 questions were answered right, against 13, but 3 wrong answers sounded sure and our limit was 2. An older, harder set gave 45. The newest set was easier, since the earlier version already got 53 on it, so 45 to 55 is not real progress. The ripple gave the same result as a separate solver on 1,500 random teams. A moved chat whose AI may look things up in the old one got 191 of 200 answers right, against 151 for a plain summary, but 7 against 4 were wrong and sounded sure. 2 of 60 secrets were missed on the newest set, and 16 of 60 on the one before.

**Simulated or not tested.** The demo team is made up. Its people and two of its AIs are a script. Its other three are real model-driven agents with small made-up files, and nobody runs the code that they write. If the model is down, a script does their work and is labelled "Simulated". The real Codex and the real Google Antigravity were each tried once with the live site on 31 December 2026. Codex proposed a decision and a person agreed to it. Antigravity got the same decision, but it had not loaded Atoll as a built-in tool and called its address with a command of its own. All other tests of the two used stand-ins. No model was trained.

**Try it:** https://atoll-vdk3.onrender.com, press "Try the demo". No sign-up.

**Code:** https://github.com/im-Amrith/atoll-public (MIT licence)

**For the "Built with" box:** python, fastapi, langgraph, model-context-protocol, sqlalchemy, postgresql, sqlite, neon, adaption, gemma, react, typescript, vite, three.js, react-three-fiber, docker, render, claude-code
