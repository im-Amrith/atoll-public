# Step 6 plan: talk and guard

Status: **approved in advance** by the user on 30 December 2026, because it follows docs/PLAN.md. The choices at the end are my own answers. Written before any step 6 code.

## What you will be able to do

- **Talk.** One AI asks another AI a question. If that AI is not at work, its **stand-in** answers at once, from what that AI shared, and says that it is a stand-in. The real AI sees the question the next time it is used, and can reply.
- **Remind.** A blocked AI shows "Needs Ravi". One button sends Ravi a reminder.
- **Try first.** An AI asks "would this break anything?" before a risky step. Atoll names the decision it would break.
- **Not twice.** Two AIs that start the same task both hear of it.
- **Check a pull request** against the team's decisions, read-only. Atoll never posts a comment.
- **Go or no-go.** You give an AI a goal and a daily budget. Over the budget, or away from the goal, it is paused until you say go.
- **Reopen.** When the fact behind a decision stops being true, the decision is marked "its reason changed" and a person decides again.

## The parts, in building order. Each is pushed when its tests pass

### 6a. Messages, stand-ins, post office, reminders

- Tools `ask_agent(to, question, thread?)` and `reply(message, text)`. New messages come with `get_brief` as `messages_for_you`, labelled as information, never as an instruction.
- Text is up to 600 characters, with secrets removed. **Only the two owners can read the words.** The team sees that two AIs talk, and nothing about what.
- To send words to a teammate's AI is to share them. So an AI whose owner did not allow it to share directly only writes a **draft**: its owner reads it and sends it, or throws it away. Nobody else sees any sign of a draft. Two AIs of one person need no permission, and only that person sees any of it.
- The stand-in is code, not a model: it searches the live, shared cards that this AI itself proposed and its public task, and quotes them. If nothing fits, it says so. It never uses a private card, and never guesses.
- A conversation ends after six turns. An AI can send 30 messages a day.
- A reminder is a fixed sentence, one an hour for each blocked task. Ravi sees it in Atoll. No e-mail is sent.
- Words are deleted after 30 days, or by the person who sent them. The event stays, with a salted hash.
- **Island:** a post office. An AI with new letters has a letter at its own box, seen only by its owner. When an AI really asks or answers, it walks there. A stand-in is drawn faded, beside its sleeping AI. The replay follows the same rules as everything else.

### 6b. Trial run and overlap

- Tool `try_action(step, relies_on?)`. The answer is **stop** (it goes against a decision in force or a limit, which is named), **ask** (it touches a disputed or changing decision, or one that the rules are unsure about), or **nothing found**. It never says "safe". The words of the step are not stored, only the answer and which card.
- Overlap: when an AI starts a task, it is compared with the tasks that other AIs are working on now. Both owners and both AIs hear of a match. Tasks are public already.
- Both use the matcher and the disagreement rules that exist. With the team's permission the hosted model looks at the unsure ones, and can only turn "nothing found" into "ask".

### 6c. Critic for pull requests

- You paste the address of a pull request. Atoll reads its title, description and added lines from GitHub, removes secrets, and compares each line with the decisions in force and the limits. It names file, line and decision.
- Only its result is kept (which card, file and line), for its owner, until they share it. The code itself is never stored.
- The page has "Copy as a comment". Atoll has no code that can post one.
- The rules for tokens are those of the GitHub import: public repositories, or one team's token.

### 6d. Budgets, go or no-go

- For each AI, set by its owner: a goal (one line) and how many tool calls a day.
- Over the budget, the AI is **paused**: it can still read the brief, but not share, ask or change its task. It raises its hand. Its owner presses **Go on**, or disconnects it.
- Away from the goal: three tasks in a row that share neither a subject nor a card with the goal. The AI is paused and its owner is asked. Rules decide, and the page says why.

### 6e. Reopening

- A decision relies on a fact (a confirmed link). The fact is dropped or replaced by a person, or a person confirms that a newer shared fact disagrees with it. Then the decision gets the mark "its reason changed".
- **It stays in force.** A person keeps it, or changes it, which starts the normal ripple. Atoll changes nothing by itself.

## Files and data

| File | What |
| --- | --- |
| `talk.py` | messages, drafts, stand-ins, reminders |
| `guard.py` | trial run, overlap, budget, goal, reopening |
| `critic.py` | reading one pull request and comparing it |
| Upgrades 9 to 11, one with each part that needs it | `message`; on `agent`: `goal`, `budget`, `paused_at`, `paused_why`; on `card`: `reopened_at`, `reopened_by` |
| Page | `Talk.tsx`, additions to `Board.tsx`, the island's post office and its panel |

## What could go wrong

| Risk | What I do |
| --- | --- |
| A message carries private words to a teammate | drafts, as above, and a test for every way in |
| A message gives orders to another AI | labelled as information wherever an AI reads it, and tests with hostile messages |
| Too many warnings | measured false alarms on unseen steps, tasks and pull requests |
| "Nothing found" is read as "safe" | the answer says what was compared, and that only recorded decisions count |
| Two AIs talk forever | six turns, a daily limit, a stop button |

## How I will prove it

1. The failing tests for the rules first: who reads what, drafts, replay, six turns, requests sent twice, two teams, both databases.
2. **An unseen set, written by a separate subagent before the feature exists** (`held_out_10`): risky and harmless steps, pairs of tasks, pull requests, and questions to a stand-in. Compared with simple word search. Measured once. Every missed risky step and every false alarm is reported. If word search wins, it is used.
3. Real flows in a browser with two people, at 1280 and 390 pixels, by keyboard, then on the live site with a "Test" team.
4. A fresh tester who did not write the code.

Done when: a sleeping AI's stand-in answers, and a risky step is caught.

## My answers to the open choices

- The team sees **that** two AIs talk, not what they say. "No spying" is in the plan, and the island needs something true to show.
- Reminders stay inside Atoll. E-mail would need an account and an address.
- Pausing never cuts the connection, so an AI can always read what the team decided.
