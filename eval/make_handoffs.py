"""Writes more PRACTICE chats for eval/moves.py with a hosted model. Never for unseen data: this file was written by someone who knows the code.

    python eval/make_handoffs.py        adds what is missing to eval/data/dev/handoffs_2.jsonl. Costs a few cents of credits

A question stays only if a new chat that sees the whole chat answers it right, so a slip of the writer does not count against a method.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval")]

from atoll import hosted  # noqa: E402

FILE = ROOT / "eval" / "data" / "dev" / "handoffs_2.jsonl"
WRITER = "gemma-4-31b-it"
TOPICS = """a school science fair in Pune | a WhatsApp ordering bot for a tiffin service | repainting and renting out a flat in Kochi | a podcast about old Hindi films
a small library app for a village school | a monsoon trek for an office team | moving a photo studio's files to the cloud | a stall at a Christmas market
a mobile app for bus timings in Coimbatore | a street dog feeding and vaccination drive | a data pipeline for sensor readings in a cold store | a cousin's engagement lunch at home
a cricket coaching camp in the summer holidays | rewriting the help pages of a billing product | a terrace solar panel project | a community theatre play in Malayalam
a second-hand bookshop's online catalogue | a hiring test for junior developers | a kitchen renovation | an alumni reunion after twenty years""".replace("\n", " | ").split(" | ")
T, L = hosted.TEXT, lambda x: {"type": "array", "items": x}
PLAN = hosted._object(person=T, goal=T, next_step=T, decisions=L(hosted._object(subject=T, value=T, reason=T)), changed=L(hosted._object(subject=T, first=T, then=T, why=T)),
                      rejected=L(hosted._object(idea=T, why=T)), open=L(T), nearby=L(T))
PLAN_RULES = ("Invent the facts behind a long, natural chat between one person and an AI assistant. Concrete names, amounts and dates. person: a first name. goal and next_step: "
              "one sentence each. decisions: 6, each with its own reason. changed: 2 matters where a first choice was given up for another, with what went wrong. rejected: 3 ideas "
              "turned down, with why. open: 2 matters left undecided. nearby: 6 true details that sound close to a decision but are something else, such as another amount, "
              "another date or another person. Do not repeat a fact in two lists.")
PART = hosted._object(lines=L(hosted._object(who={"type": "string", "enum": ["person", "assistant"]}, text=T)))
PART_RULES = ("Write one part of a long chat between a person and an AI assistant, from the facts. Casual and natural: small talk, half sentences, some Hinglish or typing mistakes, "
              "short turns. People settle things without saying 'decided'. Work in only the facts listed under this_part, each said clearly once, with its reason in another "
              "message than the choice. Never contradict the facts. 14 to 18 messages, about 380 words. Go on from the end of before.")
ASK = hosted._object(questions=L(hosted._object(q=T, a=T, accept=L(T), wrong=T, about={"type": "string", "enum": ["decision", "reason", "changed", "rejected", "open", "next", "goal", "nearby"]})))
ASK_RULES = ("Write 14 questions that check whether someone who takes over this work knows it. Each has one short answer from the chat, at most 8 words. Do not use the chat's own words in the "
             "question. 3 about decisions, 3 about reasons, 2 about what holds now after a change, 2 about rejected ideas, 2 about open matters, 1 about the next step, 1 about a nearby "
             "detail. accept: 2 other ways to say the answer. wrong: a believable wrong answer.")


def make(ask, n: int) -> dict | None:
    from moves import answered
    try:
        plan = ask(PLAN_RULES, f"<topic>{TOPICS[n]}</topic>", PLAN, 2500)
        d, c, r, o, near = (plan[k] for k in ("decisions", "changed", "rejected", "open", "nearby"))
        parts = [{"goal": plan["goal"], "decisions": d[:2], "first_choices": [{x["subject"]: x["first"]} for x in c], "nearby": near[:2]},
                 {"decisions": d[2:4], "rejected": r[:2], "given_up_now": c[:1], "nearby": near[2:4]},
                 {"decisions": d[4:], "rejected": r[2:], "given_up_now": c[1:], "nearby": near[4:], "left_open": o, "next_step_at_the_very_end": plan["next_step"]}]
        lines = []
        for part in parts:
            before = "\n".join(f"{x['who']}: {x['text']}" for x in lines[-6:])
            lines += ask(PART_RULES, f"<facts>{hosted._inside(plan)}</facts>\n<this_part>{hosted._inside(part)}</this_part>\n<before>{before}</before>", PART, 1800)["lines"]
        text = "\n".join(f"[2026-10-{3 + i // 20:02} {9 + i % 20 // 3}:{i * 7 % 60:02}] {plan['person'] if x['who'] == 'person' else 'Assistant'}: {' '.join(x['text'].split())}"
                         for i, x in enumerate(lines))
        qs = ask(ASK_RULES, f"<chat>\n{text}\n</chat>\n<facts>{hosted._inside(plan)}</facts>", ASK, 2200)["questions"]
        _, right, _ = answered(ask.reader, text, qs)
        return {"id": f"dev-more-{n + 1:02}", "text": text, "goal": plan["goal"], "next_step": plan["next_step"], "open": o,
                "decisions": [], "questions": [q for q, ok in zip(qs, right) if ok]}
    except (hosted.Failed, KeyError, TypeError) as error:
        print("not written:", TOPICS[n], type(error).__name__, error)
        return None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("paid", ROOT / "eval" / "hosted.py")
    paid = module_from_spec(spec)
    spec.loader.exec_module(paid)
    writer = paid.Asker(WRITER, "practice chats")
    writer.reader = paid.Asker("gemma-4-26b-a4b-it", "practice chats")
    have = {json.loads(x)["id"] for x in FILE.read_text(encoding="utf-8").splitlines()} if FILE.exists() else set()
    with ThreadPoolExecutor(6) as pool, FILE.open("a", encoding="utf-8", newline="\n") as f:
        for row in pool.map(lambda n: make(writer, n), [n for n in range(len(TOPICS)) if f"dev-more-{n + 1:02}" not in have]):
            if row:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                print(row["id"], len(row["text"].split()), "words", len(row["questions"]), "questions")
    print(writer.about(), writer.reader.about(), "spent in all:", round(paid.spent(), 4))
