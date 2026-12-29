"""The MCP tools, the hook address, the limits and the stop button."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import SITE

FAKE_KEY = "sk-" + "proj-" + "Zq8vN3xLr7TbW2mKd9HsPf4Y"


def test_an_ai_reads_and_adds_to_one_record(team):
    claude, codex = team.asha.agent("Claude", may_share=True), team.ravi.agent("Codex", "codex")
    made = claude.share(reason="We know it well", proof="Asha: let's go with Postgres")
    team.asha.agree(team.asha.see(made["card"]["id"]).json()["card"])
    brief = json.loads(codex.ok("get_brief"))
    assert brief["decisions"][0]["value"] == "Postgres"
    found = json.loads(codex.ok("find_decision", question="why did we choose postgres?"))
    assert found["found"][0]["reason"] == "We know it well"
    assert found["found"][0]["agreed_by"] == "Asha"
    nothing = json.loads(codex.ok("find_decision", question="which payroll provider"))
    assert nothing["found"] == [] and "nothing" in nothing["message"].lower()


@pytest.mark.parametrize("path", ["/mcp", "/mcp/"])
def test_the_mcp_address_works_with_and_without_a_final_slash(team, path):
    assert team.asha.agent().rpc("tools/list", path=path).status_code == 200


def test_the_mcp_instructions_remind_the_ai_to_share(team):
    agent = team.asha.agent()
    result = agent.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert "share_card" in result["instructions"]


def test_a_wrong_missing_or_stopped_key_gets_the_same_refusal(team):
    agent = team.asha.agent()
    stopped = team.asha.agent("Old")
    team.asha.ok(f"/api/agents/{stopped.id}/stop")
    replies = [stopped.rpc("tools/list"), stopped.hook("Stop")]
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": f"Bearer {team.asha.key}"}):
        for path in ("/mcp", "/hook"):
            replies.append(agent.http.post(path, headers=headers, json={"hook_event_name": "Stop"}))
    assert {r.status_code for r in replies} == {401}
    assert len({r.text for r in replies}) == 1
    assert agent.rpc("tools/list").status_code == 200


def test_only_its_owner_or_the_team_owner_stops_an_agent(team):
    agent = team.ravi.agent()
    assert team.meera.post(f"/api/agents/{agent.id}/stop").status_code == 403
    team.asha.ok(f"/api/agents/{agent.id}/stop")
    assert agent.rpc("tools/list").status_code == 401


def test_an_ai_without_hooks_shows_as_connected_after_its_first_use(team):
    agent = team.ravi.agent("Codex", "codex")
    def seen():
        return next(a for a in team.asha.state()["agents"] if a["id"] == agent.id)
    assert seen()["state"] == "never"
    agent.ok("get_brief")
    assert seen()["state"] == "active"
    team.clock.forward(minutes=16)
    assert seen()["state"] == "asleep"


# Rule D: task text

def test_task_text_has_secrets_removed_and_is_cut_to_200_characters(team):
    agent = team.ravi.agent()
    agent.ok("update_status", task="Rotating " + FAKE_KEY + " for the billing service")
    def task():
        return next(a for a in team.meera.state()["agents"] if a["id"] == agent.id)["task"]
    assert FAKE_KEY not in task() and "billing service" in task()
    agent.ok("update_status", task="word " * 100)
    assert len(task()) <= 200
    # A key across the edge must not leave its first half behind.
    agent.ok("update_status", task="a" * 185 + " " + FAKE_KEY)
    assert len(task()) <= 200 and "sk-" not in task()
    assert FAKE_KEY[:12] not in team.everything()


def test_the_ai_is_told_that_its_task_is_visible(team):
    tools = team.asha.agent().rpc("tools/list").json()["result"]["tools"]
    status = next(t for t in tools if t["name"] == "update_status")
    assert "team can see" in status["description"].lower()


def test_secrets_are_removed_from_every_text_field(team):
    agent = team.asha.agent(FAKE_KEY[:0] + "Claude", may_share=True)
    made = agent.share("Key " + FAKE_KEY, "v " + FAKE_KEY, text="t " + FAKE_KEY, reason="r " + FAKE_KEY,
                       proof="p " + FAKE_KEY, source="https://x.example/?token=" + FAKE_KEY)
    card = team.ravi.see(made["card"]["id"]).json()["card"]
    team.ravi.act("object", card, {"reason": "o " + FAKE_KEY})
    team.asha.ok("/api/agents", {"name": "n " + FAKE_KEY, "tool": "codex"})
    team.asha.ok("/api/invites", {"name": "i " + FAKE_KEY})
    team.asha.card("a", "b", text="web " + FAKE_KEY)
    assert FAKE_KEY not in team.everything()
    assert FAKE_KEY[8:] not in team.everything()


@pytest.mark.parametrize("field,limit", [("subject", 80), ("value", 120), ("text", 500),
                                         ("reason", 500), ("proof", 300)])
def test_card_fields_have_limits(team, field, limit):
    agent = team.asha.agent()
    assert agent.call("share_card", **{"type": "decision", "subject": "S", "value": "V", "text": "T",
                                       field: "ab " * (limit // 3 + 2)})[0] is False
    agent.share(**{"subject": "S", field: ("ab " * limit)[:limit].strip()})


# Hooks

HOOKS = ["SessionStart", "UserPromptSubmit", "PostToolUse", "Stop", "SessionEnd"]


@pytest.mark.parametrize("event", HOOKS)
def test_hooks_keep_only_the_kind_of_activity(team, event):
    agent = team.asha.agent()
    marker = "tangerine-marker"
    reply = agent.hook(event, prompt=marker, cwd=f"C:/{marker}", tool_name=marker, session_id=marker,
                       tool_input={"command": marker}, tool_response={"stdout": marker}, transcript_path=marker)
    assert reply.status_code == 200 and isinstance(reply.json(), dict)
    assert marker not in team.everything() and marker not in reply.text
    assert team.asha.state()["cards"] == []
    kinds = {"SessionStart": "started", "UserPromptSubmit": "working", "PostToolUse": "using_tool",
             "Stop": "waiting", "SessionEnd": "ended"}
    seen = team.ravi.state()["agents"][0]
    assert seen["activity"] == kinds[event]


def test_session_start_reminds_the_ai_to_share(team):
    out = team.asha.agent().hook("SessionStart").json()["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart" and "share_card" in out["additionalContext"]


def test_an_unknown_or_broken_hook_is_harmless(team):
    agent = team.asha.agent()
    before = team.everything()
    assert agent.hook("Something<script>").status_code == 200
    broken = agent.http.post("/hook", headers=agent.headers, content=b"{not json")
    assert broken.status_code == 200
    assert "script" not in team.everything()
    assert len(team.everything()) == len(before)


def test_many_hooks_in_a_minute_do_not_flood_the_log(team):
    agent = team.asha.agent()
    for _ in range(20):
        agent.hook("PostToolUse")
    activity = [e for e in team.asha.state()["events"] if e["kind"] == "activity"]
    assert len(activity) == 1


def test_an_ai_that_calls_too_often_is_slowed_down(team):
    agent = team.asha.agent()
    results = [agent.call("get_brief") for _ in range(130)]
    assert results[0][0] and not results[-1][0]
    assert "minute" in results[-1][1]
    team.clock.forward(minutes=2)
    assert agent.call("get_brief")[0]


def test_the_codex_script_is_silent_when_atoll_is_not_running(tmp_path):
    script = Path(__file__).resolve().parents[2] / "connect" / "codex_hook.py"
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=20,
                          input=json.dumps({"hook_event_name": "Stop", "prompt": "x"}),
                          env={"ATOLL_URL": "http://127.0.0.1:9", "ATOLL_CODEX_KEY": "k", "SYSTEMROOT":
                               __import__("os").environ.get("SYSTEMROOT", "")})
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_setup_text_uses_two_key_names_and_the_right_address(team):
    page = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "connect.ts").read_text(encoding="utf-8")
    assert "ATOLL_CLAUDE_KEY" in page and "ATOLL_CODEX_KEY" in page
    assert "localhost" not in page
    assert SITE.startswith("http://127.0.0.1")


def test_session_start_uses_a_command_because_claude_code_skips_http_there():
    page = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "connect.ts").read_text(encoding="utf-8")
    assert "SessionStart: [startHook(site)]" in page and "type: 'command', shell: 'powershell'" in page
