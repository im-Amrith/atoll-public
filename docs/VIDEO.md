# The video, three minutes

You record it. Say clearly what is real and what is not: **the team and its people are made up. The three agents that do the work after the change are real, and use a hosted AI model.**

Before you start: open the live site 2 minutes early so that it is awake, use a window of 1280 by 800 or larger, close other tabs, and turn notifications off. Press **Start over** before each new try, but not more than 10 times an hour: then your address gets no new copy for a while. If the page says "Simulated team" instead of "Real AI agents", wait or try later, and do not record it as real.

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | The first page of the live site | "Five AIs work for one small team. On Monday the team changes its database. Which AIs are now wrong, and who fixes what first?" |
| 0:12 | **Try the demo**. The island opens | "The team is made up, and the page says so. The agents that will do the work are real." |
| 0:22 | Click the table | "Asha's Claude says Postgres, because rooms were booked twice. Ravi's Codex still writes for MongoDB. An AI can only propose. A person decides." |
| 0:35 | **Decide for Postgres**, scroll, **Agree to Postgres** | "Before I agree, I see what it touches: five things, in two steps. Plain code works this out, never a model." |
| 0:50 | **Tell the AIs and watch**. Stay on the island | "Now three real agents start. Each reads its brief over MCP, finds what is out of date in its file, and rewrites it. Two work at the same time. The third waits, because its work depends on another decision." About 20 to 40 seconds, or a little over a minute if other visitors use it too |
| 1:20 | **See what the agents did**. Open Meera's Claude | "Every step here happened. This agent asked Atoll before a risky step, and Atoll said: ask a person first. So that is now in the guide." |
| 1:40 | The Critic's step, and `booking_api.py` before and after | "The Critic checks with plain code first, then with a model. A refusal goes back with the reason, twice at most. An agent may confirm only kinds of change that code knows how to check. The rest goes to a person." |
| 2:00 | The drill's table in `docs/EVALUATION.md` | "We broke it on purpose: timeouts, a killed server, spoiled answers. Four times, twenty new changes each. Nothing got stuck. Files wrongly confirmed: eight, zero, four, one. Each time we found out why and fixed it. In the last drill, all 25 files that agents confirmed were right." |
| 2:20 | **Connect your own AI**, then your real Claude Code | "And your own AI can join this copy with one line. It can propose. Only I can agree." Ask it: "Use atoll-demo to tell me why we chose our database, and propose a decision about it." |
| 2:45 | The results in the README | "42 of 44 risky steps caught. 55 of 60 questions right, but 3 wrong answers sounded sure, and our limit was 2. That set was easier than the one before, so it is not real progress from 45. Moving a chat with lookup: 191 of 200 right, against 151 for a plain summary, but 7 confident wrong answers against 4." |

**Hide the key.** At 2:20 the line holds a key. It dies with the copy, but press **Leave the demo** after recording. Afterwards run `claude mcp remove atoll-demo`.

If the agents hand a part to a person while you record, that is fine to show: read the reason aloud.
