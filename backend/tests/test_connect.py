"""The setup script on the "Connect an AI" page, run in real PowerShell with a stand-in for each AI tool."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from conftest import free_port, serving

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the setup script is for Windows PowerShell")

# Adds like the real "claude mcp add", and talks to Atoll as the real one does.
FAKE_CLAUDE = r'''
import json, os, sys, urllib.request
from pathlib import Path
home, args = Path(os.environ["USERPROFILE"]), sys.argv[1:]
with (home / "calls.txt").open("a") as f: f.write(json.dumps([os.getcwd(), args]) + "\n")
def post(url, key, body):
    r = urllib.request.Request(url, json.dumps(body).encode(), {"Authorization": "Bearer " + key,
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    return urllib.request.urlopen(r, timeout=10).read()
if args[:2] == ["mcp", "add"]:
    (home / "server.json").write_text(json.dumps([args[args.index("atoll") + 1], args[-1].split()[-1]]))
elif args[:2] == ["mcp", "get"]:
    url, key = json.loads((home / "server.json").read_text())
    print("Authorization: Bearer " + key)
    post(url, key, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
elif args == ["--init-only"]:
    s = json.loads(Path(".claude/settings.local.json").read_text(encoding="utf-8"))
    post(s["hooks"]["Stop"][-1]["hooks"][0]["url"], s["env"]["ATOLL_CLAUDE_KEY"], {"hook_event_name": "SessionStart"})
elif args[:2] == ["mcp", "remove"]:
    sys.stderr.write("No such server\n"); sys.exit(1)
'''
THEIRS = {"permissions": {"allow": ["Bash(npm run test:*)", "Read(~/a & b)"], "deny": []}, "env": {"MINE": "it's <mine>"},
          "hooks": {"Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "echo \"done\" \\ മലയാളം"}]}],
                    "PreCompact": [{"hooks": []}]}, "n": 1.5, "one": ["x"], "nothing": None, "deep": [[1, [2]], {"a": {}}]}


@pytest.fixture
def desk(team, tmp_path):
    """A computer with its own home folder, a project in git, and a running Atoll."""
    home, project = tmp_path / "home", tmp_path / "Asha's പ്ലാൻ project"
    for folder in (home, project, home / "bin"):
        folder.mkdir()
    (home / "claude.py").write_text(FAKE_CLAUDE, encoding="utf-8")
    (home / "bin" / "claude.cmd").write_text(f'@"{sys.executable}" "{home / "claude.py"}" %*\n')
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    with serving(team.app) as site:
        yield Desk(team, home, project, site)


class Desk:
    def __init__(self, team, home, project, site):
        self.team, self.home, self.project, self.site = team, home, project, site

    def paste(self, tool, agent, folder=None, typed="", site=None, claude=True, more="-Wait 1"):
        """What the line on the page does. The folder can be given, so that most tests need not type it."""
        site = site or self.site
        where = f"-Folder '{str(folder or self.project).replace(chr(39), chr(39) * 2)}'" if not typed else ""
        line = (f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; $p = irm '{self.site}/connect.ps1'; "
                f"& ([scriptblock]::Create($p)) -Site '{site}' -Tool '{tool}' -Token '{agent.key}' {where} "
                f"-SaveFor Process -Patience 1 {more}")
        system = Path(os.environ["SystemRoot"]) / "System32"
        git = Path(subprocess.run(["where", "git"], capture_output=True, text=True).stdout.splitlines()[0]).parent
        path = [str(git), str(system), str(system / "WindowsPowerShell/v1.0")] + ([str(self.home / "bin")] if claude else [])
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ATOLL", "CLAUDE"))}
        out = subprocess.run(["powershell", "-NoProfile", "-Command", line], cwd=self.home, input=typed.encode(),
                             env={**env, "USERPROFILE": str(self.home), "PATH": os.pathsep.join(path)},
                             capture_output=True, timeout=60)
        said = (out.stdout + out.stderr).decode("utf-8", "replace")
        assert agent.key not in said
        return said

    def state(self, agent):
        return next(a for a in self.team.asha.state()["agents"] if a["id"] == agent.id)

    def ignored(self, name):
        return subprocess.run(["git", "-C", str(self.project), "check-ignore", "-q", name]).returncode == 0


def test_claude_code_is_connected_and_every_old_setting_stays(desk):
    agent, file = desk.team.asha.agent("Claude"), desk.project / ".claude" / "settings.local.json"
    file.parent.mkdir()
    file.write_text(json.dumps(THEIRS, ensure_ascii=False), encoding="utf-8")
    old = file.read_bytes()
    assert desk.state(agent)["connected_at"] is None
    said = desk.paste("claude-code", agent)
    assert "Connected." in said and "Not connected" not in said, said
    assert desk.state(agent)["connected_at"] and desk.state(agent)["activity"] == "started"

    def check(key):
        now = json.loads(file.read_text(encoding="utf-8"))
        assert now["env"] == {"MINE": "it's <mine>", "ATOLL_CLAUDE_KEY": key}
        assert now["hooks"]["Stop"][0] == THEIRS["hooks"]["Stop"][0] and now["hooks"]["PreCompact"] == [{"hooks": []}]
        assert {e: len(now["hooks"][e]) for e in now["hooks"]} == {
            "Stop": 2, "PreCompact": 1, "SessionStart": 1, "UserPromptSubmit": 1, "PostToolUse": 1, "SessionEnd": 1}
        assert {k: v for k, v in now.items() if k not in ("env", "hooks")} == \
            {k: v for k, v in THEIRS.items() if k not in ("env", "hooks")}
    check(agent.key)
    assert (file.parent / "settings.local.json.before-atoll").read_bytes() == old
    assert desk.ignored(".claude/settings.local.json") and desk.ignored(".claude/settings.local.json.before-atoll")
    calls = [json.loads(x) for x in (desk.home / "calls.txt").read_text().splitlines()]
    assert all(Path(where) == desk.project for where, _ in calls), "Atoll must be added for this folder only"

    again = desk.team.asha.agent("Claude again")  # a second time: the new key replaces the old one, and nothing doubles
    assert "Connected." in desk.paste("claude-code", again)
    check(again.key)
    assert (file.parent / "settings.local.json.before-atoll").read_bytes() == old


@pytest.mark.parametrize("text", ['{"a": 1,}', '{"hooks": [1]}', "[]", '{"a": 1 /* mine */}'])
def test_a_settings_file_it_cannot_read_is_not_touched(desk, text):
    file = desk.project / ".claude" / "settings.local.json"
    file.parent.mkdir()
    file.write_text(text)
    said = desk.paste("claude-code", desk.team.asha.agent())
    assert "Not connected." in said and "settings.local.json" in said
    assert file.read_text() == text and not (desk.home / "calls.txt").exists()


def test_a_key_is_never_written_to_a_file_that_git_shares(desk):
    for tool, name in (("claude-code", ".claude/settings.local.json"), ("antigravity", ".agents/mcp_config.json")):
        file = desk.project / name
        file.parent.mkdir()
        file.write_text("{}")
        subprocess.run(["git", "-C", str(desk.project), "add", "-f", name], check=True, capture_output=True)
        said = desk.paste(tool, desk.team.asha.agent())
        assert "Not connected." in said and "git rm --cached" in said
        assert file.read_text() == "{}"


def test_it_says_what_went_wrong(desk):
    agent = desk.team.asha.agent()
    assert "Claude Code was not found" in desk.paste("claude-code", agent, claude=False)
    assert "There is no folder" in desk.paste("claude-code", agent, folder=desk.home / "nowhere")
    assert "personal folder" in desk.paste("claude-code", agent, folder=desk.home)
    assert "did not answer" in desk.paste("claude-code", agent, site=f"http://127.0.0.1:{free_port()}")
    desk.team.asha.ok(f"/api/agents/{agent.id}/stop")
    assert "This key does not work any more" in desk.paste("claude-code", agent)
    assert list(desk.project.iterdir()) == [desk.project / ".git"]


def test_it_asks_for_the_folder_until_there_is_one(desk):
    (desk.home / "shop").mkdir()
    said = desk.paste("claude-code", desk.team.asha.agent(), typed=f'nowhere\n\n"{desk.home / "shop"}"\n')
    assert said.count("Which folder is your project in?") == 3 and "Connected." in said, said
    assert "only when you open Claude Code in that folder" in said
    assert (desk.home / "shop" / ".claude" / "settings.local.json").is_file()


def test_codex_settings_are_added_and_its_hook_reports(desk):
    agent, folder = desk.team.asha.agent("Codex", "codex"), desk.project / ".codex"
    folder.mkdir()
    mine = 'model = "x"\n\n[mcp_servers.other]\nurl = "http://o"\n\n[mcp_servers.atoll]\nurl = "old"\n\n[mcp_servers.atoll.tools]\na = 1\n\n[tui]\nb = "[c]"\n'
    (folder / "config.toml").write_text(mine)
    (folder / "hooks.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}))
    said = desk.paste("codex", agent)
    assert "Not connected yet" in said and "/hooks" in said, said

    import tomllib
    text = (folder / "config.toml").read_text()
    name = f"ATOLL_KEY_{agent.id[:8].upper()}"
    assert tomllib.loads(text) == {"model": "x", "tui": {"b": "[c]"}, "mcp_servers": {
        "other": {"url": "http://o"}, "atoll": {"url": f"{desk.site}/mcp", "bearer_token_env_var": name}}}
    assert (folder / "config.toml.before-atoll").read_text() == mine
    assert not any(agent.key in f.read_text(encoding="utf-8") for f in folder.iterdir()), "the key belongs in Windows, not in the project"

    hooks = json.loads((folder / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert hooks["Stop"][0]["hooks"][0]["command"] == "mine" and len(hooks["Stop"]) == 2
    for event, seen, answer in (("SessionStart", "started", "share_card"), ("Stop", "waiting", "")):
        out = subprocess.run(hooks[event][-1]["hooks"][0]["command"], env={**os.environ, name: agent.key},
                             capture_output=True, text=True, input='{"prompt": "private"}')
        assert out.returncode == 0 and (answer in out.stdout if answer else not out.stdout.strip()), out
        assert desk.state(agent)["activity"] == seen


def test_a_codex_file_it_cannot_add_to_is_not_touched(desk):
    (desk.project / ".codex").mkdir()
    file = desk.project / ".codex" / "config.toml"
    file.write_text('mcp_servers = { a = { url = "x" } }\n')
    assert "Do it by hand" in desk.paste("codex", desk.team.asha.agent("Codex", "codex"))
    assert file.read_text() == 'mcp_servers = { a = { url = "x" } }\n' and len(list(file.parent.iterdir())) == 1


def test_it_says_connected_when_antigravity_opens(desk):
    agent, file = desk.team.asha.agent("Anti", "antigravity"), desk.project / ".agents" / "mcp_config.json"
    file.parent.mkdir()
    file.write_text('{"mcpServers": {"other": {"command": "x", "args": []}}}')

    def open_tool():
        for _ in range(200):
            time.sleep(0.1)
            entry = json.loads(file.read_text(encoding="utf-8"))["mcpServers"].get("atoll")
            if entry:
                time.sleep(1)
                httpx.post(entry["serverUrl"], headers={**entry["headers"], "Accept": "application/json, text/event-stream"},
                           json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                return
    opening = threading.Thread(target=open_tool)
    opening.start()
    said = desk.paste("antigravity", agent, more="-Wait 20")
    opening.join()
    assert "Connected." in said and "Not connected" not in said, said
    assert json.loads(file.read_text(encoding="utf-8"))["mcpServers"]["other"] == {"command": "x", "args": []}
    assert desk.ignored(".agents/mcp_config.json")


def test_asking_does_not_count_as_the_first_message(team):
    agent = team.asha.agent("Claude")
    reply = agent.http.get("/api/connected", headers=agent.headers)
    assert reply.json() == {"id": agent.id, "name": "Claude", "team": team.asha.state()["team"]["name"],
                            "connected": False, "active": False}
    assert agent.http.get("/api/connected", headers={"Authorization": f"Bearer {team.asha.key}"}).status_code == 401
    assert agent.key not in agent.http.get("/connect.ps1").text
    assert next(a for a in team.asha.state()["agents"] if a["id"] == agent.id)["state"] == "never"
    agent.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert agent.http.get("/api/connected", headers=agent.headers).json()["connected"] is True
