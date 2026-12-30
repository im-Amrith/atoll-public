# Architecture

![How Atoll works](architecture.svg)

This page describes what the code does today. Where the plan promised something else, it says so.

**The one rule behind it:** a model may read and suggest. Code decides what a change affects and in what order. Only a person can agree, replace or drop a decision.

## What a request goes through

1. **An AI** calls one of ten MCP tools with its own key, or its hooks report "used a tool". **A person** uses the web page with a personal key, and a PIN for decisions.
2. **The gate** (`access.py`, `keys.py`, `redact.py`) checks who it is, what they may see, and their limits. It removes the secrets it recognises before anything is saved.
3. **The record** (`record.py`) is the only file that writes cards, links and events. One change writes one event, and each event holds the hash of the one before it.
4. **Open pages** hear only "something changed" (`live.py`), then ask again with their own rights.

## The agents

The plan names six. "Agent" here means one job with one owner in the code. Most of them are plain code, on purpose.

| Agent | What it does | LangGraph | Hosted model, if the team allows it | Decides |
| --- | --- | --- | --- | --- |
| **Clerk** (`imports.py`, `clerk.py`) | Reads an old chat part by part and proposes cards, each with an exact quote | **Yes.** It reads, then waits for the person's review, for days if needed | Finds decisions the rules miss. Code throws away every proposal whose quote is not in the chat | The person who imported it |
| **Matcher** (`clash.py`, `matcher.py`, `guard.py`) | Finds cards that disagree, the same subject in other words, and two AIs on the same task | No | Answers "do these two disagree?" for unclear pairs, and "is this the same task?" | A person |
| **Ripple planner** (`planner.py`, `ripple.py`) | Finds what a changed decision reaches, and the order with the least repeated work. Tells each AI when it is its turn | **Yes.** It waits for a person's yes, then for each AI to confirm | **Never** | Code plans, a person approves |
| **Teacher** (`handoff.py`, `pack.py`) | Makes a starter pack for a new chat, asks a quiz about it, and sends what is missing | No. A saved state in the database is enough | Writes a short summary while an import is read, and compares quiz answers that code finds unclear | Code marks the quiz |
| **Critic** (`critic.py`, `guard.py`) | Compares a pull request, or a risky step, with the decisions. It never posts anything | No | Names the lines that go against a card. Without the model, only the closest cards are shown | The person or AI that asked |
| **Stand-in** (`talk.py`) | Answers for an AI that is not awake, with a card that this AI shared | No | Chooses which card answers the question. The words are always the card's own | Code |

Two smaller jobs: **Ask** (`ask.py`) answers "what did we decide?". Code writes the answer from the card, and the model may only choose the card. **Go or no-go** (`guard.py`) pauses an AI at a limit that its owner set. It is plain code.

## Where LangGraph is used

In two places, because only these must wait for a person and survive a restart.

- **An import** (`imports.py`): `read` repeats for each part, then `ask` stops and waits for the review.
- **A ripple** (`ripple.py`): `approve` waits for a person, `tell_next` tells whoever's turn it is, `confirmations` waits, and then `tell_next` runs again until nobody is left.

Its checkpoints are in the same database. They hold an ID, a state and part numbers, never text, and are deleted at the end. A test checks this. If the ripple's flow itself fails, the step is taken directly in code, so the record never waits for it.

## Where a model is used

One hosted model: `gemma-4-26b-a4b-it` at Adaption (`hosted.py`, `helper.py`).

- It is off until the server has a key **and** the team's owner turns it on. Private cards need their owner's own yes.
- Secrets are removed again before sending. Card and chat text is marked as information, never as an instruction.
- Every answer is checked: a card must be one of those offered, and a quote must be in the source.
- There are limits for each person, each day and in all. Above a limit, or when it is slow or missing, the rules answer.
- **Laya** can run on your own computer instead. It did not help enough in our tests, so it is optional. **Jev** is in the plan but is not called. **Training was skipped.**

## What is plain code on purpose

| Job | Why no model |
| --- | --- |
| What a change affects, and the order | It must give the same answer every time. A separate solver agreed on 1,500 random teams |
| Who may see what | One rule in one function, tested from both sides |
| The words of every answer | They are copied from the card, so nothing can be invented |
| The event log | A hash chain either adds up or it does not |
| Removing secrets | It has to happen before any text leaves the server |

## The island

`frontend/src/world/` draws the same state as the list, with three.js. Beings move only because of an event, and an AI turns green only after it confirms. In the replay, the slider is the clock. The water is scenery and stops with "reduce motion".

## The demo

`demo.py` gives each visitor a copy of a made-up team for 2 hours. **The AIs in it are a script, not models.** They call the same functions as real AIs, in the planned order, so each step on the island is a real event of that copy. The visitor needs no PIN there, which is the only exception to that rule. Invites, AI keys, GitHub imports and pull request checks are shut.

## Files

One Docker container serves everything: FastAPI, the MCP tools, the hooks and the built page. SQLite on your computer, Postgres when hosted, with the same tests on both. There is no queue and no Redis.
