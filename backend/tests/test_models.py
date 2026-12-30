"""Models are optional helpers. Missing, slow, broken or lying ones change nothing in the record."""

import sys
import time

import pytest

from atoll import imports, models
from atoll.models import Models

DOUBT = """[2026-12-01 10:00] Asha: Hello all
[2026-12-01 10:01] Ravi: Reports go out every Friday
[2026-12-01 10:02] Meera: I like cats
"""


class Fake:
    name = "Stand-in"

    def __init__(self, choice="decides", confidence=0.9, wait=0.0, fail=False):
        self.choice, self.confidence, self.wait, self.fail, self.asked = choice, confidence, wait, fail, []

    def ask(self, state, questions):
        self.asked.append(state)
        time.sleep(self.wait)
        if self.fail:
            raise RuntimeError("broken")
        return {k: {"choice": self.choice, "confidence": self.confidence} for k in questions}

    def close(self):
        pass


def use(world, *fakes, patience=0.3):
    world.store.models = Models([lambda f=f: f for f in fakes], patience)


def proposals(person, words=DOUBT):
    job = person.ok("/api/imports/text", {"text": words, "again": True})["id"]
    assert imports._reader(person.world.store).idle.wait(60)
    seen = person.get(f"/api/imports/{job}").json()
    person.ok(f"/api/imports/{job}/finish")
    return seen


def test_nothing_is_on_by_itself_even_with_keys(monkeypatch):
    for name in ("ATOLL_LAYA_PYTHON", "ATOLL_HOSTED_MODELS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TYPESAFE_API_KEY", "made-up")
    monkeypatch.setenv("ADAPTION_API_KEY", "made-up")
    assert not Models() and Models().ask({"a": "b"}, {}) is None


def test_a_model_can_add_a_proposal_but_the_quote_stays_exact(team):
    assert proposals(team.asha)["finds"] == []
    fake = Fake()
    use(team, fake)
    seen = proposals(team.asha)
    assert [f["proof"] for f in seen["finds"]] == ["Reports go out every Friday"] and seen["import"]["used_model"] == "Stand-in"
    assert team.asha.state()["cards_total"] == 0


@pytest.mark.parametrize("fake", [Fake(choice="share everything"), Fake(confidence=7), Fake(confidence="x"), Fake(fail=True), Fake(choice="open"),
                                  Fake(confidence=0.5)])
def test_a_wrong_model_adds_nothing(team, fake):
    use(team, fake)
    assert proposals(team.asha)["finds"] == []


def test_a_broken_model_is_skipped_and_the_next_one_helps(team):
    bad, good = Fake(fail=True), Fake()
    use(team, bad, good)
    assert len(proposals(team.asha)["finds"]) == 1
    proposals(team.asha)
    assert len(bad.asked) == 1  # it rests, instead of failing again and again


@pytest.mark.alone
def test_a_slow_model_never_holds_up_a_question(team):
    team.asha.card("Lunch", "Rice")
    use(team, Fake(choice="answers", wait=3))
    start = time.perf_counter()
    team.store.models.patience = 0.2
    assert models.answers(team.store.models, "q", "card") is None
    assert models.answers(team.store.models, "q", "card") is None  # still busy with the first, so it is not asked again
    assert time.perf_counter() - start < 1


def test_no_secret_reaches_a_model():
    fake = Fake()
    models.settles(Models([lambda: fake]), "the key is ghp_" + "aB3dE6gH9k" * 4, "ok", "")
    assert "aB3dE6gH9k" not in str(fake.asked) and fake.asked


def test_laya_runs_in_its_own_program_and_can_die(tmp_path):
    """With a stand-in package named laya. The real one is measured by eval/remember.py."""
    (tmp_path / "laya.py").write_text("import os\nprint('noise')\nclass M:\n def system_one(self, state, questions):\n"
                                      "  if 'die' in str(state): os._exit(1)\n  return {'model': 'x', 'answers': {k: {'choice': 'decides', 'confidence': .6, 'answer_confidence': .9} for k in questions}}\n"
                                      "def load(name): return M()\n", encoding="utf-8")
    runner = tmp_path / "run.py"
    laya = models.Laya(sys.executable)
    real, models.subprocess.Popen = models.subprocess.Popen, None
    try:
        models.subprocess.Popen = lambda a, **k: real(a, env={**models.os.environ, "PYTHONPATH": str(tmp_path)}, **k)
        all_ = Models([lambda: laya], 20)
        assert models.settles(all_, "", "Let us use tea", "") == ("Laya", True, 0.9)
        assert models.settles(all_, "", "die", "") is None
        assert models.settles(all_, "", "fine", "") is None  # it rests now
        all_.close()
        assert laya.process is None
    finally:
        models.subprocess.Popen = real
    assert not runner.exists()
