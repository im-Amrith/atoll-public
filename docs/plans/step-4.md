# Step 4 plan: the island

> **Decided on 30 December 2026.** Look A, calm daytime, in an open ocean that reaches the horizon, with the turquoise lagoon inside the ring. The other suggestions below are accepted. One exception to "nothing moves without an event": the water may move slowly, as scenery only. It stops when the page is hidden or "reduce motion" is on. Nothing that looks like an AI, a decision or activity may move without a real event. The still scene waits for a yes on the look: `frontend/preview/`.

Status: **waiting for a yes**, above all on the look. Nothing here is built. Written on 30 December 2026.

## What you will be able to do

- Open **Island** and see your team as one floating island. Each AI is a small creature at its own desk, with its task on a sign.
- See real events happen: a creature walks to the library when its AI reads decisions, or places a glowing block when it shares one. Click anything to see the event behind it.
- Watch a changed decision spread as a wave. Creatures it reaches turn amber, and each turns green only when its AI confirms.
- Drag a slider back to replay the day, as you were allowed to see it at each moment.
- Use the list instead at any time. On phones it is the default.

## The look I suggest

| Part | Suggestion |
| --- | --- |
| Island | A ring of sand and grass around a turquoise lagoon, seen from above at an angle. Simple flat-shaded shapes, soft shadows, a pale sky. Calm, not a game |
| Centre | Decisions are stone blocks standing in the lagoon. Agreed: a palm green edge. Waiting: sun yellow. Disputed: coral with a crack |
| Places | Desks along the ring, grouped by person. A small open library, a round table for disagreements. An empty gate, for step 5 |
| Creatures | Original and rounded, about the shape of a pebble with feet. Six bodies (crab, otter, puffin, gecko, turtle and octopus shapes), eight colours, one small tool. Never a company's mascot or logo |
| States | An icon and a word float above each creature as well as the colour: working, asleep, needs a person, told, seen, confirmed |
| Text | Ordinary web text placed over the scene, so that it stays sharp and screen readers can read it |

**Please choose:** A, this one. B, the same at dusk, with lanterns that light up for active AIs. C, plain paper shapes with outlines, the quickest to draw. I suggest **A**.

## What moves, and which event moves it

| Movement | Event |
| --- | --- |
| Sits and works, with a pulse for each new event | `activity`, `task_changed` |
| Walks to the library and back | `activity` "reading" |
| Carries a block to the lagoon | `card_shared` by an AI |
| Two creatures walk to the table, with both choices above it | `clash`, `clash_confirmed`. They leave when it is settled |
| The wave, from the old block to each affected creature | `ripple_told`, `change_told` |
| Amber, an open eye, green | `change_told`, `change_seen`, `change_confirmed` |
| Raises a hand | `task_changed` "blocked" |
| Sleeps | No event for 15 minutes, by the clock |

The scene has no other movement, apart from the camera when you move it. Water and trees stand still. A function without 3D turns events and a time into "who is where, in which state". The scene only draws its answer, so tests can check it exactly.

## The slider

- The server gets one new route: the events and cards of one day, for this viewer. A card appears at the time it was shared. For others there is no sign of anything earlier.
- Replay uses the same function as the live view, with the slider as the clock.
- 24 hours play in about 20 seconds. Stop, step to the next event, or drag. All of it works with the keyboard.

## Files

| New | What it does |
| --- | --- |
| `frontend/src/world/story.ts` | Events and time in, places and states out. No 3D |
| `frontend/src/world/Island.tsx`, `Creature.tsx`, `Places.tsx` | Drawing only |
| `frontend/src/world/Slider.tsx` | Replay |
| `backend/atoll/replay.py`, one route | What this viewer could see on that day |
| Upgrade 5 | The body, colour and tool that an owner chose for their AI |

New packages: `three` and `@react-three/fiber`, pinned, loaded only when someone opens the island. `drei` only if it saves real work.

## Risks

| Risk | What I do |
| --- | --- |
| Replay shows that a private card existed | A test compares another person's replay with and without the private card. They must be the same |
| Slow on ordinary laptops | One drawing call for each kind of shape. The scene draws only when something moves. Measured with 30 creatures |
| No 3D in the browser | It opens the list and says why |
| Movement makes someone ill | With "reduce motion" on, creatures change place at once and the wave is a still ring |
| Many events at once | At most a few seconds behind. After that, creatures go straight to where they belong |
| Drawing takes too long | The function and the list come first, so each evening ends with something that works |

## How I prove it

- Tests: each movement has an event ID behind it, and with no events nothing moves. Green comes only from `change_confirmed`. Replay never shows more than the viewer could see then.
- Real Chrome at 1280 and 390 px, the keyboard only, reduced motion, and 30 creatures with the frame rate measured on this laptop.
- A fresh tester. Then you show it to 3 to 5 people and ask what they think is happening. Their answers go into the results.

## My suggested answers

1. **Look A.**
2. **The island is a page beside the lists**, not the first page. It becomes the first page on wide screens if you like it.
3. **Creatures are chosen for you**, and their owner can restyle them.
4. **No sound.**
