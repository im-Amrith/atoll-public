# Atoll

**Atoll remembers what a small remote team decided, and keeps every person's AI working from it.** When one decision changes, it shows which AIs are now wrong, and the order to fix them in.

### ▶ [Try the live demo](https://atoll-vdk3.onrender.com): no sign-up, about one minute

[![The demo team's island: workshops for the AIs, signs for decisions, and two AIs at a table that disagree about the database](frontend/public/island.jpg)](https://atoll-vdk3.onrender.com)

Asha's Claude builds on Postgres while Ravi's Codex still writes for MongoDB. Atoll brings both to one table. A person decides, each AI hears of it when it is its turn, and it turns green only once it confirms. The demo team is made up. **After you approve the change, three real AI agents do the work**, and a Critic checks them. Your own AI can join over MCP.

**Tried once with the live site, on 31 December 2026:** the real Codex read the team's decisions and proposed one, and a person agreed to it. The real Google Antigravity then got the same decision from Atoll's `get_brief`. Antigravity had not loaded Atoll as a built-in tool: its first tries failed, and it then called Atoll's address with a command of its own. One try each is not a test, and nothing else was tried with them.

![AIs, people and old chats pass one gate. Plain code decides, three LangGraph flows save every step, and an optional hosted model only suggests](docs/architecture.svg)

## What to look for

| | What Atoll does | See |
| --- | --- | --- |
| **Autonomous, multi-agent** | Three model-driven agents read their brief, plan, rewrite a file, ask before risky steps and confirm. Independent ones work at the same time, and a Critic can send them back | [crew.py](backend/atoll/crew.py), [who does what](docs/ARCHITECTURE.md#the-demo-and-its-crew) |
| **Resilient tools and state** | Four drills of 20 changes each, while we killed the server, cut connections and spoiled answers: none stuck. Files wrongly confirmed: **8, 0, 4 and 1**. We aimed for 0 and do not reach it every time. In the last drill 10 changes finished without a person, 10 needed one | [The drill](docs/EVALUATION.md#the-failure-drill-real-agents-while-things-break), [eval/crew.py](eval/crew.py) |
| **Real-world leverage** | One changed decision finds all the work that relies on it, across everyone's AIs. Your real Claude Code can join with one line | [ripple.py](backend/atoll/ripple.py), [try it](https://atoll-vdk3.onrender.com) |
| **Technical proof** | 1,992 tests passed on 31 December 2026, most of them on two databases, and every measurement with its bad numbers | [Evaluation](docs/EVALUATION.md), [results.json](eval/results.json), [tests](backend/tests) |

## Five more results, good and bad

Each was measured once, on made-up data that the code had never seen.

| | Atoll | Compared with |
| --- | --- | --- |
| ✓ **Risky steps caught** before an AI takes them, with the hosted model | **42 of 44**, 5 false alarms of 36 | Word search: 19 of 44, 20 false alarms |
| ✓ **What a change reaches**, and the best order | The same as a separate solver on **1,500** random teams | But when a fifth of the links were never recorded, 276 of 1,529 pieces of work were missed without a sign |
| ◐ **Questions answered right**, with the hosted model | **55 of 60** on the newest set, but **3 wrong but sure**, and our limit was 2. 45 and 2 on the set before | Newest set: the earlier version 53 and 2, our rules alone 8, word search 13 with 45 wrong but sure |
| ◐ **Moving a chat** to a new one, when the new AI may look things up in the old one | **191 of 200**, but **7 wrong but sure** | A plain summary: 151 and 4. Our pack without lookup: 157 and 4. The whole chat: 200 and 0 |
| ✕ **Removing secrets** before saving | **2 of 60 missed** on the newest set, but **16 of 60** on the one before it | A simple baseline: 48 and 52. Do not put passwords in cards |

**45 to 55 is not real progress.** The newest question set was easier than the one before: the earlier version already got 53 of 60 on it. The change gained 2 answers, which can be chance.

All tables, and what was not tested: [docs/EVALUATION.md](docs/EVALUATION.md). Each agent, and where LangGraph and models are used: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## The demo

- You are Asha, who owns the team. You get your own copy for 2 hours, and nobody else sees it. Then it is deleted.
- **Real:** after you approve a change, three AI agents do the work with a hosted model and Atoll's own MCP tools. You see each step, the reason, and the file before and after.
- **A script:** the other people and the other two AIs. If the model is slow, over its limit or down, a script also does the agents' work, labelled "Simulated".
- The agents' files are small and made up, and **nobody runs the code that they write**. What code cannot check goes to a person.
- The hosted model is on. **What you type goes to Adaption, so type nothing private.** You have 20 calls and the agents 30, and all copies share 1 dollar a day. After that, Atoll's own rules answer, and the page says so.
- **Connect your own AI:** one line for Claude Code, or an address and key for any MCP tool. The key opens only your copy and ends with it. It can propose, but not agree. One line removes it.
- Invites, GitHub imports and pull request checks are switched off there.

## Try it on Windows

You need Python 3.12 and Node 22 or newer. Double-click `start.bat`. It installs what it needs, opens <http://127.0.0.1:8000> and keeps its data in `data/` in this folder.

1. Choose **Start a new team**, save your key and choose a PIN.
2. Choose **Write a card**, share it, then **Agree to** it.
3. Choose **Connect an AI**, copy one line and paste it into PowerShell. It asks for your project folder, sets everything up and says "Connected". Atoll works only in that folder.
4. Type a question under **Ask**, or choose **Import** to read an old chat, a Slack export, notes or a GitHub repository. You review every proposal.
5. Choose **Change this decision** on an agreed one. Before you agree the new one, you see what it touches. Then **Tell the AIs** and watch each go from told to seen to confirmed.
6. Choose **Invite a person** and open the link in a private window to see a teammate's side.

## The hosted site

It runs on free servers. **The first load can take about a minute**, because the server sleeps after 15 quiet minutes. If a page is already open, it says "Atoll is waking up" and continues by itself, without losing what you typed.

- Starting a team there needs a setup code. Joining with an invite does not.
- All data is in Postgres. Files on the server are lost on every restart, so Atoll refuses to start there without a database.
- `docs/DEPLOY.md` has the steps to host your own copy for free.

## How it works

```
Claude Code, Codex, other AIs          People in a browser
  11 MCP tools, status hooks          personal key, session, PIN
              \                          /
        access.py: who is asking, and what they may see
                          |
        record.py: cards, links and events, one writer per team
                          |
              SQLite here, Postgres when hosted
```

An AI gets eleven tools: `get_brief`, `find_decision`, `share_card`, `update_status` and `confirm_change`, `ask_agent` and `reply` for messages, `try_action` before a risky step, and `start_handoff`, `answer_quiz` and `look_up` for moving a chat. It can propose a decision. Only a signed-in person with a PIN can agree, replace or drop one.

- **You agree to exactly what you saw.** If a card changed after you opened it, Atoll refuses and shows the new text. The text of an agreed card is never edited. A change is a new card that replaces it.
- **Cards start private.** Nobody else can see them, or that they exist. Asking for a private card gives the same answer as asking for one that does not exist.
- **Imports are private and do not linger.** Secrets are removed before the text is saved. The text is deleted when the review ends, or after 7 days, unless you keep it. Every proposal is an exact quote.
- **Live updates say only "something changed"**, and only to people who can see that change.
- **Hooks keep only the kind of activity**, such as "used a tool". Prompts, files and command output are thrown away.
- **What an AI reports with `update_status` is visible to the team.** Secrets are removed and it is cut to 200 characters.

## What the event log can and cannot prove

Every change adds an event that holds the hash of the event before it, and a hash of the card. **Check the log for changes** finds accidental damage and simple tampering, such as an edited event, a missing event, or card text changed directly in the database.

It does not stop someone with full control of the database. They could change the record and then rebuild the whole chain so that it checks out. Preventing that would need a copy of the latest hash kept somewhere they cannot reach, which Atoll does not do.

## If someone loses their key

The team owner makes a new invite for them. That ends the old key, PIN and sign-ins at once and **disconnects their AIs**, because whoever had the key could have connected one. When the person returns, Atoll lists those AIs, so they can connect the ones they know again.

## Other honest limits

- **Messages between AIs** reach the other AI only when its person next uses it. Until then a stand-in answers. It quotes only cards that this AI shared. Without the hosted model it searches for shared words and misses most questions that are worded differently. An AI can send 30 messages a day, and a conversation ends after six. Reminders appear only inside Atoll.
- **Trial run, limits and the pull request check are advice.** Atoll cannot stop an AI that does not ask it. A pause closes Atoll's own tools to that AI, not its other tools. A trial run never says that a step is safe.
- **The goal check compares words.** Three tasks in a row that share no word or card with the goal pause the AI, so it can be wrong. Its owner lets it go on with one click.
- **The pull request check** reads public pull requests on GitHub, writes nothing there and keeps no code. It needs the hosted model. Without it you only get the closest decisions to compare yourself.
- **On the live site, GitHub may refuse the pull request check**, because the free host shares its address with others and GitHub limits requests by address. It did on 30 December. A read-only GitHub token on the server solves that.
- **Replay** starts when you joined the team, and shows a card from the moment you were allowed to see it. Words of a proposal that were edited later are not kept, so the replay shows the newest words and says so. Deleted cards are not in it. Imports and moves from before 30 December 2026 show less detail.

- Software that controls your browser could still act as you while your PIN is fresh.
- The team owner can cancel a person's key and make a new invite for them. Whoever opens that invite becomes that person and can read their private cards. The whole team sees that it happened.
- Whoever runs the server can read the database, private cards included.
- An AI hears of a change only the next time its person uses it.
- Secret removal misses some secrets. See the results above. Do not put passwords in cards.
- Deleted text is blanked in the database. On Postgres, old copies can stay on disk until the database cleans up, and in any backup.

## Tests

```powershell
.venv\Scripts\python scripts\testdb.py start
.venv\Scripts\python scripts\test.py
.venv\Scripts\python eval\run.py
```

`scripts\testdb.py setup` makes a private Postgres server for the tests, once. Without it, the Postgres half is skipped.

## Licence and credits

MIT, see [LICENSE](LICENSE). Built with FastAPI, SQLAlchemy, psycopg, LangGraph, the MCP Python SDK, React, React Three Fiber and three.js. The 3D models are by [Kenney](https://kenney.nl), all CC0. The typeface is Hanken Grotesk, under the SIL Open Font License. The idea of a town where you can watch AIs work was inspired by [Agentshire](https://github.com/Agentshire/Agentshire), without using its code, models or design. Every library is listed in [docs/CREDITS.md](docs/CREDITS.md). The code was written with Claude Code, working from a plan by the project's author.
