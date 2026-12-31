# A new person's install on Windows with no brain and no vault, by the one pasted line. Run from the repository in Windows
# PowerShell 5.1, as a person has it. It holds no secret and joins no team. See .github/mac/README.md.
$ErrorActionPreference = 'Stop'
function Step($text) { Write-Host "`n== $text" }
function Check($text) { if ($LASTEXITCODE -ne 0) { throw "FAILED: $text (exit $LASTEXITCODE)" } }
$skill = 'shared/skills/manage-credentials'
$private = Join-Path $env:USERPROFILE '.portable-ai-brain\join'
$root = Join-Path $env:USERPROFILE '.portable-ai-brain\vault'
$origin = Join-Path $env:USERPROFILE 'rehearsal-origin.git'
$url = 'file:///' + $origin.Replace('\', '/')

Step 'a throwaway original, published to again after the commit that is installed'
git config --global user.name 'Rehearsal Person'; git config --global user.email 'rehearsal@example.com'
$commit = git rev-parse HEAD
git clone -q --bare . $origin; Check 'the bare copy'
$later = git -C $origin commit-tree "$commit^{tree}" -p $commit -m later; Check 'the later commit'
git -C $origin update-ref refs/heads/main $later; Check 'main'

Step 'the one line, as the page writes it, pasted twice'
$served = Join-Path $env:RUNNER_TEMP 'served'; New-Item -ItemType Directory -Force $served | Out-Null
$line = python .github/mac/line.py windows $url $commit 8765 $served; Check 'the line'
$server = Start-Process python -ArgumentList '-m', 'http.server', '8765', '--bind', '127.0.0.1', '--directory', $served -PassThru -WindowStyle Hidden
Start-Sleep 3
$env:BRAIN_JOIN_TEST_ORIGIN = 'file:///.*'; $env:BRAIN_JOIN_TEST_STOP = '1'
$ledger = Get-Content -Raw "$skill/VERSION-LEDGER.json" | ConvertFrom-Json
# the line reaches PowerShell as text someone pasted: encoded, since quotes do not survive a command line argument
$pasted = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($line))
foreach ($turn in 'first', 'second') {
  $said = powershell -NoProfile -EncodedCommand $pasted | Out-String
  Write-Host $said
  if ($said -notmatch 'ready to join as rehearsal-person') { throw "FAILED: the $turn paste did not get to the join" }
}
if ($said -match 'Installing the vault') { throw 'FAILED: the second paste installed again' }
Add-Content (Join-Path $served 'join.ps1') '# changed'
$said = powershell -NoProfile -EncodedCommand $pasted | Out-String
if ($said -match 'ready to join') { throw 'FAILED: a changed starter script ran' }
Stop-Process -Id $server.Id
if (Test-Path $private) { Remove-Item -Recurse -Force $private }

Step 'the installed vault, without the checkout and the Python it came from'
Start-Sleep 6
if (-not (Get-ChildItem "$root\versions" -Directory | Where-Object { $_.Name -like "*$($commit.Substring(0, 12))" })) { throw 'FAILED: another commit was installed' }
$version = & "$root\brain-vault.cmd" version; Check 'brain-vault version'
Write-Host $version
if ("$version" -notmatch [regex]::Escape($ledger.version)) { throw 'FAILED: another version runs' }
$ErrorActionPreference = 'Continue'  # its last items need a store and a team
$items = & "$root\brain-vault.cmd" check 2>&1 | ForEach-Object { "$_" }
$items | Write-Host
if (-not ($items -match '^Packages the connectors need: yes')) { throw 'FAILED: the connectors have no packages' }
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'start\.py' } | ForEach-Object { Write-Host $_.Name $_.CommandLine }
Write-Host 'done'
exit 0
