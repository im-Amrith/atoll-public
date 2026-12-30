# Step 7 plan: prove

Status: **approved by the user on 31 December 2026, with changes.** 7a is built. The changes, which win over the text below:

- The hosted model is **on** in the demo, with its own limits: 20 calls for each copy, 1 dollar a day for all copies.
- 10 new copies an hour for each address, not 5.
- The first page shows one sentence, a picture and a large "Try the demo" button. The guide leads to the ripple within a minute.
- When a copy ends, the page offers a new one and never shows an error. The demo must work until at least 9 January.
- A firm "stop" becomes "ask your person first".

## What a judge will be able to do

Open the site, press **Try the demo**, and be inside a made-up team in a few seconds. No sign-up, no PIN, no setup code. A line at the top always says: "Simulated team. Nobody here is real. This copy is only yours and is deleted after 2 hours."

## The parts, in building order. Each is pushed when its tests pass

### 7a. The demo team

- `POST /api/demo` makes a new team for this visitor: three people in three time zones, five AIs, about 25 cards, a disagreement about the database, work that relies on it, one person who left, and a night of history for the slider.
- The visitor is Asha, the team owner. Agreeing works **without a PIN, only inside this copy**. This is the one exception that CLAUDE.md names.
- **The five AIs are simulated by a small script on the server.** When the visitor tells them about a change, they see it, work, and confirm one after the other, in the planned order. They use the same functions as real AIs, so each step is a real event in that copy, and the island shows only events. Each one is labelled "Simulated".
- A short guide in the corner offers the six moments of the demo: ask a question, look at the island, settle the disagreement, watch the change spread, move a chat, replay the night. It can be closed.
- Shut in a demo copy: invites, keys for real AIs, imports from GitHub, checking pull requests, and the hosted model. So a visitor cannot spend credits or reach anybody.

### 7b. The whole evaluation again

- A new unseen set for removing secrets, written by a separate subagent, as you asked for in step 2.
- One table in the README with every target of the plan, the result, and "met" or "not met". Several are not met, and it will say so.
- The privacy and hostile text tests in one list, with what was not tested.

### 7c. A last tester, and the last fixes

- One fresh tester who did not write the code, for steps 5 and 6 and the demo, on SQLite, Postgres and the live site.

### 7d. Video, write-up, submission

- I write the script of the three minutes and the text for the submission page, and prepare the demo team.
- **You** record the video, because it shows your real AIs, make the repository public, and submit.

## Risks

| Risk | What I do |
| --- | --- |
| Someone opens hundreds of demo copies | 5 an hour for each address, 30 copies at once, then "The demo is full, try again in a few minutes". A test for each limit |
| Missing PINs reach a real team | The exception hangs on a mark on the team that only `/api/demo` can set. Tests: a real team can never get it, and a demo session sees no other team |
| The free server is slow or asleep | The page says so, as today. The demo data is written in one go, and I measure it at 0.1 CPU |
| Simulated activity looks real | The word "Simulated" in the page, on every AI and in the README |
| Time | 7a first, on the morning of the 31st. New features stop at 2 pm |

## How I will prove it

1. Failing tests first for: no PIN only in a demo copy, no way out of it, limits, deletion after 2 hours, no model calls.
2. The six moments by a script in a browser, at 1280 and 390 pixels, on this laptop and then on the live site.
3. A cold start on the live site, measured.

Done when: a judge can try it with no sign-up.

## What I need from you

1. A yes to this plan, with these answers unless you say otherwise: the visitor is the team owner, a copy lives 2 hours, 30 copies at most.
2. In Render: `ADAPTION_API_KEY` and `ATOLL_HOSTED_MODELS=adaption`, if the live site should use the hosted model for your own team.
3. One move of a chat with your real Claude Code, if you want it in the video.
