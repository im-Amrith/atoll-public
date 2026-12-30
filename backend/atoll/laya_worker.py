"""Runs Laya in a program of its own, because it needs 2.5 GB and packages that Atoll does not have.

models.py starts it with the Python from ATOLL_LAYA_PYTHON. One JSON line in, one JSON line out.
"""

import json
import sys


def plain(answer: dict) -> dict:
    # Its "confidence" is a margin near 0 for most answers. "answer_confidence" is the probability of its choice.
    return {"choice": answer["choice"], "confidence": answer["answer_confidence"]}


def main() -> None:
    out, sys.stdout = sys.stdout, sys.stderr  # whatever the packages print must not mix with the answers
    import laya
    model = laya.load("convaiinnovations/laya")
    print(json.dumps({"ready": True}), file=out, flush=True)
    for line in sys.stdin:
        asked = json.loads(line)
        try:
            answers = model.system_one(asked["state"], asked["questions"])["answers"]
            print(json.dumps({"answers": {k: plain(answers[k]) for k in asked["questions"]}}, default=str), file=out, flush=True)
        except Exception as error:
            print(json.dumps({"error": type(error).__name__}), file=out, flush=True)


if __name__ == "__main__":
    main()
