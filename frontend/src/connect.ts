/** Setup steps for each AI tool, ready to copy. For Windows PowerShell. */
export type Step = { say: string; copy?: string }
export type Tool = { id: string; name: string; tested: string; steps: (site: string, key: string) => Step[] }

const hook = (site: string) => ({
  hooks: [{
    type: 'http', url: `${site}/hook`, timeout: 5,
    headers: { Authorization: 'Bearer $ATOLL_CLAUDE_KEY' }, allowedEnvVars: ['ATOLL_CLAUDE_KEY'],
  }],
})
/** Claude Code cannot post a session start by itself, so a small command does it. It stays silent if Atoll is off. */
const startHook = (site: string) => ({
  hooks: [{
    type: 'command', shell: 'powershell', timeout: 10,
    command: `try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Method Post -Uri '${site}/hook' `
      + `-Headers @{ Authorization = "Bearer $env:ATOLL_CLAUDE_KEY" } -Body '{"hook_event_name":"SessionStart"}').Content } catch {}; exit 0`,
  }],
})
const codexHook = (folder: string) => ({
  hooks: [{ type: 'command', command: `python3 "${folder}/connect/codex_hook.py"`,
    commandWindows: `py -3 "${folder}\\connect\\codex_hook.py"`, timeout: 5 }],
})
const save = (name: string, key: string) => `[Environment]::SetEnvironmentVariable("${name}", "${key}", "User")`

export const TOOLS: Tool[] = [
  {
    id: 'claude-code', name: 'Claude Code', tested: '',
    steps: (site, key) => [
      { say: 'In PowerShell, save the key. Then close that window and open a new one.', copy: save('ATOLL_CLAUDE_KEY', key) },
      { say: 'In your project folder, add Atoll.', copy: `claude mcp add --transport http atoll ${site}/mcp --header "Authorization: Bearer $env:ATOLL_CLAUDE_KEY"` },
      {
        say: 'To show its status too, add this to .claude\\settings.local.json in the same folder. Atoll keeps only the kind of activity, never your prompts.',
        copy: JSON.stringify({ hooks: { SessionStart: [startHook(site)], ...Object.fromEntries(
          ['UserPromptSubmit', 'PostToolUse', 'Stop', 'SessionEnd'].map(e => [e, [hook(site)]])) } }, null, 2),
      },
      { say: 'Start claude in that folder and ask: “Use Atoll to tell me what we decided.”' },
    ],
  },
  {
    id: 'codex', name: 'Codex', tested: 'These steps follow the Codex documentation. They have not been tried with a real Codex yet.',
    steps: (site, key) => [
      { say: 'In PowerShell, save the key. Then close Codex and open it again.', copy: save('ATOLL_CODEX_KEY', key) },
      { say: 'Add this to %USERPROFILE%\\.codex\\config.toml.', copy: `[mcp_servers.atoll]\nurl = "${site}/mcp"\nbearer_token_env_var = "ATOLL_CODEX_KEY"` },
      {
        say: 'To show its status too, add this to %USERPROFILE%\\.codex\\hooks.json. Change C:\\atoll to the folder where Atoll is.',
        copy: JSON.stringify({ hooks: Object.fromEntries(
          ['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'Stop'].map(e => [e, [codexHook('C:\\atoll')]])) }, null, 2),
      },
      { say: 'In Codex, type /hooks and trust the new hook. Do this again whenever the hook changes.' },
    ],
  },
  {
    id: 'antigravity', name: 'Antigravity', tested: 'These steps follow the Antigravity documentation. They have not been tried with a real Antigravity yet.',
    steps: (site, key) => [
      {
        say: 'Add this to %USERPROFILE%\\.gemini\\config\\mcp_config.json. If the file already lists servers, add only the atoll part.',
        copy: JSON.stringify({ mcpServers: { atoll: { serverUrl: `${site}/mcp`, headers: { Authorization: `Bearer ${key}` } } } }, null, 2),
      },
      { say: 'Restart Antigravity and ask: “Use Atoll to tell me what we decided.” It shows as connected after its first use.' },
    ],
  },
  {
    id: 'other', name: 'Another MCP tool', tested: '',
    steps: (site, key) => [
      { say: 'Choose “Streamable HTTP” if the tool asks for a type. This is the address.', copy: `${site}/mcp` },
      { say: 'Add this as a request header.', copy: `Authorization: Bearer ${key}` },
    ],
  },
]
