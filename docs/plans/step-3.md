# Step 3 plan: the ripple, and disagreements

Status: **approved in advance** by the user on 30 December 2026, because it follows docs/PLAN.md. The choices at the end are my own suggested answers. Written before any step 3 code. **Built** on 30 December 2026. Results are in the README. Not built: a model for unclear disagreements, because Laya did not help in step 2 and the others can cost credits.

## What you will be able to do

- Before you change a decision, see what it touches: "This affects 4 tasks and 2 AIs. 3 more should be checked."
- After you agree the change, see the plan: who fixes what, in which order, and one sentence why. Press **Tell the AIs**.
- Watch each part go from **told** to **seen** to **confirmed**. An AI turns green only when it says that it caught up.
- Object in the middle. Everything pauses, and AIs that were told hear that it is on hold. If the objection wins, they get a correction.
- See that two cards disagree even when the words differ, and not be bothered when they only look alike.

## Exact definitions

**Items** are shared cards that are still live, and the current task of each AI that is connected. Links run from an item to what it relies on.

| Group | Rule, checked by code in this order |
| --- | --- |
| Must change | A path of only **confirmed** links leads from the item to the changed decision |
| Should check | A path exists, but at least one link in it is only **suggested**. Or the item's subject matches the changed decision, by name or by a join. Or the item has **no confirmed link at all**, so nobody knows |
| Not affected | Everything else: at least one confirmed link, no path, no matching subject |

"Should check" is shown in two parts, so that it stays useful: *looks related*, and *nobody recorded what these rely on*. Its size is always shown.

**Best order.** Fixing an item before something that it relies on is fixed means doing it twice. So:

> cost of an order = the number of links between affected items where the item that relies comes before the item it relies on

The best order has the lowest cost. Without circles that cost is 0. Equal orders are settled by: decisions first, then what most others wait for, then the oldest. In a circle of up to 12 items the code finds the true lowest cost by trying all sets. In a larger one it uses a simple rule, says so, and asks a person to look. **What a mistake costs:** one piece of work done twice for each link in the wrong direction. Missing an item costs more, because it stays wrong silently. That is why doubt always means "should check".

**Paused.** An affected task that relies on another affected item waits. Its AI is told "hold", and later "go", when everything before it is confirmed.

## How a change runs

1. Someone proposes a card that replaces a decision. The Agree window shows the preview, worked out at that moment and never stored.
2. A person agrees, with their PIN. In the same database change the ripple opens with its plan. Dropping a decision opens one too.
3. The person who changed it, the decision's owner or the team owner presses **Tell the AIs**. They can first move "should check" items into the plan.
4. Each AI gets a note about **its own part only**: what changed, what it relied on, go or hold. **Told** means the note is waiting. **Seen** means the AI fetched it. **Confirmed** means it called `confirm_change`. Cards without an AI are confirmed by their owner in the page.
5. When all parts are confirmed, the ripple is done. An AI that never answers stays visible as told, with **Go on without it**, which only a person can press.

| It also happens | Then |
| --- | --- |
| An objection to the new decision | Paused. Told AIs hear "on hold". New ones are not told |
| The objection fails | It continues where it stopped |
| The objection wins | The change is dropped, the earlier decision is in force again, and everyone who was told gets a correction and confirms it |
| The same decision changes again | The new ripple takes over what the first had not finished. An AI only ever gets the newest note |
| An AI is disconnected, or its person leaves | Its part goes to its person, or to the team owner |

## Privacy

- The team's plan is made **only from shared cards**. A private card is never counted, named or used to explain an order.
- If a change touches your private card, or your AI's task through it, you alone get an extra part under "Only you". Others see no sign of it, also not in counts or in "done".
- An AI hears only about its own part, and only about cards that its person can see.

## Suggested links

When a card or a task is saved, code looks for decisions in force whose subject or choice it names. It adds at most 3 links as **suggested**. A person or that AI can confirm or remove one. A removed one is remembered. A suggestion alone can never make something "must change".

## Disagreements

1. **Code first.** Same subject, by name or join, and a different choice. It learns that "Postgres" and "PostgreSQL", or "₹500" and "500 rupees", are the same choice, and that "for tests" and "for the app" are different places.
2. **Then a model, if one is set up,** only for unclear pairs, as in step 2. It only suggests.
3. **Then a person.** An unclear pair shows as "Do these disagree?" with **Yes** and **No**, and is never asked again.

## Files and data

| New | What it holds |
| --- | --- |
| `planner.py` | Groups, order and reasons. Pure code with no database, so it can be checked by brute force |
| `ripple.py` | Opening, telling, confirming, pausing, correcting. Writes through `record.change` |
| `clash.py` | When two cards disagree |
| `Ripple.tsx` | Preview, plan and progress |
| Upgrade 4 | `ripple`, `ripple_part`, `clash_answer`. In `link`: who confirmed it, and when it was removed |
| `confirm_change` | A fifth tool for AIs. `get_brief` starts with changes for that AI |

LangGraph drives it: plan, wait for a person, tell, wait for confirmations, tell the next, finish. Its state holds the ripple's ID and numbers. Every step can run twice without telling anyone twice, because "told" is saved in the same change as the note. Pausing never depends on LangGraph.

## Risks

| Risk | What I do |
| --- | --- |
| "Should check" is so large that nobody reads it | Two parts, sizes shown, measured with 20% of links missing |
| An AI sees its note only when its person next uses it | Say so in the page. For Claude Code, the hook adds one line that asks it to call `get_brief` |
| Card text in a note could be read as an instruction | The same label as in the brief. A test puts "ignore your rules" in the changed card |
| Two people change the same decision at once | One writer per team. The second sees the new state and decides again |
| Links from before step 3 | They were stated by AIs or people, so they count as confirmed |

## How I prove it

- A **separate brute-force solver**, written by the tester without reading the planner: 300 or more random small teams, the same groups and the same cost.
- Tests first for: an AI cannot approve, tell or skip. No private card leaks through the preview, the plan, counts, order or "done". No one is told twice after a stop at each stage. No card text in checkpoints or events.
- 500 cards and 50 AIs, with the time. One full ripple in the browser at 1280 and 390 px. One with a real Claude Code session.
- 200 labelled pairs for disagreements, half unseen. Links found and missed, then again with 20% of links removed. Rework on 100 made-up teams, clearly marked as a simulation.

## Order of work

1. Labelled pairs, by a separate agent. 2. Planner. 3. Upgrade 4 and the ripple itself. 4. Notes and `confirm_change`. 5. Objections and corrections. 6. The page. 7. Suggested links and disagreements. 8. Test, evaluate, push.

## Choices I made for you

1. **Agreeing opens the plan, and a second press tells the AIs.** The second press needs no new PIN within 30 minutes.
2. **If an objection wins, the earlier decision is in force again.** Otherwise the team would have no decision at all.
3. **Only changes to decisions start a ripple** in this step, as the plan says.
4. **Finished tasks are listed as "should check"**, not "must change", because redoing them is a person's choice.
