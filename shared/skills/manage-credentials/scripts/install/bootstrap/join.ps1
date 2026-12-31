# The one-line join on Windows (design credential-one-line-join.md, 4.2). The pasted line downloads this file at one commit of
# the original into the folder .portable-ai-brain\join of the person's own home, compares its SHA-256 and runs it. It holds and
# prints no secret. Pasting the line again continues: every step looks first at what is there. Windows PowerShell 5.1 runs it.
param([string]$Origin, [string]$Commit, [string]$Expect, [string]$Login, [string]$Team, [string]$TeamFingerprint, [string]$Join)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$protocol = '1'  # brain_vault_join.PROTOCOL: how this line's join talks to the installed vault
$work = Join-Path $env:USERPROFILE '.portable-ai-brain\join'
$vault = Join-Path $env:USERPROFILE '.portable-ai-brain\vault\brain-vault.cmd'
$skill = 'shared\skills\manage-credentials'

function Say($text) { Write-Host "`n$text" }
function Stop-Join($text) { Write-Host "`nStopped: $text" -ForegroundColor Red; exit 1 }
function Test-Part($value, $pattern) {
  if ($value -cnotmatch "\A(?:$pattern)\z") { Stop-Join 'part of the line is missing or changed. Copy the whole line again, or ask for a new one.' }
}
function Get-Quiet([scriptblock]$command) {  # a program's output, or '' when it fails; its error text is not an exception
  $before = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
  try { $out = & $command 2>$null; if ($LASTEXITCODE -eq 0) { "$out".Trim() } else { '' } } catch { '' } finally { $ErrorActionPreference = $before }
}
function Update-Path {
  $env:Path = (@([Environment]::GetEnvironmentVariable('Path', 'Machine'), [Environment]::GetEnvironmentVariable('Path', 'User')) | Where-Object { $_ }) -join ';'
}
function Install-Tool($name, $id, $command) {
  if (Get-Command $command -ErrorAction SilentlyContinue) { return }
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Stop-Join "$name is missing and this Windows has no winget. Install $name, then paste the line again." }
  Say "Installing $name. Windows may ask for your permission."
  winget install --id $id -e --source winget --accept-source-agreements --accept-package-agreements | Out-Host
  Update-Path
  if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { Stop-Join "$name was not installed. Close this window, open a new one and paste the line again." }
}

$home_ = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if ($home_.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -and -not $env:BRAIN_JOIN_TEST_STOP) {
  Stop-Join 'open an ordinary PowerShell window, not "Run as administrator", and paste the line there.'
}
$originPattern = 'https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+'
if ($env:BRAIN_JOIN_TEST_ORIGIN) { $originPattern = $env:BRAIN_JOIN_TEST_ORIGIN }
Test-Part $Origin $originPattern; Test-Part $Commit '[0-9a-f]{40}'; Test-Part $Expect '[0-9]+\.[0-9]+\.[0-9]+:[0-9a-f]{64}'
Test-Part $Login '[A-Za-z0-9-]{1,39}'; Test-Part $Team 'https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+'
Test-Part $TeamFingerprint '[0-9a-f]{64}'; Test-Part $Join '[0-9a-f]{16}'

Install-Tool 'Git' 'Git.Git' 'git'
Install-Tool 'the GitHub tool' 'GitHub.cli' 'gh'

if (-not $env:BRAIN_JOIN_TEST_STOP) {
  $who = Get-Quiet { gh api user --jq .login }
  if ($who -and $who -ne $Login) {
    [void](Get-Quiet { gh auth switch --hostname github.com --user $Login })
    $who = Get-Quiet { gh api user --jq .login }
    if ($who -ne $Login) { Say "GitHub here is signed in as $who; this line is for $Login. Sign in as $Login now."; $who = '' }
  }
  if (-not $who) {
    Say "Sign in to GitHub as ${Login}: copy the code below, press Enter, and approve in your browser."
    gh auth login --web --hostname github.com --git-protocol https --skip-ssh-key
    $who = Get-Quiet { gh api user --jq .login }
    if (-not $who) { Stop-Join 'the GitHub sign-in was not finished. Paste the line again.' }
    if ($who -ne $Login) { Stop-Join "you signed in as $who; this line is for $Login. Paste the line again and sign in as $Login." }
  }
  [void](Get-Quiet { gh auth setup-git --hostname github.com })
  if (-not (Get-Quiet { git config --global user.name })) { git config --global user.name $who; Say "Your name for Git is set to $who." }
  if (-not (Get-Quiet { git config --global user.email })) {
    $number = Get-Quiet { gh api user --jq .id }
    git config --global user.email ("$number+$who" + '@' + 'users.noreply.github.com'); Say "Your address for Git is set to GitHub's private one."
  }
}

# an install that stopped half-way is finished by the same command: its journal has no "finished" yet
$journal = Join-Path $env:USERPROFILE '.portable-ai-brain\vault\migration.json'
$halfway = (Test-Path $journal) -and -not (Select-String -Quiet -SimpleMatch '"finished"' $journal)
if ($halfway -or -not (Test-Path $vault)) {
  Say 'Installing the vault. This takes a few minutes.'
  $checkout = Join-Path $work 'checkout'; $unpacked = Join-Path $work 'python'
  foreach ($old in $checkout, $unpacked) { if (Test-Path $old) { Remove-Item -Recurse -Force $old } }
  git clone -q $Origin $checkout
  if ($LASTEXITCODE -ne 0) { Stop-Join 'the vault could not be fetched. Check your internet, then paste the line again.' }
  [void](Get-Quiet { git -C $checkout checkout -q --detach $Commit })
  if ((Get-Quiet { git -C $checkout rev-parse HEAD }) -ne $Commit) { Stop-Join 'this line names a version that is no longer there. Ask for a new line.' }
  $pin = (Get-Content -Raw (Join-Path $checkout "$skill\scripts\install\python-pins.json") | ConvertFrom-Json).windows.AMD64
  $archive = Join-Path $work 'python.tar.gz'
  try { [Net.ServicePointManager]::SecurityProtocol = 'Tls12'; Invoke-WebRequest -UseBasicParsing $pin.url -OutFile $archive }
  catch { Stop-Join 'a download did not arrive. Check your internet, then paste the line again.' }
  if ((Get-FileHash -Algorithm SHA256 $archive).Hash -ne $pin.sha256) { Stop-Join 'a download was not the expected file. Paste the line again; if it stays, ask for a new line.' }
  & "$env:SystemRoot\System32\tar.exe" -xf $archive -C $work
  if ($LASTEXITCODE -ne 0) { Stop-Join 'the download could not be unpacked. Paste the line again.' }
  Push-Location $checkout
  $null | & "$unpacked\python.exe" -B "$skill\scripts\install\first.py" --fresh --origin $Origin --commit $Commit --expect $Expect
  $code = $LASTEXITCODE; Pop-Location
  if ($code -ne 0) { Stop-Join 'the vault was not installed. The lines above say why. Paste the line again, or send them to the person who invited you.' }
}
if ((Get-Quiet { & $vault join --protocol }) -ne $protocol) {
  Stop-Join 'your vault is a different version from this line. Click the vault icon, Check for updates, Install now; then paste the line again. If it stays, ask for a new line.'
}
Set-Location $env:USERPROFILE
Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
if ($env:BRAIN_JOIN_TEST_STOP) { Write-Host "ready to join as $Login"; exit 0 }
& $vault join --login $Login --team $Team --team-fingerprint $TeamFingerprint --join $Join --one-line
exit $LASTEXITCODE
