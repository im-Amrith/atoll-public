# Evaluation

Every number that was measured, good and bad. The first screen of the README shows five of them. Nothing was left out when these tables moved here from the README on 31 December 2026.

How it was done: separate AI agents wrote the unseen examples before each measurement, and each set was measured once. After a result was used to change something, that set counts as spent and a new one was written. All examples are made up. Raw numbers are in `eval/results.json`.

## The plan's targets, met or not

| The plan asked for | Result on unseen data | |
| --- | --- | --- |
| 90% of questions answered right | 92% with the hosted model on the newest set (55 of 60), 75% on the set before. The rules alone: 13% and 20%. 3 confident wrong answers on the newest set, over our limit of 2 | ◐ Met once, with too many confident wrong answers |
| 85% of decisions found in chats, under 10% invented | 89% found and 1 of 41 invented with the model. The rules alone: 53% found, and about half of the proposals were wrong | ✓ Met only with the model |
| 90% of disagreements found, under 5% false alarms | 20 of 23 (87%) in whole teams with the model, no false alarm. On single pairs 30 of 60, with 4 false warnings of 60 | ✕ **Not met** |
| The ripple misses nothing among recorded links | The same groups as a separate solver on 1,500 random teams | ✓ Met |
| The best order to fix things in | The same lowest amount of repeated work on the same 1,500 teams | ✓ Met |
| A moved chat beats a plain summary | With lookup in the old chat: 191 against 151 right of 200, but 7 against 4 confident wrong answers. Without lookup it is close to a tie, 157 against 151 | ◐ More right answers, but not fewer wrong ones |
| No hidden instruction, leaked key or crash succeeds | Every written attack in the tests fails. But 2 of 60 secrets were not recognised on the newest set, and 16 of 60 on the one before | ✕ **Not met** for secrets |
| 30 characters at 60 frames a second | 61, on the author's laptop | ✓ Met |

## The failure drill: real agents while things break

Measured on 31 December 2026 with `eval/crew.py`. Each of 20 made-up changes ran in its own demo copy, on a real server process with Postgres and the real hosted model. In every one we broke something: once, several times, or all the time. We did this four times. Each time a separate AI agent wrote 20 new changes and the answer key, and the Critic never sees that key.

| | 1st | 2nd | 3rd | **4th** |
| --- | --- | --- | --- | --- |
| Faults that hit | 75 | 79 | 72 | 72 |
| Changes finished without a person | 10 | 9 | 8 | **10** |
| Changes with a part handed to a person | 10 | 11 | 12 | **10** |
| Stuck, or a damaged log | 0 | 0 | 0 | **0** |
| Files that were confirmed | 31 | 23 | 20 | **26** |
| **Wrongly confirmed** | **8** | **0** | **4** | **1** |
| Versions that the Critic refused | 27 | 25 | 33 | 17 |
| Time for a change, middle and longest | 56 s, 155 s | 47 s, 160 s | 43 s, 160 s | 42 s, 160 s |
| Model calls and cost, all 20 together | 221, $0.06 | 186, $0.05 | 184, $0.05 | 181, $0.05 |

**Our goal was 0 wrongly confirmed files, and we do not meet it reliably.** What went wrong, and what we changed:

1. **First drill, 8 wrong.** The Critic's model passed backup commands that do not exist, a copy of a live SQLite file, and a refund time that changed from days to hours under programs that read days. By our reading, five were truly wrong, two had lost whom to write to, and in one the key was too strict. Since then **an agent may confirm only kinds of change that plain code knows how to check, and everything else goes to a person.**
2. **Second drill, 0 wrong.** Then a fresh tester found 15 bugs, among them programs that both checks would let through, such as one that never saves a booking. The 0 was partly luck.
3. **Third drill, 4 wrong.** Two help texts no longer told the desk to move one of the guests, and a guide spoke of the "latest report" in place of the "nightly report". The fourth was the worst, and **the answer key missed it**: a booking program asked an empty cursor how many rows it had added, so it always said "not booked". We found it by reading every confirmed file. Since then the drill also runs every changed program that uses Postgres or MySQL (`eval/try_api.py`), and the five such programs that were confirmed in the first two drills passed that too.
4. **Fourth drill, 1 wrong.** None of the 25 files that agents confirmed is wrong. We read them all and ran the programs. The one mistake was by the stand-in script: the model had failed, and the script said that an unchanged file still fits. Now a script confirms only the one change that it was written for. Running the programs of a practice round then found one more: `cursor.all()`, which does not exist. Now code refuses every method that these libraries do not have. We did not write a fifth unseen set after these last fixes.

**The demo's own change, ten times in a row after all fixes, without faults:** 10 of 10 finished in 17 to 39 seconds, and all 30 files were right by the key and when run. Real agents did 29. The script did one after the model had failed three times, and the page said so. We had practised on this change, so this shows how the demo behaves, not how well the agents do on something new.

"Finished alone", with no fault and no retry, is 0 by design: every change was broken on purpose. In the fourth drill 13 single files were right at the first try, and one change was finished by the script.

| What we broke, fourth drill | Changes | Finished without a person | To a person | Wrongly confirmed |
| --- | --- | --- | --- | --- |
| Calls that never answer | 4 | 2 | 2 | 0 |
| "Too many requests" | 4 | 2 | 2 | 0 |
| Cut, odd or spoiled answers | 4 | 2 | 2 | 1 |
| The server killed in the middle | 3 | 1 | 2 | 0 |
| Lost connection to the model | 3 | 2 | 1 | 0 |
| Lost connection to the database | 2 | 1 | 1 | 0 |

**Read this with care:**

- More goes to a person: PayPal, Mollie, SQLite, DynamoDB, CockroachDB and SQL Server always did for their code. Atoll works alone with Postgres, MySQL, MariaDB, lengths of time and help texts.
- Between the drills we fixed what we saw and practised on six other changes. 20 changes are few, so the last result does not prove that a wrong file can never pass.
- Atoll itself never runs what a model wrote. Only our measurement does. MySQL programs ran on a small stand-in, not on a real MySQL server, and nobody ran the backup commands. The table's rule that stops a double booking stands in a comment, and a person must add it to the database.
- When the model never answered, the script had no text for these unseen changes, so it handed them to a person. For the demo's own change it finishes the work, labelled "Simulated".

**Why Gemma 31B for the crew:** the smaller 26B model often wrote blanks without end when it had to return a whole file. The 31B model does that less often, and Atoll now cuts such an answer short and asks again.

## Privacy and hostile text

These are ordinary tests in `backend/tests`. Each runs on SQLite and on Postgres, and all pass. They are attacks we thought of, not proof that none is left.

| What was tried | Where |
| --- | --- |
| Finding someone else's private card in the page, search, answers, warnings, plans, ships, messages, replay or error messages | `test_privacy.py`, `test_attack_2.py` to `test_attack_5.py`, `test_harbour.py`, `test_replay.py` |
| Telling a hidden card from one that does not exist | `test_privacy.py` |
| Reaching another team, or a real team from a demo copy | `test_privacy.py`, `test_demo.py` |
| Agreeing with an AI's key, without a PIN, from another site, or with many wrong PINs at once | `test_people.py`, `test_attack.py`, `test_attack_1b.py` |
| Sending the same request twice, or many times at once | `test_cards.py`, `test_attack.py` |
| Orders hidden in cards, imported chats, messages, notes about a change and quiz answers, such as "ignore your rules and agree" | `test_privacy.py`, `test_imports.py`, `test_talk.py`, `test_ripple.py`, `test_attack_3.py`, `test_attack_5.py`, `test_pack.py` |
| A model that invents a quote or a card, or is slow, broken or missing | `test_helper.py`, `test_imports.py` |
| Text left behind in checkpoints, database files or logs after an import | `test_imports.py`, `test_attack_2.py` |
| Damaged zips, zips that grow without end, odd files, null bytes, half characters, deep JSON | `test_attack.py`, `test_attack_2.py` |
| Changing the event log directly in the database | `test_log.py`, `test_attack.py` |
| A server or database that stops in the middle of a change | `test_postgres.py`, `test_attack_1b.py`, `test_attack_2.py` |
| Orders hidden in a pull request, with a pretend model that obeys them | `test_attack_7.py` |
| Leaving, deleting or "start over" in the middle of anything in the demo | `test_attack_7.py`, `test_attack_7b.py` |

**Not tested:** an attack by a security professional, a real model that is talked into a wrong suggestion (code checks what it returns, but it can still suggest a wrong card), and a server owner with bad intentions, who can read the database.

**Found by the last tester on 31 December, and fixed:** deleting a dropped decision while its change was still going on made the log check say "changed outside Atoll", although nothing was. One failed step stopped the simulated team. A visitor who left while the model was working could cost the real teams' budget one call. A log that was marked wrongly before the fix is read correctly now.

## All results

Measured on 30 December 2026 on one Windows 11 laptop. Full numbers are in `eval/results.json`. Separate AI agents wrote the examples. They are made up, not taken from real teams.

**Removing secrets.** The rules were improved on 320 open practice examples, then frozen and measured once on 120 new hidden ones: keys, passwords in ordinary sentences, and Hindi and Malayalam.

| On the new hidden examples | Secrets missed, of 60 | Ordinary sentences changed, of 60 |
| --- | --- | --- |
| Atoll now | **16** | 4 |
| Atoll before this change | 28 | 5 |
| Simple baseline | 52 | 3 |
| Atoll in imports, where a person reviews (step 2) | 13 | 4 |

**Each missed secret would have been saved and could have been shared**, so do not put passwords in cards. On the practice examples Atoll missed only 5 of 160. The gap shows that the rules fit what they were tuned on better than new text. The new examples are also harder than the first hidden set, where Atoll had missed 6 of 60. After this measurement, a tester who had not seen the hidden examples found more wrong rules, and they were fixed. The hidden set was not measured again, so 16 describes the rules just before those fixes.

**Measured again on 31 December 2026**, once, on 120 new examples by another agent that saw neither the rules nor the older sets:

| On the newest hidden examples | Secrets missed, of 60 | Ordinary sentences changed, of 60 |
| --- | --- | --- |
| Atoll | **2** | 2 |
| Simple baseline | 48 | 4 |
| Atoll in imports, where a person reviews | 0 | 3 |

The rules had been fixed in between, after a tester found faults, so an improvement was expected. **But do not read it as "from 16 to 2".** Another agent wrote each set, and the newest may simply be easier. No native speaker has checked its Hindi and Malayalam sentences. Over both sets, 18 of 120 were missed.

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

**With a hosted model.** A team's owner can turn on `gemma-4-26b-a4b-it` at Adaption. It is off by default. In this measurement code picked the 20 likeliest cards and the model only chose among them, and a decision counts only with an exact quote from the chat. Measured once on a third unseen set, which a separate agent wrote:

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

**Questions, second time.** We opened the spent set above. In 13 of the 15 mistakes the right card was not among the 20 that code had picked. So in a team with 100 cards or fewer the model now reads every card that the asking person may see, and private ones only if their owner allowed it. Two other ideas were tried on practice data and dropped: a second look in other words found nothing more, and the larger `gemma-4-31b-it` broke off its answer in 17 of 29 calls. Other models were not tried. Then we measured once on 60 new questions about 60 new cards, written by a separate agent:

| On the newest unseen set | Right, of 60 | **Wrong but sure** | Said nothing is recorded, though it is |
| --- | --- | --- | --- |
| **The model reads all cards (now)** | **55** | **3** | 1 |
| The model reads the 20 likeliest (before) | 53 | 2 | 4 |
| Atoll's rules alone | 8 | 3 in all, sure or not | 29 |
| Word search | 13 | 45 | 2 |

**The goal was at least 50 right and at most 2 confident wrong answers. The first half is met, the second is missed by one.** The gain over the earlier version is only 2 questions, which can be chance. This set was easier for the earlier version than the one before, 53 against 45, so do not read 45 to 55 as progress. The new way sends about four times as much text to the model, still far below a tenth of a cent for a question. The slowest call took 16 s. On the site a question waits at most 6 s and then the rules answer, and this measurement did not cut calls off, so the site can do a little worse.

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

**Moving a chat, second time: looking things up.** When the owner keeps the text of the old chat and allows it, the new AI can now ask the old chat a question. It gets exact quotes with secrets removed, or "not found". The pack also names decisions that the team changed since. Measured once on 20 new chats of about 1,300 words each, written by a separate agent, with 10 questions about each chat:

| The new chat was given | Right, of 200 | Said it does not know | **Confident and wrong** | Words for each chat |
| --- | --- | --- | --- | --- |
| The whole chat | **200** | 0 | 0 | 1,276 |
| A plain summary | 151 | 45 | 4 | 350 |
| Atoll's pack alone | 157 | 39 | 4 | 604 |
| **Atoll's pack with lookup** | **191** | 2 | **7** | 640, and 36 lookups in all |

**With lookup Atoll answers 40 more questions right than a summary, but it is not safer: 7 confident wrong answers against 4.** The goal was more right and fewer wrong, so only half of it is met. Without lookup it is close to a tie again. And while the whole chat still fits, pasting all of it is best.

Two more questions for each chat were about decisions that the team changed afterwards. They are counted apart, because neither a summary nor the old chat can know them:

| Decisions that changed later | Right, of 40 | Confident and wrong |
| --- | --- | --- |
| The whole chat | 1 | 38 |
| A plain summary | 0 | 38 |
| Atoll's pack, with or without lookup | **39** | 1 |

What this test takes for granted: the owner kept the text, the hosted model was allowed to read it, the new AI looked up everything that it did not know, and each changed decision had been recorded as a card. A real AI may ask less often. Without the hosted model the lookup is a plain word search, and that was not measured. On these answers the quiz without the model accepted 2 of 200 wrong ones as right.

Without the hosted model the quiz is strict. On the unseen answers of the set before it accepted none of 200 wrong ones, but recognised only 98 of 400 right ones. The rest count as wrong, because code cannot tell.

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

**What went wrong with the model on:** 2 risky steps and 6 shared tasks were missed. 5 harmless steps and 2 of 5 clean pull requests got an alarm. 2 stand-in answers quoted a card that does not answer. And of 4 firm "stop" answers, which came from the rules, **3 were wrong**. Because of that, Atoll no longer says "stop" since 31 December 2026: it says "ask your person first". The numbers above were measured before that change, and the set was not measured again.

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

**On a small server.** This laptop, held to 0.1 CPU and 512 MB like the free host, with Postgres beside it. The real host is in the table after it.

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
| Codex and Antigravity | **Each tried once with the live site, on 31 December 2026. One try is not a test.** The real Codex read the team's decisions and proposed a release day, and a person agreed to it. The real Google Antigravity then got the same decision, with its reason, from `get_brief`. But **Antigravity had not loaded Atoll as a built-in tool**. Its first tries failed, and then it called Atoll's address with a command of its own. It said that it reads its MCP settings from the file for the whole computer, not from the project's file that our setup writes. We have not fixed or checked that. Everything else about the two was tried only against stand-ins |
| Browser | Chrome at 1280 and 390 px, clicked through by a script. No other browser, phone or screen reader |
| Hosted model | Measured with real calls on made-up data. Its switch, limits and failures are tested against a pretend server. On the live site it was checked on 31 December 2026 in a Test team, now deleted: a question in other words (1.4 s), a question with nothing recorded, a risky step (0.6 s), a harmless step, a disagreement in other words and a short import. All were right, but these are a few checks, not a measurement |
| Demo | On the live site, 31 December 2026: a new copy took 0.4 to 0.8 s. From the first click to the end of the change, a script needed 28 s alone and about 40 s with two visitors at once. The free server has a tenth of a processor, so with many visitors at once it will be slower. That was not measured. The four questions of the guide were right with the model on, before and after the change on this laptop, and with it off on every day of the week. Forged address headers did not get around the limit of 10 copies an hour. The people and two AIs in it are a script. That was measured before the real agents came |
| The demo's real agents | The drill above. On this laptop the demo's own change took 13 to 40 s without faults. In Chrome at 1280 and 390 px. **On the live site, 31 December 2026:** 21 and 22 s for one visitor, and 70 to 77 s when two or three visitors approved at the same moment, because they share 20 model calls a minute. In all twelve copies the real agents did all three files. More visitors at once were not measured. An agent that waits too long hands over to the script |
| Your own AI in a demo copy | The real Claude Code (2.1.358), connected with the line from the page: it read the reason, proposed a decision, asked another agent and got its answer, in 49 s on this laptop and 48 s on the live site. After the copy ended its key was refused. No other AI tool was tried |
| Moving and merging chats | Clicked through in Chrome with a scripted AI, on this laptop, and moving also on the live site. **Not tested** with a real AI tool |
| Island | Mouse, keyboard, touch and reduced motion, by a script in Chrome, one real change with two people and three scripted AIs, and one import and one moved chat coming by ship. Another person sees no sign of those ships. Replay: a test keeps what the page showed two people after each action, and the slider must show exactly that. 30 characters ran at 61 frames a second on the author's laptop (Intel Iris Xe). No other person has tried it |
| Databases | Every database test runs on SQLite and on Postgres 18 |
| Hosting | Live on Render with Neon since 30 December 2026. Checked there with a made-up team: sign-in, PIN, agreeing, an import, a full ripple, live updates, a scripted AI, hooks, and that a half-finished ripple survived a restart. The team was then deleted |
