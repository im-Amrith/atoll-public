/** How to connect each AI tool: one line for Windows PowerShell, and the same by hand. */
export type Step = { say: string; copy?: string }
export type Tool = { id: string; name: string; tested: string; easy: boolean; after: string; steps: (site: string, key: string) => Step[] }

/** Fetches backend/atoll/connect.ps1 from this Atoll and runs it. One line, so that nothing is lost when it is pasted. */
export const line = (tool: string, site: string, key: string) =>
  `$atoll = '${site}'; $setup = try { irm "$atoll/connect.ps1" -TimeoutSec 120 } catch { Write-Host "Not connected. Atoll did not answer at $atoll. Check that it is running, then paste this again." -ForegroundColor Red }; `
  + `if ($setup) { & ([scriptblock]::Create($setup)) -Site $atoll -Tool '${tool}' -Token '${key}' }`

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
const ADD = 'If the file is there already, add only the new parts and keep the rest.'
const FIRST = 'ask: “Use Atoll to tell me what we decided.”'

export const TOOLS: Tool[] = [
  {
    id: 'claude-code', name: 'Claude Code', tested: '', easy: true, after: `Start claude in your project folder and ${FIRST}`,
    steps: (site, key) => [
      { say: 'Open PowerShell in your project folder and add Atoll.', copy: `claude mcp add --transport http atoll ${site}/mcp --header "Authorization: Bearer ${key}"` },
      {
        say: `To show its status too, put this in .claude\\settings.local.json in the same folder. ${ADD} It holds your key, so never share that file or add it to git.`,
        copy: JSON.stringify({ env: { ATOLL_CLAUDE_KEY: key }, hooks: { SessionStart: [startHook(site)], ...Object.fromEntries(
          ['UserPromptSubmit', 'PostToolUse', 'Stop', 'SessionEnd'].map(e => [e, [hook(site)]])) } }, null, 2),
      },
      { say: `Start claude in that folder and ${FIRST}` },
    ],
  },
  {
    id: 'codex', name: 'Codex', tested: 'This follows the Codex documentation. It has not been tried with a real Codex yet.', easy: true,
    after: 'The window tells you what to do in Codex: trust the folder, then type /hooks and trust the ones from Atoll.',
    steps: (site, key) => [
      { say: 'In PowerShell, save the key. Then close Codex and open it again.', copy: `[Environment]::SetEnvironmentVariable("ATOLL_CODEX_KEY", "${key}", "User")` },
      { say: `Put this in .codex\\config.toml in your project folder. ${ADD}`, copy: `[mcp_servers.atoll]\nurl = "${site}/mcp"\nbearer_token_env_var = "ATOLL_CODEX_KEY"` },
      {
        say: `To show its status too, put this in .codex\\hooks.json in the same folder. ${ADD} It needs Python and a copy of Atoll: change C:\\atoll to where that is.`,
        copy: JSON.stringify({ hooks: Object.fromEntries(
          ['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'Stop'].map(e => [e, [codexHook('C:\\atoll')]])) }, null, 2),
      },
      { say: 'Open Codex in that folder and trust the folder. Type /hooks and trust the new ones. Do this again whenever they change.' },
    ],
  },
  {
    id: 'antigravity', name: 'Antigravity', tested: 'This follows the Antigravity documentation. It has not been tried with a real Antigravity yet.', easy: true,
    after: `Open your project folder in Antigravity, trust it, and ${FIRST}`,
    steps: (site, key) => [
      {
        say: `Put this in .agents\\mcp_config.json in your project folder. ${ADD} It holds your key, so never share that file or add it to git.`,
        copy: JSON.stringify({ mcpServers: { atoll: { serverUrl: `${site}/mcp`, headers: { Authorization: `Bearer ${key}` } } } }, null, 2),
      },
      { say: `Close Antigravity, open that folder in it, and ${FIRST}` },
    ],
  },
  {
    id: 'other', name: 'Another MCP tool', tested: '', easy: false, after: '',
    steps: (site, key) => [
      { say: 'Choose “Streamable HTTP” if the tool asks for a type. This is the address.', copy: `${site}/mcp` },
      { say: 'Add this as a request header.', copy: `Authorization: Bearer ${key}` },
    ],
  },
]
