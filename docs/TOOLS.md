# Checked facts about the tools

Checked on 29 December 2026. "Tried" means it was run. "Docs" means it comes from documentation and still needs a real test. If something here fails, trust what you see, then correct this file.

## The account limits we have

Claude Pro, Gemini Pro, and Codex on the free ChatGPT plan. The user is in India.

- Custom MCP servers in the Gemini app are listed as US only. Use Antigravity instead. Google moved Pro users from Gemini CLI to Antigravity CLI (`agy`) in June 2026.
- Free Codex gives a smaller model, with limits.
- ChatGPT on the web needs a paid plan for custom servers, so it is out of scope for now.

- Codex and Antigravity were each tried once with the live site, on 31 December 2026. Codex read the decisions and proposed one. Antigravity had not loaded Atoll as a built-in tool, and called its address with a command of its own. All other tests of the two use a scripted MCP client.

## Postgres for tests (tried, PostgreSQL 18.0 on Windows)

`scripts/testdb.py` runs a separate server on 127.0.0.1:5433 from the installed programs. No administrator rights were needed. Do not capture the output of `pg_ctl start`: the server keeps the pipe open and the caller hangs.

## MCP server (tried, mcp 2.4.1)

- Import `MCPServer` and `Context` from `mcp.server.mcpserver`. The older `FastMCP` name has changed.
- `ctx.headers` gives the HTTP headers inside a tool, so each AI can use its own bearer key.
- `streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True, transport_security=...)` can be mounted in FastAPI. Run `mcp.session_manager.run()` in the app's lifespan.
- Host checking is on by default and rejects a deployed domain. Set `TransportSecuritySettings` on purpose, and keep the key check in front.
- Mounting at `/mcp` redirects a call without the final slash (307). Handle `/mcp` and `/mcp/` both.
- Raise `ToolError` for a message the AI should read.

## Local address (tried, Windows 11)

Use `127.0.0.1`, not `localhost`, in anything a script calls. The server listens on IPv4 only, and Python tries IPv6 first: 2,058 ms per request for `localhost`, 2 ms for `127.0.0.1`. Node took 4 ms and 3 ms.

## Claude Code

Connect (tried, 2.1.358, `claude mcp list` reported Connected):

```
claude mcp add --transport http atoll http://127.0.0.1:8000/mcp --header "Authorization: Bearer KEY"
```

Hooks can post straight to a server (tried, 2.1.358, 30 December 2026: `UserPromptSubmit`, `PostToolUse`, `Stop` and `SessionEnd` arrived). **`SessionStart` does not support `http`**: it was silently skipped, and the docs allow only `command` and `mcp_tool` there. The app's setup text uses a PowerShell command for it, with `"shell": "powershell"` (tried, works). `claude --init-only` runs the start hooks without starting a conversation, which is a free way to test them. Put this in `.claude/settings.local.json`:

```json
{"hooks": {"UserPromptSubmit": [{"hooks": [{
  "type": "http", "url": "http://127.0.0.1:8000/hook", "timeout": 5,
  "headers": {"Authorization": "Bearer $ATOLL_CLAUDE_KEY"},
  "allowedEnvVars": ["ATOLL_CLAUDE_KEY"]}]}]}}
```

- Useful events: SessionStart, UserPromptSubmit, PostToolUse, Stop, SessionEnd.
- `--mcp-config FILE --strict-mcp-config --settings FILE` connects one session without touching any settings (tried). `${ATOLL_CLAUDE_KEY}` in that file's headers is filled in (tried).
- To add context, answer `{"hookSpecificOutput": {"hookEventName": "...", "additionalContext": "..."}}`. The limit is 10,000 characters. The answer must be a JSON object.
- Write added context as facts. Text that sounds like a system command can be treated as an attack.
- The hook sends the prompt and tool input. Do not store them, and never make cards from them. Hooks report activity only.
- Use the SessionStart context to remind the AI to call `share_card`. Put the same reminder in the MCP server's instructions, for tools without hooks. Not tested: which tools show those instructions to the model.

- `env` in `.claude/settings.local.json` reaches command hooks and http hooks, and wins over a variable of the same name saved in Windows (tried, 2.1.358). So each folder can have its own key.

## Settings for one folder only (docs, read again on 30 December 2026)

- Codex: `.codex/config.toml` and `.codex/hooks.json` in the project, only when the project is trusted. Hooks must also be trusted with `/hooks`. `http` hooks are still not documented.
- Antigravity: `.agents/mcp_config.json` in the project, only when the workspace is trusted. **In our one real try, on 31 December 2026, it did not load Atoll from the project.** It said that it reads `~/.gemini/config/mcp_config.json` instead. Not checked further. Same shape as the file for the whole computer. Variables in headers are not documented, so the key goes in the file.

`backend/atoll/connect.ps1` uses these. The older notes below are for the whole computer.

## Codex (docs, <https://learn.chatgpt.com/docs/hooks>)

`%USERPROFILE%\.codex\config.toml`:

```toml
[mcp_servers.atoll]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "ATOLL_CODEX_KEY"
```

- Hooks go in `%USERPROFILE%\.codex\hooks.json`. Only `command` and `mcp_tool` types were documented, not `http`, so use a small Python script that reads JSON on stdin and posts the event name and tool name.
- `commandWindows` replaces `command` on Windows.
- The user must type `/hooks` and trust the hook. A changed hook must be trusted again.
- The script must stay silent and exit 0 when Atoll is not running.

## Antigravity (docs, <https://antigravity.google/docs/mcp/>)

```
agy mcp add --type http -H "Authorization: Bearer KEY" atoll http://127.0.0.1:8000/mcp
```

Or in `%USERPROFILE%\.gemini\config\mcp_config.json`: `{"mcpServers": {"atoll": {"serverUrl": "...", "headers": {"Authorization": "Bearer KEY"}}}}`. The app's own form asks for an https address, and the docs do not say whether a plain http address on this computer works.

## Claude on the web and desktop (docs)

Custom connectors are reached from Anthropic's servers, so they need a public https address and cannot see this computer. A fixed Authorization header can be set under Request headers.

## GitHub (not tried)

Read-only, chosen repositories only. A fine-grained token goes in `ATOLL_GITHUB_TOKEN`. Public repositories work without one, with lower rate limits. One token belongs to one team. Other teams use public repositories only. Posting comments needs the user's separate approval.

## Laya (tried, laya 0.7.1)

```python
import laya
agent = laya.load("convaiinnovations/laya")          # about 800 MB to download
agent.system_one({"text": "..."}, {"reason": {"type": "choice", "instructions": "...", "criteria": {"a": "...", "b": "..."}}})
# answers["reason"] has choice, confidence and probabilities. "noul" is yes/no, "score" is a scale
```

- About 0.45 s per call on two CPU cores. The server used about 2.5 GB of memory.
- Measured on our own small sets: 13 of 64 right on Indian name variants, so plain code does that. 22 of 27 on short office replies, with some confident mistakes.
- The reply is `{"model", "answers": {name: {"choice", "probabilities", "confidence", "answer_confidence"}}}`. `confidence` is a margin and often near 0. Use `answer_confidence`, the probability of the chosen answer.
- Measured again on 30 December 2026 with our step 2 practice data: 0.17 s per answer, 4 s to load from disk, 2 GB of memory. It found no extra decision in 17 doubtful chat lines, and turned 16 right answers of 30 into 17. Not worth 2 GB, so it is off unless `ATOLL_LAYA_PYTHON` is set.
- Also tried: `potion-base-8M` and `potion-multilingual-128M` (model2vec) for "is this the same subject". At every limit they added about as many wrong pairs as right ones, or more. Not used.
- Optional. The hosted version must work without it. Measure whether the chosen host can run it.
- Set `HF_HOME` to a folder on D: before any download. Drive C: is almost full.
- So: never let one model reading do something that cannot be undone. Check it against a second signal, and ask a person when they differ.

## Jev (docs, typesafe-sdk 0.7.6)

`TypeSafeClient()` reads `TYPESAFE_API_KEY`. Call `client.system_one(state=..., questions=...)` with the same question shape as Laya. Read `response.answers["name"].choice` and `.confidence`. Never called with a real key yet.

## Adaption, the sponsor (docs, adaption 0.21.0)

- `Adaption()` reads `ADAPTION_API_KEY`.
- Chat: `client.chat.completions.create(model=..., messages=..., max_tokens=...)`. Models: `client.models.list(type="hosted").data`.
- Data: `client.datasets.upload_file(path, name=..., column_mapping=...)`, then `datasets.adapt(id, estimate=True)` to see the price first.
- Training: `client.autoscientist.create(dataset_id=..., max_iterations=...)`, then poll `autoscientist.get(id)`.
- Checked with a real key on 30 December 2026: one credit is one US dollar. `gemma-4-26b-a4b-it` costs 0.077 for a million tokens in and 0.26 out. Atoll calls `https://api.prod.adaptionlabs.ai/api/v1/chat/completions` with httpx, without their package. JSON answers with a fixed shape work.
- The free plan allows 25 calls and 250,000 tokens a minute for the whole account. Above that it answers 429 with `Retry-After`.
- Training needs at least 1,000 rows, and 10,000 for the larger models. A dataset uploaded with `processing_mode="raw"` skips the paid adaptation. The price of a run is shown only in the app's last step, not by the API.
- **A trained model comes as a download. We found no way to run it on Adaption**, and our free server has 512 MB, far too little for it.
- `sameself/training/adaption_pipeline.py` shows the whole flow.

## Mistakes already made once

An earlier trial build hit these. Write a test for each.

- "our database" and "Database" are the same subject. Match on a cleaned-up key everywhere, including on screen.
- An AI that repeats a disputed choice must be warned again, not told "already known".
- Sharing a private card must announce any clash with other shared cards to everyone who can see both. If the other card is still private, tell only that card's owner. If both are private, tell nobody, unless one person owns both.
- Claude Code and Codex on one computer need separate key variables: `ATOLL_CLAUDE_KEY` and `ATOLL_CODEX_KEY`.
- An AI without hooks must show as connected after its first use, not "Not connected yet".
- SQLite needs `BEGIN IMMEDIATE`, or two writers can break the event chain.
