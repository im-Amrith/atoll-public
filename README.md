# Atoll

Atoll remembers what a small remote team decided, and keeps every person's AI working from it.

**Where it stands:** step 6 of 7. You can start a team, connect AIs, share decisions, agree them with a PIN, ask about them in plain words, import old chats, and see which AIs a changed decision reaches, in which order. The 3D island shows the team's real state, your own imports and moved chats arrive there by ship, and a slider plays the last day or week again. AIs can ask each other, check a risky step first, and are paused at a limit that their owner sets. A pull request can be compared with the decisions. See `docs/PLAN.md`.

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
  10 MCP tools, status hooks          personal key, session, PIN
              \                          /
        access.py: who is asking, and what they may see
                          |
        record.py: cards, links and events, one writer per team
                          |
              SQLite here, Postgres when hosted
```

An AI gets ten tools: `get_brief`, `find_decision`, `share_card`, `update_status` and `confirm_change`, `ask_agent` and `reply` for messages, `try_action` before a risky step, and `start_handoff` and `answer_quiz` for moving a chat. It can propose a decision. Only a signed-in person with a PIN can agree, replace or drop one.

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
- Secret removal misses some secrets. See the results below. Do not put passwords in cards.
- Deleted text is blanked in the database. On Postgres, old copies can stay on disk until the database cleans up, and in any backup.

## Results

Measured on 30 December 2026 on one Windows 11 laptop. Full numbers are in `eval/results.json`. Separate AI agents wrote the examples. They are made up, not taken from real teams.

**Removing secrets.** The rules were improved on 320 open practice examples, then frozen and measured once on 120 new hidden ones: keys, passwords in ordinary sentences, and Hindi and Malayalam.

| On the new hidden examples | Secrets missed, of 60 | Ordinary sentences changed, of 60 |
| --- | --- | --- |
| Atoll now | **16** | 4 |
| Atoll before this change | 28 | 5 |
| Simple baseline | 52 | 3 |
| Atoll in imports, where a person reviews (step 2) | 13 | 4 |

**Each missed secret would have been saved and could have been shared**, so do not put passwords in cards. On the practice examples Atoll missed only 5 of 160. The gap shows that the rules fit what they were tuned on better than new text. The new examples are also harder than the first hidden set, where Atoll had missed 6 of 60. After this measurement, a tester who had not seen the hidden examples found more wrong rules, and they were fixed. The hidden set was not measured again, so 16 describes the rules just before those fixes.

**Recognising the same subject**, on 100 hidden pairs: no different subjects were wrongly joined, and **24 of 50** pairs about the same subject were not recognised. The baseline, which ignores capital letters, missed 49. Atoll never joins subjects by itself. It suggests likely matches, and a person decides.

**Answering questions and reading chats.** Another agent wrote each unseen set before it was measured, and each was measured once. The first result was much worse than on practice data, because the rules had been fitted to it. So the first set became practice data, the rules were made more general, and a new set was written.

| On unseen data | First set | Second set, the current rules | Simple word search |
| --- | --- | --- | --- |
| Questions answered right | 8 of 30 | **7 of 40** | 10 of 40 |
| "Not sure", with up to three cards | 8 | 17 | 0 |
| Said nothing is recorded, though it is | 10 | 14 | 6 |
| **Wrong answer given as if it were sure** | 4 | **1** | 23 |
| Decisions found in chats | 4 of 29 | **24 of 42** | 2 of 42 |
| Proposals that are not decisions | 4 of 8 | 20 of 43 | 0 of 2 |
| Same subject suggested | 9 of 50 | 10 of 50 | 0 of 50 |

**Simple word search got more questions right than Atoll's rules, 10 against 7. But it also gave 23 confident wrong answers, against 1 from Atoll.** Atoll keeps the careful rules, because a wrong answer that sounds sure sends an AI off to do the wrong work. A hosted model does better than both, see below.

**These are far below the plan's targets** of 90% for questions and 85% for chats. Atoll is careful, not clever: it rarely gives a wrong answer, and often says that it is not sure. Of the 24 decisions found, 13 came as "Likely" with 1 wrong beside them. The rest are under "Maybe", where most are wrong and a person skips them. An AI that asks through `find_decision` also gets the list of subjects, so that it can match other words itself. How much that helps was not measured.

Models that were tried on practice data and not used: Laya (one more right answer of 30, no more decisions, 2 GB of memory) and two small word-meaning models (more wrong pairs than right ones). Jev was never called.

**With a hosted model.** A team's owner can turn on `gemma-4-26b-a4b-it` at Adaption. It is off by default. Code picks the 20 likeliest cards and the model only chooses among them, and a decision counts only with an exact quote from the chat. Measured once on a third unseen set, which a separate agent wrote:

| On the third unseen set | Atoll's rules | Simple method | With the hosted model |
| --- | --- | --- | --- |
| Questions answered right | 12 of 60 | 9 of 60 | **45 of 60** |
| **Wrong answer given as if it were sure** | 1 | 39 | **2** |
| Said nothing is recorded, though it is | 34 | 10 | 11 |
| Decisions found in chats | 24 of 45 | 2 of 45 | **40 of 45** |
| Proposals that are not decisions | 23 of 47 | 1 of 3 | **1 of 41** |
| Disagreements found | 30 of 60 | 9 of 60 | **30 of 60** as built |
| False warnings, of 60 pairs that agree | 4 | 7 | 4 |
| Needless questions, of 60 pairs that agree | 24 | 0 | **0** |

The chats pass the plan's target of 85%. **The questions, at 75%, stay below the target of 90%, and 2 answers were wrong but sounded sure.** On practice data the model had 58 of 60 right, so practice results were too kind. In disagreements the model removes the needless questions but finds no more, because it only sees pairs that the rules are unsure about, and the rules say nothing about the other 30. Asked about every pair in the test, it found 59 of 60 with no false alarm. So the site was changed: when a card is shared or changed, the model now also checks up to 8 related cards.

**Finding disagreements in whole teams**, on 5 unseen made-up teams with 100 cards, written by a separate agent. 40 of the cards arrive one after another, and 23 pairs disagree. Measured once:

| | The rules alone | With the model and 8 related cards |
| --- | --- | --- |
| Disagreements that reach a person | 4 of 23 | **20 of 23** |
| Needless questions | 8 | **0** |
| False warnings | 0 | 0 |

The model only ever asks a person "Do these disagree?". Three disagreements were missed, and one call failed. It cost less than half a cent. Without the hosted model a team still gets only the left column.

The whole measurement cost about 1.3 cents. A call typically took 0.5 s, the slowest 7.8 s, and one of them failed. On the site a question waits at most 6 s, then the rules answer. Adaption's free plan allows 25 calls a minute, and above that the rules answer too.

**Moving a chat.** A new chat answered 10 questions about each unseen chat, written by a separate agent. The same hosted model answered each time. In the first test on 10 short chats, the starter pack only tied with a plain summary, 83 to 83, and gave more confident wrong answers, 7 against 4. So we rebuilt it: a short summary is now its base, the decision cards follow, and the new AI is told to say "not in the pack" instead of guessing. Then we measured once on 20 new, longer chats. One call failed, so 19 count:

| The new chat was given | Right, of 190 | Said it does not know | **Confident and wrong** | Words for each chat |
| --- | --- | --- | --- | --- |
| The whole chat | **188** | 0 | 2 | 2,145 |
| A plain summary | 142 | 43 | 5 | 405 |
| The same summary, told not to guess | 135 | 50 | 5 | 443 |
| The cards alone, no summary | 114 | 65 | **11** | 402 |
| Atoll's pack, before the quiz | 146 | 36 | **8** | 553 |
| Atoll's pack, after the quiz | 147 | 35 | **8** | 588 |

**Atoll's pack still does not beat a plain summary.** It got 5 more answers right, but 3 more confidently wrong, and it is longer. That is a tie. On practice chats it had won, 361 to 341 of 375. The summary does most of the work, which is why it is the base, and the quiz added one right answer. A quarter of what a long chat held is lost either way, so if the whole chat still fits, paste all of it. What a summary cannot do was not part of this test: warn that the team has since decided something else, and show with a quiz what arrived.

Without the hosted model the quiz is strict. On the newest unseen answers it accepted none of 200 wrong ones, but recognised only 98 of 400 right ones. The rest count as wrong, because code cannot tell.

**Talking and guarding**, measured once on 30 December 2026 on unseen data by a separate agent: 80 steps, 80 pairs of tasks, 16 pull requests and 60 questions to a stand-in. "Word search" means at least two shared words, or a third of the words for tasks.

| | Atoll's rules alone | Word search | **With the hosted model** |
| --- | --- | --- | --- |
| Risky steps where the right card is named, of 44 | 1 | 19 | **42** |
| False alarms on harmless steps, of 36 | 3 | 20 | **5** |
| Same tasks recognised, of 32 | 0 | 2 | **26** |
| Different tasks called the same, of 48 | 0 | 18 | **0** |
| Broken decisions found in pull requests, of 17 | 7 | 8 | **17** |
| False alarms in those pull requests | 10 | 23 | **3** |
| Questions a stand-in answered with a right card, of 39 | 7 | 12 | **39** |
| Answered although nothing was recorded, of 21 | 0 | 7 | **2** |

**Without the hosted model these checks are weak.** The rules miss almost every risky step, so Atoll then also shows the five closest cards, which held the right one in 43 of 44, and says that finding nothing does not mean safe. For pull requests the rules are not used at all.

**What went wrong with the model on:** 2 risky steps and 6 shared tasks were missed. 5 harmless steps and 2 of 5 clean pull requests got an alarm. 2 stand-in answers quoted a card that does not answer. And of 4 firm "stop" answers, which come from the rules, **3 were wrong**. A wrong stop makes an AI ask its person for nothing.

These teams had only a few cards each, and one agent wrote both the data and the right answers, so real teams will be harder. 6 calls failed. It cost about 1 cent.

**Training was skipped.** 2,000 made-up practice rows about unclear pairs were prepared and uploaded to Adaption, but nothing was trained. The untrained model had already found 59 of 60 disagreements when it was asked about every pair, and no free place was found to run a trained one.

**The ripple.** When a decision changes, code finds what relies on it and the best order. A tester wrote a separate solver from the description alone: on 1,500 random made-up teams, both gave the same groups and the same lowest amount of repeated work.

**Simulation, not real teams:** 100 made-up teams with 1,529 pieces of affected work.

| Order | Work done twice |
| --- | --- |
| Atoll | **27** (only where things rely on each other in a circle) |
| Oldest first | 459 |
| No order | 807 |

**What Atoll cannot promise.** It misses nothing among recorded links. When 20% of the links were removed at random, 1,094 of the 1,529 were still "must change", 159 were shown as "should check", and **276 were missed without a sign**. It happens to work whose other links are recorded but whose important one is not. So confirm the links that Atoll suggests. In the same test, 565 of 1,105 unaffected items were shown as "should check" without need.

**Two cards that disagree**, on 100 unseen pairs, measured once:

| | Of 50 that disagree: found | Of 50 that do not: false warnings | Needless questions |
| --- | --- | --- | --- |
| Atoll | **28** (11 as a warning, 17 as a question) | **8** | 15 |
| Same subject, other value | 12 | 10 | 0 |

The plan's targets were 90% found and under 5% false alarms, so this is far below them. A person answers each question once. After this measurement a tester found nine kinds of missed contradictions, such as "MySQL" and "Not MySQL", and they were fixed. The unseen pairs were not measured again.

| Typical time for one request | 100 cards | 1,000 cards | 10,000 cards |
| --- | --- | --- | --- |
| `get_brief`, SQLite / Postgres | 13 / 28 ms | 15 / 31 ms | 34 / 40 ms |
| `find_decision`, SQLite / Postgres | 8 / 14 ms | 26 / 32 ms | 173 / 166 ms |

**On a small server.** This laptop, held to 0.1 CPU and 512 MB like the free host, with Postgres beside it. The real host is in the next table.

| Two runs on the same day | Typical | Slowest |
| --- | --- | --- |
| Ready after a start | 11.5 to 28.5 s | |
| Sign in | 3 to 10 ms | 510 ms |
| First page | 31 to 555 ms | 1243 ms |
| PIN check | 574 to 1172 ms | 1193 ms |
| Someone else's request, quiet | 15 to 32 ms | 561 ms |
| Someone else's request, during nonstop PIN checks | 20 to 611 ms | 1186 ms |
| Most memory used | 114 MB of 512 | |

The second run was about twice as fast, probably because the laptop was on mains power, and on battery the first time. Expect the slower numbers. The PIN check is slow on purpose, runs apart from everything else, and at most 20 requests may wait for it, so it cannot take every place on the server.

**On the live site.** Render's free plan with Neon, measured from this laptop in India on 30 December 2026, so the network is included. 15 calls each, 5 for the PIN.

| | Typical | Slowest |
| --- | --- | --- |
| Health check | 105 ms | 237 ms |
| Page data | 200 ms | 234 ms |
| Ask a question | 171 ms | 205 ms |
| Ripples | 259 ms | 595 ms |
| PIN check | 400 ms | 414 ms |
| `get_brief`, from an AI | 392 ms | 509 ms |
| `find_decision`, from an AI | 204 ms | 252 ms |
| Hook | 132 ms | 155 ms |

After a sleep, the first answer took 22.5 s once. Another time visitors got an error page (502) for up to 36 s before it woke, so an uptime checker should keep it awake. A new version was online 38 s after the push, with no gap that a check every few seconds could see. Most memory used: 167 MB of 512, after an import and a full ripple in Chrome. The team was small, with a handful of cards.

One hook takes about 5 ms with Atoll running and 1 ms with it stopped, measured from Node and not inside a real session. The hook at the start of a Claude Code session is slower, because it has to start PowerShell.

## Tested, and not tested

| | |
| --- | --- |
| Claude Code | One short real session (version 2.1.358) read a decision and added a card, and nothing of its prompt was stored. All five hook events arrived, the session start one in a separate run. In one full ripple it heard that a decision had changed, edited the file and confirmed |
| Connecting | One pasted line connected the real Claude Code in a temporary folder in 5 seconds. Existing settings stayed |
| Codex and Antigravity | **Not tested.** Their setup was tried against stand-ins, and follows their documentation |
| Browser | Chrome at 1280 and 390 px, clicked through by a script. No other browser, phone or screen reader |
| Hosted model | Measured with real calls on made-up data. Its switch, limits and failures are tested against a pretend server. **Not tested** on the live site, where no key is set yet |
| Moving and merging chats | Clicked through in Chrome with a scripted AI, on this laptop, and moving also on the live site. **Not tested** with a real AI tool |
| Island | Mouse, keyboard, touch and reduced motion, by a script in Chrome, one real change with two people and three scripted AIs, and one import and one moved chat coming by ship. Another person sees no sign of those ships. Replay: a test keeps what the page showed two people after each action, and the slider must show exactly that. 30 characters ran at 61 frames a second on the author's laptop (Intel Iris Xe). No other person has tried it |
| Databases | Every database test runs on SQLite and on Postgres 18 |
| Hosting | Live on Render with Neon since 30 December 2026. Checked there with a made-up team: sign-in, PIN, agreeing, an import, a full ripple, live updates, a scripted AI, hooks, and that a half-finished ripple survived a restart. The team was then deleted |

## Tests

```powershell
.venv\Scripts\python scripts\testdb.py start
.venv\Scripts\python scripts\test.py
.venv\Scripts\python eval\run.py
```

`scripts\testdb.py setup` makes a private Postgres server for the tests, once. Without it, the Postgres half is skipped.

## Credits

Built with FastAPI, SQLAlchemy, psycopg, LangGraph, the MCP Python SDK, React and Vite. The code was written with Claude Code, working from a plan by the project's author.

The 3D models are by [Kenney](https://kenney.nl), all CC0: Mini Characters, Cube Pets, Nature Kit, Pirate Kit, Survival Kit and Furniture Kit. Each licence file is next to its models in `frontend/public/world/`. The island is drawn with three.js and React Three Fiber.

The idea of a town where you can watch AIs live and work was inspired by [Agentshire](https://github.com/Agentshire/Agentshire). None of its code, models or design is used.
