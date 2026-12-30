# Step 5 plan: move a chat, and merge two

Status: **approved in advance** by the user on 30 December 2026, because it follows docs/PLAN.md. The choices at the end are my own suggested answers. Written before any step 5 code.

## What you will be able to do

- **Move a chat.** Bring in a long chat, as you import one today. Atoll makes a small **starter pack**: the goal, the rules, the decisions and the next step. Paste it into a new chat, in any tool or account.
- **Check that it arrived.** The new AI gets up to 10 questions. Atoll sends it only the cards it got wrong, then asks those again. You see the score climb, and what is still missing.
- **Merge two chats.** Lay two imports side by side: what matches, what only one has, and where they disagree. You settle the disagreements, and get one starter pack.

## How a move runs

1. The chat is imported as in step 2: secrets removed, read one part at a time, whatever its length. You review what was found and add the **goal** and the **next step** in one line each. Atoll suggests both from the end of the chat.
2. Each card is compared with the decisions in force. One that no longer matches is marked **out of date**, and the pack gives the team's decision in its place, saying so.
3. You press **Make the starter pack**. It has a short code that the new AI uses with `start_handoff`. A chat without Atoll connected can take part too: you paste the questions, and paste its answers back.
4. The AI answers with `answer_quiz`. **Code marks the answers** against the card: the same choice, number, date or name, using the rules that already compare choices. If the rules cannot tell and the team allows the hosted model, the model may say "same" or "not the same". If it is still unclear, the answer counts as wrong.
5. It is sent the cards behind its wrong answers, then asked those again. At most three rounds.
6. You see each round's score, what is still missing, and **Finish**. A passing score is 8 of 10, or 80% of a shorter quiz.

## How a merge runs

1. Choose two of your imports, or two sets of your cards.
2. Atoll sorts the cards into four groups: **in both**, **only in the first**, **only in the second**, **they disagree**. The subject matcher and the disagreement rules do this. They exist already.
3. You settle each disagreement by choosing a side, or leave it open. An open one goes into the pack as open, never as decided.
4. The result is one starter pack, and the same quiz can follow.

Settling here chooses only what goes into **your pack**. It never agrees, replaces or drops a team decision. If two shared cards disagree, the normal steps with a PIN apply.

## Files and data

| New | What it holds |
| --- | --- |
| `pack.py` | Which cards go into a pack, the questions, and marking. Pure code with no database |
| `handoff.py` | Making a pack, the rounds, merging. Writes through `record.change` |
| `Move.tsx` | The pack, the score and the merge page |
| Upgrade 6 | `handoff` and `handoff_answer`. IDs, rounds and right or wrong only |
| `start_handoff`, `answer_quiz` | Two new tools for AIs |

The AI's answers are marked and then thrown away. Only right or wrong is kept. **Changed while building:** the rounds are rows in the database, without LangGraph, because nothing has to wait or go on by itself.

## Privacy and safety

- A pack belongs to the person who made it, and holds only cards that this person can see. Its code works only for that person's own AIs, once, for 24 hours, and only its hash is stored. A pasted pack is the person's own choice to show, and the page says so before copying when it holds private cards.
- Card text in a pack has the same label as everywhere: information, never an instruction.
- The quiz never gives away the right answer before the AI has answered.
- Only the person sees that a chat was moved, and the score. Sharing the score is not built yet.

## Risks

| Risk | What I do |
| --- | --- |
| The quiz only tests copying from the pack | Questions use other words than the card, and ask for the reason, what was ruled out and what comes next. The test below asks its own questions, not the quiz's |
| Marking is too strict or too kind | Marking is tested on labelled answers. Unclear counts as wrong |
| An important card was never found in the chat | You review the cards first. The page says how many parts were read and what was only "maybe" |
| The pack is too long | At most 30 cards. The pack says how many were left out |

## How I prove it

- Tests first for: another person cannot use or see a pack, no answers stored, no agreeing through a merge, a pack code works once, a repeated answer does not count twice, and nothing out of date is given as current.
- **20 long chats, half of them unseen**, written by a separate agent before the feature, each with 10 questions and answers. Compared: the full chat, a plain summary, and Atoll's pack. The same hosted model answers from each. Measured: right answers, confident wrong answers and number of words. It costs a few cents.
- A labelled set of right and wrong answers for the marking.
- One move and one merge in the browser at 1280 and 390 px, one with the real Claude Code, then a fresh tester.

## Order of work

1. The 20 chats, by a separate agent. 2. `pack.py` and marking. 3. Upgrade 6 and the rounds. 4. The two tools. 5. The page. 6. Merging. 7. Test, evaluate, push. The movement at the gate comes with the island, after the look is approved.

## Choices I made for you

1. **You review before the pack is made.** Atoll never moves a chat by itself.
2. **Pass at 80%.** The page always shows the number, not only "passed".
3. **Three rounds at most.** After that a person looks.
4. **Only your own chats and cards** can go into your pack.
