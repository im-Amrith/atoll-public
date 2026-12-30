# Step 4 plan: the island

> **Rewritten on 30 December 2026** after your new instructions. The first look (a small floating ring with hand-built creatures) is dropped. **Status:** building the first checkpoint: 6 characters, 3 places, hover, click and one ripple, with made-up data. Everything after that waits for your yes.

## What you will be able to do

- Open **Island** and explore a large island: hills, beaches, palm groves, paths and calm ocean, in daylight.
- See each AI as an animal and each teammate as a person, at the place that matches what they really do.
- Point at anyone to see who it is, what they do and since when. Click to follow them and read their day.
- Watch a changed decision travel along the paths to the AIs it affects, and see each one turn green only when it confirms.

## Places

| Place | Who is there, and which record puts them there |
| --- | --- |
| Plaza, with the decision signs | A person who just agreed, objected or settled. Signs: ✓ green agreed, ? yellow waiting, ! coral disputed |
| Library | An AI that just read decisions |
| Workshops, one for each owner | An AI with a task |
| Round table | Two AIs whose cards disagree, with both choices above it |
| Harbour | A boat, while a chat is being moved. Only its owner sees it |
| Beach huts and hammocks | An AI that is asleep or has ended |
| Paths and lookouts | An AI that is connected and has no task. It strolls, labelled **Free** |
| Post office | Nothing until step 6 exists |

## Honest movement

- One function without 3D, `story.ts`, turns the real state, events and time into "who, where, doing what, since when, and because of which event". The scene draws its answer and adds nothing.
- `Free` is the one movement without an event. It never uses the working, reading or waving animation.
- The animals have no "type" or "read" animation. At a desk they use the digging one, which moves the front paws over the keyboard. In the library they tilt their head over an open book. Both start only from a real status.
- The server keeps only a broad kind of activity, never prompts, file names or content. That is so already.
- Walking takes time, so a character can be on its way for some seconds. Its card says what is true now, and "on the way".
- Water and nothing else moves as scenery. It stops when the page is hidden or "reduce motion" is on. Then characters change place at once.

## Models

Kenney's Cube Pets, Mini Characters, Nature, Pirate, Survival and Furniture kits. Each one's own page and its licence file say CC0. `scripts/kits.py` copies only the models and animations we use into `frontend/public/world/`, next to the licence files. They load only when the island opens, and only for characters that are there. The ground, water, paths, awnings and light are our own code.

Inspiration, credited in the README: Agentshire, for the feel of a town that is lived in. No design or code is taken from it.

## Files

| File in `frontend/src/world/` | What it does |
| --- | --- |
| `story.ts` | State, events and time in. Places, poses and words out |
| `map.ts` | Height of the ground, paths, places, where one can stand, and the way between two places |
| `crowd.ts` | Walking along the paths, waiting for each other, never overlapping |
| `Ground.tsx`, `Water.tsx`, `Buildings.tsx`, `Plants.tsx` | The island |
| `Character.tsx` | One model and its animations |
| `Island.tsx` | Light, camera, the ripple and the buttons over the scene |
| `Panel.tsx` | The side panel, in ordinary web text |
| `frontend/preview/` | The checkpoint, with made-up data. It is not in the built site |

Upgrade number: the next free one, for the character that an owner chose. After your yes: the other places, replay with the slider, the real data and the choice of character.

## Keyboard, touch and small screens

Every character, stone and building is also a real button over the scene, so Tab, Enter and a finger reach all of it. Arrow keys turn, + and − zoom, Escape goes back. The list stays, and is the default on phones.

## Risks

| Risk | What I do |
| --- | --- |
| Too slow with 30 characters | Repeated plants are drawn in one call each. Measured on this laptop before the checkpoint, and again with all places |
| Characters stuck or walking through things | `crowd.ts` is tested without 3D: 30 walkers for ten minutes, never closer than their bodies, never inside furniture, always arriving |
| A picture shows more than the viewer may know | The island uses only the state that the server already limits to this viewer |
| Large download | A limit of 3 MB for a visitor who sees 10 different characters, checked by the script |
| Many events at once | Characters go straight to the latest truth. Nothing queues for longer than a few seconds |

## How I prove it

- Tests: every pose except `Free` names a real event or status. Green comes only from `confirmed`. No event, no change.
- Real Chrome at 1280 and 390 px, keyboard only, reduced motion, and the frame rate with 30 characters.
- After your yes: a fresh tester, then 3 to 5 people who say what they think is happening.

## The harbour

- `/api/harbour` gives a person only their own imports and moves. Everybody else gets the empty harbour. An AI cannot read it.
- `ships.ts` turns that into ships. A ship's place follows only from the time at which something began or ended, so a replay shows the same.
- A large ship is an import. One crate for each group on the review page. It leaves when the review is finished.
- A rowing boat is a chat being moved, and two side by side are a merge. The new AI stays on board until it passes the quiz.
- One ship and one boat are scenery and say "Empty". They rock with the water, and never sail.

## Table, huts, people and characters

- Two shared decisions that disagree: both choices stand at the round table, and the AIs that proposed them sit there until a person settles it. An AI that is asleep, blocked, reading or has a change to handle stays where it is. A private card never lies there.
- Sleeping AIs lie in beach huts and hammocks.
- A teammate walks in after they agreed, objected or settled, stays 45 seconds, and walks back.
- Upgrade 8: `look` for an AI and a person. Only the owner chooses. The log keeps each choice, so a replay can show it.

## Replay

- `GET /api/replay?hours=24|168` (`replay.py`) sends steps, `[time, what changed]`, for cards, AIs, people, links, clashes, changes, parts, imports and moves. They come only from events this viewer may read, and start when this viewer joined.
- The page (`replay.ts`) takes the last step of each thing at the slider's time and gives it to the same `story()` as the live island. Playing skips quiet stretches, never an event.
- Events added for it, seen only by the owner: `import_read` (three numbers: likely, open, maybe), `import_failed`, `handoff_started`. A confirmed change now also writes `link_added` for its new link.
- Proof: `test_replay.py` keeps what both people's pages showed after each action, and the replay must show the same at that time. Further tests: no sign of a card before it was shared, ships only for their owner, nothing before one joined.
