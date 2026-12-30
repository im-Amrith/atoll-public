"""The critic reads a pull request, names lines, keeps no code, and can never write to GitHub."""

import json
from pathlib import Path

import httpx
import pytest
from test_helper import KEY, Pretend

from atoll import critic, helper

PATCH = "@@ -1,3 +1,4 @@\n services:\n-  db: postgres:16\n+  db: mysql:9\n+  cache: none\n web: 1\n@@ -20,0 +22,2 @@\n+zanzibar_line: 1\n+last: 2\n\\ No newline at end of file"
ADDRESS = "https://github.com/a/b/pull/7"


@pytest.fixture
def github(team, monkeypatch):
    team.asked, team.pull = [], {"title": "Another database", "body": "Faster.", "base": {"repo": {"private": False}}}
    team.files = [{"filename": "compose.yaml", "status": "modified", "patch": PATCH}, {"filename": "logo.png", "status": "added"}]
    team.status = 200

    def answer(request):
        team.asked.append(request)
        return httpx.Response(team.status, json=team.files if request.url.path.endswith("/files") else team.pull)
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **k: real(**({"transport": httpx.MockTransport(answer)} | k)))
    monkeypatch.setenv("ATOLL_HOSTED_MODELS", "adaption")
    monkeypatch.setenv("ADAPTION_API_KEY", KEY)

    def use(say):
        team.store.helper = helper.Helper(team.store, httpx.Client(transport=httpx.MockTransport(Pretend(say))))
        team.asha.ok("/api/helper", {"allowed": True})
    team.use = use
    return team


def decided(person, subject="Database", value="Postgres", **more):
    card = person.card(subject, value, **more)
    person.agree(card)
    return card


def check(person, address=ADDRESS):
    return person.ok("/api/reviews", {"address": address})["review"]


def first(words, shape):
    return {"touched": [{"line": "n3", "card": "k1", "does": "against"}, {"line": "n4", "card": "k1", "does": "follows"}, {"line": "n99", "card": "k1", "does": "against"},
                        {"line": "n3", "card": "k9", "does": "against"}, "no"]}


def test_the_new_lines_and_their_numbers():
    assert critic.added(PATCH) == [(2, "  db: mysql:9"), (3, "  cache: none"), (22, "zanzibar_line: 1"), (23, "last: 2")]


def test_it_names_file_line_and_card_and_keeps_no_code(github):
    decided(github.asha)
    github.use(first)
    out = check(github.asha)
    assert [(x["path"], x["line"], x["value"], x["closest"]) for x in out["found"]] == [("compose.yaml", 2, "Postgres", False)]
    assert out["helped"] == "Adaption" and "1 files were not read" in out["notes"][0]
    assert "zanzibar" not in github.everything() and "mysql" not in github.everything()
    assert {r.method for r in github.asked} == {"GET"} and {r.url.host for r in github.asked} == {"api.github.com"}


def test_without_the_model_it_claims_nothing(github):
    decided(github.asha)
    out = check(github.asha)
    assert out["helped"] == "" and [(x["closest"], x["line"]) for x in out["found"]] == [(True, 0)]


def test_when_the_model_fails_it_says_so(github):
    decided(github.asha)
    github.use(lambda words, shape: "nonsense")
    out = check(github.asha)
    assert all(x["closest"] for x in out["found"]) and any("not checked" in x for x in out["notes"])


def test_secrets_never_reach_the_model(github):
    from test_agents import FAKE_KEY
    decided(github.asha)
    github.files = [{"filename": "a.env", "patch": f"@@ -0,0 +1 @@\n+KEY={FAKE_KEY}"}]
    read = []
    github.use(lambda words, shape: read.append(words) or {"touched": []})
    check(github.asha)
    assert read and FAKE_KEY[8:] not in read[0]


def test_private_code_goes_to_the_model_only_if_its_reader_allows_it(github):
    decided(github.asha)
    github.pull["base"]["repo"]["private"] = True
    read = []
    github.use(lambda words, shape: read.append(words) or {"touched": []})
    check(github.asha)
    assert read == []
    github.asha.ok("/api/helper/private", {"allowed": True})
    check(github.asha)
    assert len(read) == 1


def test_only_its_owner_sees_it_until_it_is_shared_and_never_a_private_card(github):
    github.asha.card("Zanzibar", "the code name", shared=False, type="fact")
    decided(github.asha)
    out = check(github.asha)  # without the model: the closest cards, one of them private
    assert {x["shared"] for x in out["found"]} == {True, False}
    assert github.ravi.get("/api/reviews").json() == {"reviews": []}
    for path in ("/api/state", "/api/replay"):
        assert "pull_check" not in github.ravi.get(path).text
    for action in ("share", "delete"):
        assert github.ravi.post(f"/api/reviews/{out['id']}/{action}").status_code == 404
    for _ in range(2):
        github.asha.ok(f"/api/reviews/{out['id']}/share")
    seen, = github.ravi.get("/api/reviews").json()["reviews"]
    assert [x["subject"] for x in seen["found"]] == ["Database"] and "Zanzibar" not in json.dumps(seen) and seen["cards"] is None
    assert [e["kind"] for e in github.ravi.state()["events"]].count("pull_check_shared") == 1
    github.asha.ok(f"/api/reviews/{out['id']}/delete")
    assert github.ravi.get("/api/reviews").json() == {"reviews": []} and github.asha.get("/api/log/check").json() == {"intact": True}


def test_only_real_addresses_of_pull_requests(github):
    for bad in ("https://evil.example/a/b/pull/7", "https://github.com.evil.example/a/b/pull/7", "https://github.com/a/../pull/7", "https://github.com/a/b/issues/7", "a/b", "https://github.com/a/b/pull/7x", "https://u@github.com/a/b/pull/7"):
        assert github.asha.post("/api/reviews", {"address": bad}).json()["code"] == "bad_address", bad
    assert github.asked == []
    assert critic.address("github.com/a/b/pull/7/files#diff") == ("a/b", 7)


def test_the_token_is_only_for_one_team(github, monkeypatch):
    monkeypatch.setenv("ATOLL_GITHUB_TOKEN", "made-up-token")
    monkeypatch.setenv("ATOLL_GITHUB_TEAM", github.asha.state()["team"]["id"])
    check(github.asha)
    assert all(r.headers["Authorization"] == "Bearer made-up-token" for r in github.asked)
    github.asked.clear()
    check(github.owner("Zoya", team="Other"))
    assert github.asked and all("Authorization" not in r.headers for r in github.asked)


def test_github_trouble_is_said_plainly(github):
    for status, code in ((404, "no_pull"), (403, "github_limit"), (500, "github")):
        github.status = status
        assert github.asha.post("/api/reviews", {"address": ADDRESS}).json()["code"] == code


def test_an_ai_cannot_use_it(github):
    ai = github.asha.agent()
    assert github.client().post("/api/reviews", json={"address": ADDRESS}, headers={"Authorization": f"Bearer {ai.key}"}).status_code in (401, 403)


def test_no_code_can_write_to_github():
    text = Path(critic.__file__).read_text(encoding="utf-8")
    assert not [x for x in (".post(", ".put(", ".patch(", ".delete(", ".request(") if x in text]
