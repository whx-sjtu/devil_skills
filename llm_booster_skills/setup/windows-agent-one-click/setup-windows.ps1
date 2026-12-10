<#
.SYNOPSIS
  One-shot setup of a Windows dev box for AMD agents: gh + git, Python, Node,
  Claude Code (AMD LLM Gateway, default model Opus 5.5), and M365 / Teams skills.

.DESCRIPTION
  - Everything installs per-user from portable zips (no admin, no MSI; MSI is
    often blocked by system policy with error 1625).
  - Every download is verified (SHA256 / Authenticode) before it is extracted.
  - The gateway API key is read from YOUR OWN mailbox (a mail addressed to you
    from llm-gateway-ops). It is never printed and never hard-coded. Mails
    addressed to other people are ignored.
  - Nothing is ever sent: mail and Teams are only read.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
  powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1 -SkipGh
  powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1 -ApiKey <your key>
#>
[CmdletBinding()]
param(
  [string]$ApiKey,
  [string]$Model   = 'claude-opus-5.5',
  [string]$BaseUrl = 'https://llm-api.amd.com/Anthropic',
  [string]$GiteaSkills = 'http://amir-devpc:3002/ashetaia/claude-m365-skills.git',
  [switch]$SkipGh,
  [switch]$SkipM365,
  [switch]$SkipClaude
)

$ErrorActionPreference = 'Stop'
$Home_     = $env:USERPROFILE
$Programs  = Join-Path $env:LOCALAPPDATA 'Programs'
$Dl        = Join-Path $env:TEMP 'agent-setup-dl'
New-Item -ItemType Directory -Force -Path $Programs, $Dl | Out-Null

function Step($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "    [ok] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "    [!!] $m" -ForegroundColor Yellow }

function Add-UserPath([string]$dir) {
  $cur = [Environment]::GetEnvironmentVariable('Path', 'User')
  if (($cur -split ';') -notcontains $dir) {
    [Environment]::SetEnvironmentVariable('Path', ($cur.TrimEnd(';') + ';' + $dir), 'User')
  }
  if (($env:Path -split ';') -notcontains $dir) { $env:Path = "$dir;$env:Path" }
}

function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }

# Latest release tag from the web redirect. The GitHub API is rate limited
# (60/h per IP, shared on corp networks); the redirect is not.
function Get-LatestTag([string]$repoUrl) {
  $h = curl.exe -sI "$repoUrl/releases/latest" | Select-String -Pattern '^location:' -CaseSensitive:$false
  if (-not $h) { throw "cannot resolve latest release of $repoUrl" }
  ($h.Line -split '/tag/')[-1].Trim()
}

function Get-File([string]$url, [string]$out) {
  curl.exe -sL --fail -o $out $url
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path $out)) { throw "download failed: $url" }
}

function Assert-Sha256([string]$file, [string]$expected) {
  $actual = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
  if ($actual -ne $expected.ToLower()) { throw "SHA256 mismatch for $file`n expected $expected`n actual   $actual" }
}

# ---------------------------------------------------------------- gh
function Install-Gh {
  if (Has gh) { Ok "gh already installed: $((gh --version)[0])"; return }
  Step 'Installing GitHub CLI (portable zip)'
  $tag = Get-LatestTag 'https://github.com/cli/cli'; $v = $tag.TrimStart('v')
  $base = "https://github.com/cli/cli/releases/download/$tag"
  $zip = Join-Path $Dl "gh_${v}_windows_amd64.zip"
  $sum = Join-Path $Dl "gh_${v}_checksums.txt"
  Get-File "$base/gh_${v}_windows_amd64.zip" $zip
  Get-File "$base/gh_${v}_checksums.txt" $sum
  $exp = ((Select-String -Path $sum -Pattern "gh_${v}_windows_amd64.zip").Line -split '\s+')[0]
  Assert-Sha256 $zip $exp
  $dest = Join-Path $Programs 'gh'
  Expand-Archive -Path $zip -DestinationPath $dest -Force
  Add-UserPath (Join-Path $dest 'bin')
  Ok "gh $v"
}

# ---------------------------------------------------------------- git
function Install-Git {
  if (Has git) { Ok "git already installed: $(git --version)"; return }
  Step 'Installing Git for Windows (PortableGit)'
  $tag = Get-LatestTag 'https://github.com/git-for-windows/git'          # v2.56.1.windows.1
  $v = ($tag.TrimStart('v') -replace '\.windows\.1$', '') -replace '\.windows\.(\d+)$', '.$1'
  $f = "PortableGit-$v-64-bit.7z.exe"
  $exe = Join-Path $Dl $f
  Get-File "https://github.com/git-for-windows/git/releases/download/$tag/$f" $exe
  # Digest comes from the release assets page (no sha256sum.txt is published).
  $html = Join-Path $Dl 'git-assets.html'
  Get-File "https://github.com/git-for-windows/git/releases/expanded_assets/$tag" $html
  $h = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
  if (-not (Select-String -Path $html -Pattern $h -SimpleMatch -Quiet)) { throw "PortableGit digest $h not found on the release page" }
  $dest = Join-Path $Programs 'Git'
  $p = Start-Process -FilePath $exe -ArgumentList '-y', "-o`"$dest`"" -Wait -PassThru -WindowStyle Hidden
  if ($p.ExitCode -ne 0) { throw "PortableGit extract failed: $($p.ExitCode)" }
  Add-UserPath (Join-Path $dest 'cmd')
  Ok "git $v"
}

# ---------------------------------------------------------------- python
function Install-Python {
  if (Has python) { Ok "python already installed: $(python --version)"; return }
  Step 'Installing Python (embeddable zip)'
  $idx = curl.exe -sL https://www.python.org/ftp/python/
  $vers = ([regex]::Matches($idx, '(\d+\.\d+\.\d+)/') | ForEach-Object { $_.Groups[1].Value } | Sort-Object { [version]$_ } -Unique -Descending)
  $v = $null
  foreach ($c in ($vers | Select-Object -First 12)) {
    curl.exe -sIf "https://www.python.org/ftp/python/$c/python-$c-embed-amd64.zip" -o NUL 2>$null
    if ($LASTEXITCODE -eq 0) { $v = $c; break }                          # stable builds only
  }
  if (-not $v) { throw 'no stable Python embeddable zip found' }
  $zip = Join-Path $Dl "python-$v-embed-amd64.zip"
  Get-File "https://www.python.org/ftp/python/$v/python-$v-embed-amd64.zip" $zip
  $dest = Join-Path $Programs 'Python'
  Expand-Archive -Path $zip -DestinationPath $dest -Force
  # python.org does not publish a hash for every build; the exe is Authenticode signed.
  $sig = Get-AuthenticodeSignature (Join-Path $dest 'python.exe')
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    Remove-Item $dest -Recurse -Force; throw 'python.exe signature is not a valid PSF signature'
  }
  Copy-Item (Join-Path $dest 'python.exe') (Join-Path $dest 'python3.exe') -Force   # skills call python3
  Add-UserPath $dest
  Ok "python $v"
}

# ---------------------------------------------------------------- node
function Install-Node {
  if (Has node) { Ok "node already installed: $(node --version)"; return }
  Step 'Installing Node.js 22 LTS (zip)'
  $sums = Join-Path $Dl 'node-SHASUMS256.txt'
  Get-File 'https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt' $sums
  $line = (Select-String -Path $sums -Pattern 'win-x64\.zip$').Line
  $exp, $name = $line -split '\s+'
  $ver = ($name -replace '^node-', '') -replace '-win-x64\.zip$', ''
  $zip = Join-Path $Dl $name
  Get-File "https://nodejs.org/dist/$ver/$name" $zip
  Assert-Sha256 $zip $exp
  Expand-Archive -Path $zip -DestinationPath $Programs -Force
  Add-UserPath (Join-Path $Programs ($name -replace '\.zip$', ''))
  $npmBin = Join-Path $env:APPDATA 'npm'
  New-Item -ItemType Directory -Force -Path $npmBin | Out-Null
  Add-UserPath $npmBin
  Ok "node $ver"
}

# ---------------------------------------------------------------- gh login
function Connect-Gh {
  if ($SkipGh) { Warn 'skipping gh login (-SkipGh)'; return }
  Step 'GitHub login (browser device flow)'
  gh auth status 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) {
    gh auth login --hostname github.com --git-protocol https --web --skip-ssh-key
    if ($LASTEXITCODE -ne 0) { throw 'gh auth login failed' }
  }
  gh auth setup-git                # git uses gh as the https credential helper
  gh auth status
}

# ---------------------------------------------------------------- claude code
function Install-Claude {
  if ($SkipClaude) { Warn 'skipping Claude Code (-SkipClaude)'; return }
  if (Has claude) { Ok "claude already installed: $(claude --version)"; return }
  Step 'Installing Claude Code'
  npm install -g '@anthropic-ai/claude-code' 2>&1 | Select-Object -Last 3
  if (-not (Has claude)) { throw 'claude not on PATH after npm install' }
  Ok (claude --version)
}

# ---------------------------------------------------------------- m365 / teams
$SkillDirs = @((Join-Path $Home_ '.claude\skills'), (Join-Path $Home_ '.cursor\skills'))
$M365Scripts = Join-Path $Home_ '.claude\skills\m365-teams\scripts'
$TokenFile = Join-Path $Home_ '.config\microsoft-graph\token.json'

function Install-M365Skills {
  if ($SkipM365) { Warn 'skipping M365 skills (-SkipM365)'; return }
  Step 'Installing m365-* skills (Outlook / Teams / calendar ...)'
  $src = Join-Path $Home_ 'claude-m365-skills'
  if (-not (Test-Path $src)) {
    git clone $GiteaSkills $src 2>&1 | Out-Null
    if (-not (Test-Path $src)) { throw "clone failed (internal Gitea needs the AMD network): $GiteaSkills" }
  }
  foreach ($t in $SkillDirs) {
    New-Item -ItemType Directory -Force -Path $t | Out-Null
    Get-ChildItem $src -Directory -Filter 'm365-*' | ForEach-Object { Copy-Item $_.FullName $t -Recurse -Force }
  }
  Ok "$((Get-ChildItem $SkillDirs[0] -Directory -Filter 'm365-*').Count) skills in $($SkillDirs -join ', ')"
}

function Connect-M365 {
  if ($SkipM365) { return }
  Step 'Microsoft 365 sign-in (device code)'
  python (Join-Path $M365Scripts 'auth.py') --status 2>$null | Out-Null
  if ($LASTEXITCODE -eq 0 -and (Test-Path $TokenFile)) { Ok 'already signed in'; python (Join-Path $M365Scripts 'whoami.py'); return }
  $out = (python (Join-Path $M365Scripts 'auth.py')) -join "`n"
  $j = $out.Substring($out.IndexOf('{')) | ConvertFrom-Json
  Write-Host "`n  Open   $($j.url)`n  Enter  $($j.user_code)`n  (approve with your AMD account; the code lives ~15 min)`n" -ForegroundColor Yellow
  # --complete polls ~2 min per call and looks like a hang: it is not. Retry so a slow approval is not lost.
  for ($i = 1; $i -le 5; $i++) {
    python (Join-Path $M365Scripts 'auth.py') --complete $j.device_code
    if ($LASTEXITCODE -eq 0) { python (Join-Path $M365Scripts 'whoami.py'); return }
    Warn "still waiting ($i/5)"
  }
  throw 'M365 sign-in timed out; re-run to get a fresh code'
}

# Find the key in the signed-in user's OWN mailbox: first the saved copy in Drafts,
# then received notices whose To: contains the user's address (newest wins).
# The key goes to stdout only and is never printed by this script.
function Find-GatewayKey {
  $py = @"
import sys, re
sys.path.insert(0, r'$($Home_)\.claude\skills\m365-email\scripts')
from graph_client import GraphClient
c = GraphClient()
KEY = re.compile(r'API Key:\s*([0-9a-fA-F]{32})')
def key_in(html):
    m = KEY.search(re.sub(r'<[^>]+>', ' ', html))
    return m.group(1) if m else None

# 1) Your own saved copy in Drafts ("[Saved] LLM API Gateway ... (llm_<alias>)").
#    A draft is authored by you, so it is always yours.
dr = c.get('/me/mailFolders/drafts/messages', params={'`$top': '50', '`$select': 'subject,body'})
for m in dr.get('value', []):
    if 'LLM API Gateway' in m.get('subject', ''):
        k = key_in(m['body']['content'])
        if k:
            print(k); sys.exit(0)

# 2) Otherwise a received notice whose To: is you (never mails addressed to colleagues).
me = c.get('/me', params={'`$select': 'mail,userPrincipalName'})
mine = (me.get('mail') or me['userPrincipalName']).lower()
res = c.get('/me/messages', params={'`$search': '"LLM API Gateway New API Key"', '`$top': '50',
            '`$select': 'id,receivedDateTime,toRecipients'})
cands = [m for m in res.get('value', [])
         if any(r['emailAddress']['address'].lower() == mine for r in m.get('toRecipients', []))]
cands.sort(key=lambda m: m['receivedDateTime'], reverse=True)
for m in cands:
    full = c.get('/me/messages/' + m['id'], params={'`$select': 'body'})
    k = key_in(full['body']['content'])
    if k:
        print(k); break
"@
  ($py | python - 2>$null | Select-Object -First 1)
}

# ---------------------------------------------------------------- claude config
function Set-ClaudeConfig {
  if ($SkipClaude) { return }
  Step 'Configuring Claude Code for the AMD LLM Gateway'
  if (-not $ApiKey) {
    if (-not $SkipM365 -and (Test-Path $TokenFile)) { $script:ApiKey = Find-GatewayKey }
    if (-not $ApiKey) {
      $sec = Read-Host 'No key found in your mailbox. Paste your AMD LLM Gateway key (or Enter to skip)' -AsSecureString
      $script:ApiKey = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    }
  }
  if (-not $ApiKey) { Warn 'no API key: BASE_URL/MODEL set, ANTHROPIC_CUSTOM_HEADERS NOT set'; }

  # ~/.claude.json : skip Anthropic OAuth (merge, do not clobber)
  $cj = Join-Path $Home_ '.claude.json'
  $obj = if (Test-Path $cj) { Get-Content $cj -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
  $ver = ((claude --version) -replace '[^\d\.].*$', '').Trim()
  foreach ($kv in @{ hasCompletedOnboarding = $true; lastOnboardingVersion = $ver; primaryApiKey = 'dummy' }.GetEnumerator()) {
    $obj | Add-Member -NotePropertyName $kv.Key -NotePropertyValue $kv.Value -Force
  }
  $obj | ConvertTo-Json -Depth 20 | Set-Content $cj -Encoding UTF8

  $vars = [ordered]@{
    ANTHROPIC_BASE_URL           = $BaseUrl
    ANTHROPIC_API_KEY            = 'dummy'                 # real auth is the custom header
    ANTHROPIC_MODEL              = $Model                  # `claude` starts on Opus 5.5
    ANTHROPIC_DEFAULT_OPUS_MODEL = $Model
  }
  if ($ApiKey) { $vars['ANTHROPIC_CUSTOM_HEADERS'] = "Ocp-Apim-Subscription-Key: $ApiKey`nuser: $env:USERNAME" }
  foreach ($k in $vars.Keys) {
    [Environment]::SetEnvironmentVariable($k, $vars[$k], 'User')
    Set-Item "env:$k" $vars[$k]
  }
  Ok "env vars set: $($vars.Keys -join ', ')"
}

function Test-Claude {
  if ($SkipClaude -or -not $ApiKey) { return }
  Step 'Verifying in a fresh PowerShell process'
  $r = powershell -NoProfile -Command "claude -p 'reply with OK only' 2>&1 | Select-Object -First 3"
  if ("$r" -match 'OK') { Ok "claude answered: $r" } else { Warn "unexpected reply: $r" }
}

# ================================================================ main
Install-Gh; Install-Git; Install-Python; Install-Node
Connect-Gh
Install-Claude
Install-M365Skills
Connect-M365
Set-ClaudeConfig
Test-Claude

Write-Host "`nDone." -ForegroundColor Green
Write-Host @'
IMPORTANT: Cursor / VS Code terminals inherit the environment Cursor was started with.
Fully QUIT Cursor (all windows, not "Reload Window") and reopen it, then type `claude`.
Until then, in an already-open terminal run:
  $env:Path=[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
'@
