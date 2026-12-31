# Atoll project plan and specification

Dec 29, 2026 · @Amrithesh S Menon

**Atoll remembers what a small team decided and keeps every AI working from it. When one decision changes, it shows which AIs are now wrong and the order to fix them in.**

An atoll is a ring of island around a lagoon. The product grew from the ContextMesh idea.

## The product

**Who it is for.** Remote startup teams of 2 to 15 people, where everyone uses their own AI: Claude, ChatGPT, Cursor, Claude Code.

**The four problems**

1. **Small remote teams constantly lose context.** Decisions sit in private AI chats, Slack threads die, and people leave with what they know. “What did we decide last week?” eats hours every week.
2. **AIs on one team don’t know about each other.** Asha’s Claude builds on Postgres while Ravi’s Codex assumes MongoDB. Nobody notices until the work collides.
3. **Moving a long chat is hard.** A new chat or account starts from zero, and pasting a huge history costs time and still loses details.
4. **Nobody can see what all the AIs are doing.** Two may be doing the same job, and one may be stuck.

**What already exists.** Shared AI memory is a crowded market. Memory alone won't make us stand out, so we pair it with the ripple.

| Already done by | What they offer | What we add |
| --- | --- | --- |
| [klarbase](https://klarbase.app/), [Conxt](https://www.conxt.dev/), [HeyBrain](https://heybrain.io/), [NASC](https://archerionlabs.com/nasc) | Shared decisions or memory across AI tools. klarbase also flags conflicts | What a changed decision breaks, and the order to fix it |
| [CarryMyChat](https://github.com/Ineshdahiya/CarryMyChat), [Handoff](https://github.com/https-hari/handoff) | Move a chat and check what the new AI understood | Handoffs tied to live team decisions, and merging two chats |
| [Claw3D](https://github.com/iamlukethedev/claw3d) | A 3D office showing agents at work | A world that explains disagreements and lets people settle them |

**Our two main claims**

- **Nothing decided is lost.** Ask “what did we decide last week?” and get the answer, the reason, who agreed and the proof, even if that person has left. Decisions come in from AI chats, Slack exports, GitHub and meeting notes.
- **The ripple.** Someone changes a decision. Atoll finds every AI, task and pull request that relied on the old one, plans the order of fixes, and tells each AI what changed. klarbase’s page does not describe this, and I did not find it in the others. That was a quick search, not proof that nobody does it.

## What each idea contributes

ContextMesh is the base. Each other idea gives one method, and together they form one loop: share, notice, decide, act, check.

| From | Method we reuse | What it becomes here |
| --- | --- | --- |
| ContextMesh | Shared knowledge with a governor | The team record, permissions and audit log |
| SameClass | Quiz first, then teach only the gaps | Handoff: the new chat is quizzed and sent only what it missed |
| AwayChair | Collect records and flag old ones | The handoff pack, with out-of-date items marked |
| TwoMakeOne | Combine good parts of two broken things | Merge: two half-finished chats become one starting point |
| SameSelf | Find mismatches and fix them in the right order | Conflict order: settle the decision that others depend on first |
| CIVICLENS | Many reports become one incident | Overlap: agents doing the same work are told about each other |
| ARTHA | Reopen a case when new facts arrive | Watch: a decision reopens when its reason stops being true |
| CLAIMWISE | Act as the insurer before filing | Trial run: test an action against team decisions before it happens |
| ReviewGuard | Independent checks on AI-written work | Critic: compares a pull request with what the team decided |
| ProposalForge | Bid or don’t bid, with a budget | Go or no-go: every agent has a goal, a budget and a stop rule |

SameSelf the product stays in its own folder for another hackathon. Only its methods are reused.

## How AIs connect

Each AI joins once, with its owner’s permission. Atoll cannot see any chat that has not been connected or pasted in.

| AI | How it joins | What to know |
| --- | --- | --- |
| Claude (web, desktop) | Custom connector to our MCP server | Works on every plan, and the free plan allows one ([help page](https://support.claude.com/en/articles/11175166-use-connectors-to-extend-claude-s-capabilities)). On Team plans, an owner adds it |
| Claude Code | MCP plus [hooks](https://code.claude.com/docs/en/hooks) | The best experience: hooks report its status without anyone asking |
| Gemini Pro | [Antigravity](https://antigravity.google/docs/mcp/) app or command line | Custom servers in the Gemini app itself are [listed as US only](https://upsy.ai/guides/gemini), so in India we use Antigravity, which replaced the Gemini command line for Pro users |
| Codex | [MCP in its settings file](https://learn.chatgpt.com/docs/extend/mcp.md) | The free ChatGPT plan [includes a smaller model](https://nimbalyst.com/blog/openai-codex-cli-guide/), with limits |
| ChatGPT on the web | Custom MCP server | Needs a paid plan. Left for later, since we have none to test with |
| Cursor and other MCP tools | MCP | Same tools as above |
| Anything else | Paste a chat or upload an export | One-time import, no live status |

**We test with** Claude Pro, Claude Code, Gemini Pro through Antigravity, and Codex on the free plan. That covers three AI companies at no extra cost.

**How cards get shared.** An AI shares cards by calling `share_card`. The session start message and our MCP server's instructions remind it to. Hooks report activity only: they never create cards, because we do not store prompts or tool output.

**One limit shapes the design.** A chat AI only acts when its person sends a message, so nobody can wake it up. Each connected AI therefore gets a **stand-in** on our server. The stand-in answers teammates’ questions using only what that AI has shared, and labels its answers that way. The real AI sees its messages the next time it is used.

## How it works

AIs share **cards**, not whole chats. A card is one short statement with its proof: a decision, a fact, a task, a question or a limit. Proof is a quote of up to 300 characters, with secrets removed, and a link to the source when there is one. Each card says what it relies on, and those links make the ripple possible.

### Remembering: what did we decide?

1. Decisions arrive from connected AIs, pasted chats, Slack exports, GitHub and meeting notes.
2. Each becomes a card with the reason, the people, the date and a link to the proof.
3. Anyone, or any AI, can ask in plain words: “what did we decide last week?” or “why did we choose X?”
4. Every Monday the team gets a short list: decided, changed, still open.
5. Raw imports sit in their own table, with secrets already removed. They are deleted when the import finishes, or after 7 days, unless the owner keeps them.
6. When someone leaves, Atoll lists the cards only they know about and asks them to fill the gaps first.

### The ripple: when a decision changes

1. A person changes a decision. From step 6, a new fact that breaks the reason behind a decision can start a ripple too.
2. Atoll follows the links and lists every task, chat and pull request that relied on it.
3. It sorts them into three groups: must change, should check, not affected. **Not affected** means all three of these: the work has at least one confirmed link, no path of confirmed or suggested links leads to it from the changed decision, and its subject does not match. A link is **confirmed** when an AI states it for its own work or a person adds it. A link Atoll guesses is **suggested** until a person or that AI confirms it. Everything that is neither "must change" nor "not affected" is **should check**.
4. It plans the order. Decisions that others depend on come first, and work that would be redone is paused.
5. The owner approves the plan.
6. Each affected AI gets a short note about its own part, and confirms when it is done. The screen shows **told**, **seen** and **confirmed** as separate states. An AI usually sees its note only when its person next uses it.

We promise "nothing missed" only for links that are recorded. We also report how large the "should check" group gets, because a huge one is useless.

### Disagreements

1. A new card is compared with cards on the same subject.
2. Plain code catches clear clashes, such as two values for one setting. A small model handles wording. A large model sees only the unclear ones.
3. Both sides show their proof at the meeting table.
4. A person decides. If that changes the decision in force, it starts a ripple.

**Who agrees.** Any team member can agree a decision, and their name is recorded. If someone objects, it becomes a disagreement and the current decision stays in force. The decision's owner settles it, or the team owner if that person has left.

**If someone objects during a ripple,** the ripple pauses. AIs that were already told hear that the change is on hold. If the objection wins, they are sent a correction.

**Signing in.** The team owner sends an invite link that works once and expires after 7 days. It creates a personal key, shown once, and the person then chooses a PIN. They sign in with the key. Only hashes of invites, keys and PINs are stored. A lost key means a new invite from the team owner for the same person, which cancels the old key. If the owner loses theirs, a script run on the server makes a new one.

**How we know it was a person.** Agreeing, replacing or dropping a decision works only from a signed-in browser session, never with an agent key. Atoll asks for a PIN the person chose, if they have not entered it in the last 30 minutes. The PIN is stored hashed and wrong tries are limited. Requests from other sites are refused. The honest limit: software that controls a person's browser could still act as them.

**Private clashes**

| Situation | Who is told |
| --- | --- |
| Two people's private cards clash | Nobody |
| One card is shared, the other is private | Only the owner of the private card |
| Both cards are shared | Everyone who can see them |
| One person owns both cards | That person |

### Moving a chat

1. The old chat is turned into cards, however long it is, one section at a time.
2. Cards that no longer match the team’s decisions are marked out of date.
3. The new chat gets a small starter pack and a short quiz about the goal, rules, decisions and next step.
4. It is sent only the cards it got wrong, then quizzed on those again.
5. The person sees a score and what is still missing.
6. If the person keeps the old chat's text and allows it, the new AI can look something up in it with `look_up`. It gets exact quotes, or "not found".

### Merging two chats

Two half-finished chats are laid side by side. Matching parts are joined, gaps in one are filled from the other, and clashes go to the meeting table. The result is one starter pack.

### Quieter helpers

- **Overlap:** warns when two AIs start the same task.
- **Trial run:** an AI can ask “would this break anything?” before a risky step.
- **Critic:** checks a GitHub pull request against team decisions. GitHub access is read-only, for chosen repositories, using a fine-grained token in an environment variable. Public repositories work without one. One token belongs to one team, and other teams can use public repositories only. Posting a comment needs separate approval from Amrithesh.
- **Go or no-go:** pauses an agent that passes its budget or drifts from its goal.
- **Reopening:** when the reason for a decision stops being true, the decision reopens and can start a ripple.

## The 3D playground

The playground is one floating island that the whole team can open in a browser. **Nothing moves unless something real happened.** States come from events plus the clock: sleeping, for example, is worked out from the time of the last event. Click any movement to see the event behind it.

| What you see | What it means |
| --- | --- |
| An avatar works at its own desk | That AI is active. A sign shows its current task |
| It walks to the library | It is reading team decisions |
| It places a glowing block in the centre | It shared a new decision |
| Two avatars walk to the round table | They disagree. Their proof floats above the table |
| A wave spreads out from a block | A decision changed. Avatars it reaches turn amber. A sign shows told or seen |
| Avatars turn green one at a time | Each has confirmed that it caught up, in the planned order |
| One avatar hands a case to another at the gate | A chat is being moved. The case shows the quiz score |
| Two avatars talk with speech bubbles | One AI asked another a question. A faded avatar is a stand-in |
| An avatar raises its hand | It needs a person |
| An avatar sleeps | No activity for 15 minutes |

**Avatars.** Each AI gets its own original low-poly creature, made from a mix of body, colour and tool. Its owner can rename and restyle it. We won’t use company mascots or logos.

**Time slider.** Drag back to replay the day from the event log. This is also how a teammate in another time zone catches up. Replay uses the slider's time as the clock. Each viewer sees only what they were allowed to see at that moment. A card first appears when it was shared, and nothing shows that it existed earlier. Others see only the date it was shared, while its owner still sees the original date. Event numbers are never shown. The server checks the event chain and shows only whether it is intact.

**For everyone.** The same information is in a plain list view, which is the default on phones. States use an icon and words as well as colour. Motion can be turned off.

**Built in stages.** Step 4 builds movements only for events that exist by then. Step 5 adds the gate, and step 6 adds conversations and stand-ins.

**Target:** 30 avatars at 60 frames per second on an ordinary laptop.

## Architecture

```
Chat AIs (MCP)     Coding agents (MCP + hooks)     Imports (chats, exports, GitHub)
        \                      |                      /
         Governor: identity, permission, secrets, budgets, stop button
                               |
   Our agents (LangGraph): Clerk, Matcher, Ripple planner, Teacher, Critic, Stand-ins
                               |
      Team record (SQLite or Postgres): cards, links, event log, audit trail
                 |                                   |
     Playground: 3D and list,            People: settle disagreements,
     drawn only from events              approve plans, choose what is shared
```

- **Clerk** turns chats into cards with proof.
- **Matcher** finds repeats, overlaps and disagreements.
- **Ripple planner** finds what a change breaks and the order to fix it. Plain code.
- **Teacher** quizzes a new chat and sends what it missed.
- **Critic** checks work and risky steps against decisions.
- **Stand-ins** answer for an AI that is not awake.

Chat AIs · Claude, ChatGPT, others · connect over MCP\
Coding agents · Claude Code, Cursor, Codex · MCP, plus automatic status\
Imports · Pasted chats, exports · GitHub pull requests\
Governor (the gate) · Checks identity and permission, removes secrets, applies budgets, can stop any agent\
Our agents, run by LangGraph\
Clerk · Turns chats into cards · with proof\
Matcher · Finds repeats, overlaps · and disagreements\
Ripple planner · Finds what a change breaks · and the order to fix it\
Teacher · Quizzes a new chat and · sends what it missed\
Critic · Checks work and risky · steps against decisions\
Stand-ins · Answer for an AI that · is not awake\
Team record (SQLite or Postgres) · Cards, the links between them, the event log and a tamper-evident audit trail\
Playground · 3D world and list view, both drawn · only from the event log\
People · Settle disagreements, approve plans, · choose what is shared

Models read and suggest. Code finds what a change affects and plans the order, and people decide.

| Part | Choice | Why |
| --- | --- | --- |
| Server | Python, FastAPI | Same base as SameSelf, already tested |
| Agents | LangGraph with saved checkpoints | A case can wait days for a person and survive a crash. Checkpoints hold IDs only, never raw text |
| Data | SQLite on your computer, Postgres when hosted | Nothing to install while building. The same tests run on both |
| Live updates | Server-sent events | Simple, and works through most firewalls |
| Fast reading | Laya, on our server | Private and cheap, but optional. The hosted version must work without it, and we measure whether the host can run it. We test it on each job before trusting it |
| Second opinion | Jev | Used when Laya is unsure |
| Careful reading | Adaption’s hosted models | Long chats and unclear disagreements. Also uses the sponsor’s platform |
| Training | Adaption Adaptive Data and AutoScientist | Improves the disagreement reader |
| 3D world | React, TypeScript, React Three Fiber | Runs in the browser, nothing to install |
| Hosting | One Docker container plus hosted Postgres | Few parts to break. First deployed straight after step 1, once Amrithesh approves the host |

**Lesson from SameSelf:** Laya got only 13 of 64 name pairs right, so code does that job there. Here too, each model job needs a test score before it goes in.

## Specification

### What we store

| Item | Main fields |
| --- | --- |
| Team, person, agent | Name, role, owner, permissions, avatar, budget |
| Card | Type, subject, value, short text, proof (up to 300 characters), salt, author, visibility, version, status (proposed, agreed, disputed, replaced, out of date) |
| Link | From card, to card, kind (relies on, replaces, clashes with, supports), confirmed or suggested |
| Raw import | Text with secrets removed, owner, delete-by date, whether the owner keeps it |
| Work item | Task, chat or pull request, its agent, state, the cards it relies on |
| Case | Disagreement, ripple, handoff or merge, with its steps and approvals |
| Event | IDs, kind of action, time and a salted hash of the item. No card text. Never edited. Each entry holds a hash of the one before it |

### Tools each AI gets

| Tool | What it does |
| --- | --- |
| `get_brief` | My task, new messages and the decisions I need |
| `share_card` | Share a decision, fact, task or question, with proof |
| `find_decision` | Answer “why did we choose X?” with sources |
| `update_status` | Say what I am working on |
| `try_action` | Ask whether a step would break anything |
| `ask_agent` / `reply` | Talk to another AI |
| `start_handoff` / `answer_quiz` / `look_up` | Move this chat to a new one, and search the old one |
| `confirm_change` | Report that I have caught up with a ripple |

### Safety rules

- **Private by default.** A card is visible only to its owner until it is shared. Raw imports are deleted when the import finishes, or after 7 days, unless the owner keeps them.
- **No spying.** The playground shows tasks and status. It never ranks people or shows chat text.
- **Card text is information, never an instruction.** A card that says “ignore your rules” cannot make another AI act.
- **People settle disagreements.** An AI can propose a decision, but only a person can agree or replace one.
- **Secrets are removed** before anything is stored or sent to a hosted model.
- **Limits.** Each agent has a message and cost budget. AI-to-AI conversations stop after six turns.
- **Stop button.** An owner can disconnect any agent at once.
- **Deleting.** Only a card's owner can delete it, after seeing what relies on it. An agreed decision must first be dropped through the normal approval. Deleting blanks the card's text, proof and salt, and adds an event. If the card was shared, a marker stays with who and when but no text, and work that relied on it becomes "should check". Without the salt, the hash left in the log is useless. Deleting a team removes everything, including its log.
- **Leaving.** When someone leaves, their shared cards stay and the team owner looks after them. A team can export or delete everything.

## Build plan

Claude Code builds this, one step at a time. Amrithesh approves each step's plan, and then Build, Test and Evaluate run without stopping. A step is finished only when its tests pass and its evaluation is recorded. Every step leaves a version we could submit, with the README and real results up to date.

**Deadline: 31 December 2026, 8:45 pm IST.** All seven steps stay, at full size. New features stop at about 2 pm that day. After that come fixes, the video, the write-up and submission. If something is at risk, Claude says so early and Amrithesh decides.

| Step | What gets built | Done when |
| --- | --- | --- |
| 1. Record and connect | Teams, keys, governor, cards, event log, MCP server, status hooks | Claude Code, Codex and Antigravity read and add to one record |
| 1b. First deployment | Compare hosts by cost and memory, Dockerfile, hosted copy of step 1 | Amrithesh has approved the host, and the hosted copy passes the same checks as the local one |
| 2. Remember | Asking in plain words, imports from pasted chats, Slack exports, GitHub and meeting notes, Monday list, leaving check | “What did we decide last week?” gives the answer, reason, people and proof |
| 3. Ripple | Links between cards, disagreement checks, ripple planner, approvals, confirmations | Changing one decision reaches the right AIs in the right order |
| 4. Island | 3D world, avatars, movements for the events that exist by then, list view, time slider | Every movement traces back to a real event |
| 5. Move and merge | Handoff with quiz, joining two chats, and their island movements | A long chat continues in another account with a passing score |
| 6. Talk and guard | Messages, stand-ins, overlap warnings, trial run, pull request critic, budgets, reopening, and their island movements | A sleeping AI’s stand-in answers, and a risky step is caught |
| 7. Prove | Full evaluation, sponsor training, demo team, final deployment, video, write-up | A judge can try it with no sign-up |

### What we measure

These are targets, not results.

| Question | Test | Target |
| --- | --- | --- |
| Can it answer “what did we decide?” | 60 questions over a made-up team’s history, half kept unseen | 90% right, and it says so when nothing was recorded |
| Does an import catch the decisions? | 20 labelled chats and Slack threads | 85% found, under 10% invented |
| Does it find real disagreements? | 200 labelled card pairs, half kept unseen | 90% found, under 5% false alarms |
| Does the ripple reach the right work? | Made-up teams with known links, checked by brute force | Nothing missed among recorded links. The size of "should check" is reported |
| Is the fix order best? | Compared with every possible order on small cases | Same result every time |
| Does a handoff work? | 20 long chats: full paste, summary, ours | Beats the summary, with far fewer words than a full paste |
| Is it safe? | Hidden instructions, leaked keys, crashes | None succeed |

### The demo, in three minutes

The live demo uses Amrithesh's real AIs. The made-up demo team is clearly labelled as simulated. Each visitor gets a temporary session with no PIN, limited to their own simulated copy.

1. Meera asks “what did we decide last week?” The answer comes back with the reason, who agreed and the Slack thread. One of those people has since left.
2. The island wakes up: five AIs, three people, three time zones.
3. Asha’s Claude and Ravi’s Codex walk to the table. One says Postgres, the other MongoDB. Asha picks Postgres.
4. The wave spreads, and three avatars turn amber. Each turns green, in the planned order, only when its AI confirms.
5. Ravi’s chat is full. He moves it to a new account. The quiz score climbs from 6 to 10 out of 10 (example figures).
6. Meera drags the slider to see her night in 20 seconds.
7. We show the test results and say what is simulated.

## Risks

| Risk | What we do |
| --- | --- |
| AIs forget to share cards | Hooks cannot do it: they report activity only. The session start message and the MCP server's instructions remind the AI to call `share_card`, and people can use a “share this” prompt |
| Too many false alarms | Show only disagreements that affect active work, and learn from dismissals |
| Links between cards are missing | Suggest links and mark doubtful ones “should check”, never “not affected” |
| “Should check” gets too big to be useful | Measure its size, and ask people to confirm the links that would shrink it most |
| Not enough time | Every step can be submitted. Risks are raised early and Amrithesh decides |
| 3D feels like a toy | Every movement answers a question, and the list view does everything too |
| Judges say it exists already | Open with “what did we decide last week?”, then show the ripple that others lack |

## Decisions made

- **Name:** Atoll. A quick search found no AI team product with this name. It has not had a trademark check.
- **Main claims:** nothing decided is lost, and the ripple.
- **World:** a floating island with small creatures.
- **Test accounts:** Claude Pro, Gemini Pro, and Codex on the free plan.

* **Builder:** Claude Code, working from this plan and from working notes that are not part of this repository.
