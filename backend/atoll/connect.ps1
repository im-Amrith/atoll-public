# Connects one AI tool to Atoll, for one project folder. Atoll's "Connect an AI" page shows the line that runs this.
# It adds to settings files and never replaces them. A copy of each file it changes is kept as NAME.before-atoll.
param([string]$Site, [string]$Tool, [string]$Token, [string]$Folder = '', [int]$Wait = 180, [string]$SaveFor = 'User', [int]$Patience = 100)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Site = $Site.TrimEnd('/')
$names = @{ 'claude-code' = 'Claude Code'; 'codex' = 'Codex'; 'antigravity' = 'Antigravity' }
$app = $names[$Tool]
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Say([string]$text, [string]$color = 'Gray') { Write-Host $text -ForegroundColor $color }

function Hide([string]$text) { $text.Replace($Token, '(key)') }

function Ask-Atoll([int]$patience) {
    # Asks whether the key works and whether the AI was heard yet. It does not count as the AI's first message.
    $until = (Get-Date).AddSeconds($patience); $told = $false
    while ($true) {
        try {
            return Invoke-RestMethod -Uri "$Site/api/connected" -Headers @{ Authorization = "Bearer $Token" } -TimeoutSec 70
        } catch {
            $code = 0
            if ($_.Exception.PSObject.Properties['Response'] -and $_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            if ($code -eq 401) { throw 'This key does not work any more. In Atoll, choose "Connect an AI" again and paste the new line.' }
            if ((Get-Date) -ge $until) { throw "Atoll did not answer at $Site. Check that it is running, then paste the line again." }
            if (-not $told) { Say 'Atoll is waking up. This can take about a minute.'; $told = $true }
            Start-Sleep -Seconds 3
        }
    }
}

function Run-Quiet([scriptblock]$work) {
    # Programs may write notes to the error stream. That must not stop this script.
    $ErrorActionPreference = 'Continue'
    (& $work 2>&1 | ForEach-Object { "$_" }) -join "`n"
}

function Find-Folder {
    $given = $Folder
    $here = (Get-Location).ProviderPath
    $ordinary = $here -and $here.TrimEnd('\') -ne "$env:USERPROFILE".TrimEnd('\') -and $here -notlike "$env:windir*" -and
        $here -ne [IO.Path]::GetPathRoot($here)
    while ($true) {
        if (-not $given) {
            Say ''
            Say 'Which folder is your project in?' White
            Say "Atoll will work only when you open $app in that folder."
            Say 'Drag the folder into this window, or type where it is. Then press Enter.'
            if ($ordinary) { Say "Or only press Enter to use this one: $here" }
            $given = Read-Host 'Folder'
            if (-not $given.Trim() -and $ordinary) { $given = $here }
        }
        $path = $given.Trim().TrimStart('&').Trim().Trim('"', "'")
        if ($path -and (Test-Path -LiteralPath $path -PathType Container)) {
            $full = (Resolve-Path -LiteralPath $path).ProviderPath
            if ($full -eq [IO.Path]::GetPathRoot($full)) { $wrong = 'That is a whole drive. Choose the folder of one project.' }
            elseif ($full.TrimEnd('\') -eq "$env:USERPROFILE".TrimEnd('\')) { $wrong = 'That is your personal folder. Choose the folder of one project.' }
            else { return $full.TrimEnd('\') }
        } else { $wrong = "There is no folder at: $path" }
        if ($Folder) { throw $wrong }
        Say $wrong Yellow
        $given = ''
    }
}

# Settings files

function Read-Settings([string]$path) {
    if (-not (Test-Path -LiteralPath $path)) { return [pscustomobject]@{} }
    $text = [IO.File]::ReadAllText($path)
    if (-not $text.Trim()) { return [pscustomobject]@{} }
    try {
        if ('System.Text.Json.JsonDocument' -as [type]) { [void][System.Text.Json.JsonDocument]::Parse($text) }
        $data = ConvertFrom-Json -InputObject $text
    } catch { $data = $null }
    if ($data -isnot [Management.Automation.PSCustomObject]) {
        throw "Atoll cannot read $path, so it changed nothing. It is not valid JSON, perhaps because of a missing comma or a comment. Correct the file, then paste the line again."
    }
    return $data
}

function Get-Part($data, [string]$name, [string]$path) {
    # The object called $name inside $data. Made when it is missing.
    $there = $data.PSObject.Properties[$name]
    if (-not $there -or $null -eq $there.Value) {
        $data | Add-Member -NotePropertyName $name -NotePropertyValue ([pscustomobject]@{}) -Force
    } elseif ($there.Value -isnot [Management.Automation.PSCustomObject]) {
        throw "In $path, `"$name`" is not a group of settings, so Atoll changed nothing. Correct the file, then paste the line again."
    }
    return $data.PSObject.Properties[$name].Value
}

function Format-Settings($data) {
    # The same easy-to-read layout in every version of PowerShell.
    $short = ConvertTo-Json -InputObject $data -Depth 100 -Compress
    $short = [regex]::Replace($short, '\\(u0027|u0026|u003c|u003e|\\)', { param($m) switch ($m.Value) {
        '\u0027' { "'" } '\u0026' { '&' } '\u003c' { '<' } '\u003e' { '>' } default { $m.Value } } })
    $out = New-Object Text.StringBuilder; $deep = 0
    foreach ($m in [regex]::Matches($short, '"(?:[^"\\]|\\.)*"|\{\}|\[\]|[{}\[\],:]|[^"{}\[\],:]+')) {
        $new = "`n" + '  ' * $deep
        switch -Regex ($m.Value) {
            '^(\{|\[)$' { $deep++; [void]$out.Append($m.Value).Append("`n" + '  ' * $deep); break }
            '^(\}|\])$' { $deep--; [void]$out.Append("`n" + '  ' * $deep).Append($m.Value); break }
            '^,$' { [void]$out.Append(',').Append($new); break }
            '^:$' { [void]$out.Append(': '); break }
            default { [void]$out.Append($m.Value) }
        }
    }
    return $out.ToString() + "`n"
}

function Save-File([string]$path, [string]$text) {
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path))
    if (Test-Path -LiteralPath $path) {
        if ([IO.File]::ReadAllText($path) -ceq $text) { return }
        $copy = "$path.before-atoll"
        if (Test-Path -LiteralPath $copy) { $copy = "$copy-" + (Get-Date -Format 'yyyyMMdd-HHmmss') }
        Copy-Item -LiteralPath $path -Destination $copy
        Say "Added to $path. The old one is kept as $([IO.Path]::GetFileName($copy))."
    } else { Say "Made $path." }
    $new = "$path.atoll-new"
    [IO.File]::WriteAllText($new, $text, (New-Object Text.UTF8Encoding $false))
    Move-Item -LiteralPath $new -Destination $path -Force
}

function Set-Hooks($data, [string]$path, [string]$ours, $new) {
    # Takes out Atoll's own older hooks, keeps every other one, and adds the new ones.
    $hooks = Get-Part $data 'hooks' $path
    foreach ($event in $new.Keys) {
        $old = $hooks.PSObject.Properties[$event]
        $keep = New-Object Collections.ArrayList
        if ($old) {
            foreach ($group in @($old.Value)) {
                if ($null -eq $group) { continue }
                $list = $group.PSObject.Properties['hooks']
                if (-not $list) { [void]$keep.Add($group); continue }
                $others = @(@($list.Value) | Where-Object { (ConvertTo-Json -InputObject $_ -Depth 100 -Compress) -notmatch $ours })
                if ($others.Count -eq @($list.Value).Count) { [void]$keep.Add($group) }
                elseif ($others.Count) { $group.hooks = [object[]]$others; [void]$keep.Add($group) }
            }
        }
        [void]$keep.Add([pscustomobject]@{ hooks = [object[]]@($new[$event]) })
        $hooks | Add-Member -NotePropertyName $event -NotePropertyValue ([object[]]$keep.ToArray()) -Force
    }
}

# Git: a file with a key in it must never be shared by accident.

function Test-Shared([string]$root, [string]$file) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return $false }
    return [bool](Run-Quiet { git -C $root ls-files -- $file } | Where-Object { $_ -and $_ -notmatch '^fatal' })
}

function Stop-Sharing([string]$root, [string[]]$files) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return }
    $top = Run-Quiet { git -C $root rev-parse --show-prefix --absolute-git-dir --git-common-dir }
    $lines = $top -split "`n"
    if ($top -match 'fatal' -or $lines.Count -lt 3) { return }
    $common = $lines[2]
    if (-not [IO.Path]::IsPathRooted($common)) { $common = Join-Path $root $common }
    $list = Join-Path $common 'info\exclude'
    $have = if (Test-Path -LiteralPath $list) { [IO.File]::ReadAllText($list) } else { '' }
    $add = ''
    foreach ($file in $files) {
        $line = '/' + $lines[0] + $file
        if (($have -split "\r?\n") -cnotcontains $line) { $add += "$line`n" }
    }
    if ($add) {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($list))
        if ($have -and -not $have.EndsWith("`n")) { $add = "`n" + $add }
        [IO.File]::AppendAllText($list, $add)
    }
}

function Refuse-Shared([string]$root, [string]$file) {
    if (Test-Shared $root $file) {
        throw "$file is in this project's git, so your key would reach everyone with the code. Nothing was changed. Take that file out of git first (git rm --cached $file), or use `"Do it by hand`"."
    }
}

# The tools

function Connect-Claude([string]$root) {
    if (-not (Get-Command claude -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'Claude Code was not found on this computer. Install it, open a new PowerShell window, and paste the same line again.'
    }
    $claude = @(Get-Command claude -CommandType Application)[0].Source
    $file = '.claude/settings.local.json'; $path = Join-Path $root '.claude\settings.local.json'
    Refuse-Shared $root $file
    $data = Read-Settings $path
    (Get-Part $data 'env' $path) | Add-Member -NotePropertyName 'ATOLL_CLAUDE_KEY' -NotePropertyValue $Token -Force
    $start = "try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Method Post -Uri '$Site/hook' -Headers @{ Authorization = `"Bearer `$env:ATOLL_CLAUDE_KEY`" } -Body '{`"hook_event_name`":`"SessionStart`"}').Content } catch {}; exit 0"
    $new = [ordered]@{ SessionStart = [pscustomobject][ordered]@{ type = 'command'; shell = 'powershell'; timeout = 10; command = $start } }
    foreach ($event in 'UserPromptSubmit', 'PostToolUse', 'Stop', 'SessionEnd') {
        $new[$event] = [pscustomobject][ordered]@{ type = 'http'; url = "$Site/hook"; timeout = 5
            headers = [pscustomobject]@{ Authorization = 'Bearer $ATOLL_CLAUDE_KEY' }; allowedEnvVars = [object[]]@('ATOLL_CLAUDE_KEY') }
    }
    Set-Hooks $data $path 'ATOLL_CLAUDE_KEY' $new
    Stop-Sharing $root @($file, "$file.before-atoll*")
    Save-File $path (Format-Settings $data)

    $own = if ($env:CLAUDE_CONFIG_DIR) { Join-Path $env:CLAUDE_CONFIG_DIR '.claude.json' } else { Join-Path $env:USERPROFILE '.claude.json' }
    if (Test-Path -LiteralPath $own) { Copy-Item -LiteralPath $own -Destination "$own.before-atoll" -Force }
    Push-Location -LiteralPath $root
    try {
        [void](Run-Quiet { & $claude mcp remove atoll --scope local })
        $said = Run-Quiet { & $claude mcp add --scope local --transport http atoll "$Site/mcp" --header "Authorization: Bearer $Token" }
        if ($LASTEXITCODE -ne 0) { throw ('Claude Code could not add Atoll. It said: ' + (Hide $said)) }
        Say 'Checking that Claude Code can reach Atoll.'
        $said = Run-Quiet { & $claude mcp get atoll }
        # Runs only the hooks at the start of a session. No conversation, so it costs nothing.
        $p = Start-Process -FilePath $claude -ArgumentList '--init-only' -WorkingDirectory $root -WindowStyle Hidden -PassThru
        if (-not $p.WaitForExit(40000)) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    } finally { Pop-Location }
    $now = Ask-Atoll 10
    if (-not $now.connected) {
        throw ("Claude Code has the settings, but its message did not reach Atoll. Start claude in $root and type /mcp to see why. It said: " + (Hide $said))
    }
    if (-not $now.active) {
        Say 'Its tools work. Its status will show in Atoll when you next start Claude Code in this folder.' Yellow
    }
}

function Connect-Codex([string]$root, [string]$id) {
    $path = Join-Path $root '.codex\config.toml'; $hooksPath = Join-Path $root '.codex\hooks.json'; $script = Join-Path $root '.codex\atoll-hook.ps1'
    $name = 'ATOLL_KEY_' + ($id -replace '[^A-Za-z0-9]', '').Substring(0, 8).ToUpper()
    $data = Read-Settings $hooksPath
    $text = if (Test-Path -LiteralPath $path) { [IO.File]::ReadAllText($path) } else { '' }
    if ($text -match '(?m)^\s*mcp_servers(\.\S+)?\s*=') {
        throw "$path lists its servers in a way that Atoll cannot add to safely. Nothing was changed. Use `"Do it by hand`"."
    }
    $before = if ($text -match 'bearer_token_env_var\s*=\s*"(ATOLL_KEY_\w+)"') { $Matches[1] } else { '' }
    $kept = New-Object Collections.ArrayList; $ours = $false
    foreach ($line in ($text -split "\r?\n")) {
        if ($line -match '^\s*\[') { $ours = $line -match '^\s*\[\s*mcp_servers\s*\.\s*"?atoll"?\s*(\.[^\]]*)?\]' }
        if (-not $ours) { [void]$kept.Add($line) }
    }
    $rest = ($kept -join "`n").TrimEnd()
    if ($rest) { $rest += "`n`n" }
    $text = $rest + "[mcp_servers.atoll]`nurl = `"$Site/mcp`"`nbearer_token_env_var = `"$name`"`n"
    $new = [ordered]@{}
    foreach ($event in 'SessionStart', 'UserPromptSubmit', 'PostToolUse', 'Stop', 'SessionEnd') {
        $new[$event] = [pscustomobject][ordered]@{ type = 'command'; timeout = 10
            command = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$script`" $event" }
    }
    Set-Hooks $data $hooksPath 'atoll-hook\.ps1|codex_hook\.py' $new
    Stop-Sharing $root @('.codex/config.toml', '.codex/config.toml.before-atoll*', '.codex/hooks.json', '.codex/hooks.json.before-atoll*', '.codex/atoll-hook.ps1*')

    # Codex reads the key from Windows, so no file in the project holds it.
    [Environment]::SetEnvironmentVariable($name, $Token, $SaveFor)
    [Environment]::SetEnvironmentVariable($name, $Token, 'Process')
    if ($before -and $before -ne $name) { [Environment]::SetEnvironmentVariable($before, $null, $SaveFor) }
    Save-File $script ("# Tells Atoll that Codex did something: the kind of event only, never a prompt or a file. Silent when Atoll is off.`n" +
        "param([string]`$Kind)`ntry {`n    `$answer = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Method Post -Uri '$Site/hook' ```n" +
        "        -Headers @{ Authorization = `"Bearer `$env:$name`" } -Body ('{`"hook_event_name`":`"' + `$Kind + '`"}')).Content`n" +
        "    if (`$answer -ne '{}') { `$answer }`n} catch {}`nexit 0`n")
    Save-File $path $text
    Save-File $hooksPath (Format-Settings $data)
}

function Connect-Antigravity([string]$root) {
    $file = '.agents/mcp_config.json'; $path = Join-Path $root '.agents\mcp_config.json'
    Refuse-Shared $root $file
    $data = Read-Settings $path
    (Get-Part $data 'mcpServers' $path) | Add-Member -NotePropertyName 'atoll' -Force -NotePropertyValue ([pscustomobject][ordered]@{
        serverUrl = "$Site/mcp"; headers = [pscustomobject]@{ Authorization = "Bearer $Token" } })
    Stop-Sharing $root @($file, "$file.before-atoll*")
    Save-File $path (Format-Settings $data)
}

function Wait-ForTool([string]$root, [string[]]$steps) {
    Say ''
    Say 'The settings are saved. Now, in this order:' White
    $n = 0
    foreach ($step in $steps) { $n++; Say "  $n. $step" }
    Say ''
    Say "Waiting for $app. You can stop waiting with Ctrl+C. The settings stay."
    $until = (Get-Date).AddSeconds($Wait)
    while (-not (Ask-Atoll 60).connected) {
        if ((Get-Date) -ge $until) { return $false }
        Start-Sleep -Seconds 3
    }
    return $true
}

try {
    if (-not $app) { throw 'This line was not copied whole. In Atoll, press Copy and paste it again.' }
    $me = Ask-Atoll $Patience
    $root = Find-Folder
    $heard = $true
    $first = 'Ask it: "Use Atoll to tell me what we decided."'
    if ($Tool -eq 'claude-code') { Connect-Claude $root }
    elseif ($Tool -eq 'codex') {
        Connect-Codex $root $me.id
        $heard = Wait-ForTool $root @("Close Codex if it is open. Then open it in $root", 'If it asks whether you trust this folder, say yes. Codex ignores the settings otherwise.',
            'Type /hooks and trust the ones from Atoll, so your team can see its status.', $first)
    } else {
        Connect-Antigravity $root
        $heard = Wait-ForTool $root @("Close Antigravity if it is open. Then open the folder $root", 'If it asks whether you trust this folder, say yes.', $first)
    }
    Say ''
    if ($heard) {
        Say "Connected. `"$($me.name)`" now works with Atoll, for the team $($me.team)." Green
        Say "It works only in this folder: $root"
        if ($Tool -eq 'claude-code') { Say "Start claude in that folder. If it is open already, close it first. $first" }
    } else {
        Say "Not connected yet. The settings are saved, but $app has not talked to Atoll." Yellow
        Say 'Do the steps above. Atoll''s page shows "Connected" when it works. You do not need to paste the line again.'
    }
} catch {
    Say ''
    Say 'Not connected.' Red
    Say (Hide "$($_.Exception.Message)") White
}
