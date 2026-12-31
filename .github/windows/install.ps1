# A new person's install on Windows with no brain and no vault (first.py --fresh). Run from the repository in Windows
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

Step 'the temporary checkout and the pinned Python, in a folder of the person'
New-Item -ItemType Directory -Force $private | Out-Null
$checkout = Join-Path $private 'checkout'
git clone -q $url $checkout; Check 'the checkout'
git -C $checkout checkout -q --detach $commit; Check 'the commit'
$pin = (Get-Content -Raw (Join-Path $checkout "$skill/scripts/install/python-pins.json") | ConvertFrom-Json).windows.AMD64
$archive = Join-Path $private 'python.tar.gz'
$ProgressPreference = 'SilentlyContinue'
Invoke-WebRequest -UseBasicParsing $pin.url -OutFile $archive
if ((Get-FileHash -Algorithm SHA256 $archive).Hash -ne $pin.sha256) { throw 'FAILED: the Python download is not the pinned one' }
& "$env:SystemRoot\System32\tar.exe" -xf $archive -C $private; Check 'unpacking Python'
$python = Join-Path $private 'python\python.exe'
& $python -I -B -c "import sys, tkinter; print(sys.version, tkinter.TkVersion)"; Check 'the pinned Python'

Step 'install'
$ledger = Get-Content -Raw (Join-Path $checkout "$skill/VERSION-LEDGER.json") | ConvertFrom-Json
Push-Location $checkout
$null | & $python -B "$skill/scripts/install/first.py" --fresh --origin $url --commit $commit --expect "$($ledger.version):$($ledger.fingerprint)"
$code = $LASTEXITCODE; Pop-Location
if ($code -ne 0) { throw "FAILED: the install ended with $code" }

Step 'the installed vault, without the checkout and the Python it came from'
Start-Sleep 6
Remove-Item -Recurse -Force $private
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
