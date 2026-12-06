# Install auto-start for the Vault tray agent (no console window), from the installed copy only
# (credential skill Stage 4, decision 7): a current-user Startup-folder shortcut (no admin) and, when
# permitted, a Scheduled Task AtLogOn, both running
#
#   <Root>\python\<version>\pythonw.exe -I -B <Root>\start.py tray      working folder <Root>
#
# The working folder is the installed root, never the brain checkout, so a git.exe planted in a
# folder others can write is never found first. Windows only: the Mac keeps its LaunchAgent
# (decision 6).
#
#   powershell -NoProfile -File install_vault_agent_login.ps1 [-PythonExe <pythonw.exe>] [-Root <root>]
#
#   -Root        the installed root; default %USERPROFILE%\.portable-ai-brain\vault (install\layout.py)
#   -PythonExe   the pythonw.exe of the version to start, inside <Root>\python\; default the Python
#                that current.json's version names in its MANIFEST.json
#   -Print       write nothing: print the target, arguments and working folder as JSON
#   -Uninstall   remove the Startup shortcut and the logon task
#
# install\switch.py runs it with -PythonExe and -Root at every switch and rollback; install\first.py
# runs it once after the first install.

param(
    [string]$PythonExe = "",
    [string]$Root = "",
    [switch]$Print,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$taskName = "PortableAIBrainVaultAgent"

if ($env:OS -ne "Windows_NT") {
    throw "install_vault_agent_login.ps1 is for Windows only (Stage 4 decision 6); the Mac keeps its LaunchAgent."
}

$startup = [Environment]::GetFolderPath("Startup")
$shortcutPath = ""
if ($startup) {
    $shortcutPath = Join-Path $startup "PortableAIBrainVaultAgent.lnk"
} elseif (-not $Print) {
    throw "The Startup folder of this login cannot be found. Repair: run this from a normal sign-in."
}

if ($Uninstall) {
    if ($Print) {
        [ordered]@{ remove_shortcut = $shortcutPath; remove_task = $taskName } | ConvertTo-Json -Compress
        exit 0
    }
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $shortcutPath) {
        Remove-Item -LiteralPath $shortcutPath -Force
    }
    Write-Host "Removed Startup shortcut and logon task (if they existed)."
    exit 0
}

function Get-FullPath([string]$Path, [string]$What) {
    if (-not $Path -or -not [IO.Path]::IsPathRooted($Path) -or $Path.StartsWith("\\")) {
        throw "$What is not an absolute local path: '$Path'. Repair: pass the full path."
    }
    return [IO.Path]::GetFullPath($Path).TrimEnd("\")
}

# The installed root (install\layout.py root(): USERPROFILE, then .portable-ai-brain\vault).
if (-not $Root) {
    if (-not $env:USERPROFILE) {
        throw "USERPROFILE is not set. Repair: start from a normal sign-in, or pass -Root."
    }
    $Root = Join-Path $env:USERPROFILE ".portable-ai-brain\vault"
}
$Root = Get-FullPath $Root "-Root"
if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    throw "No installed copy at $Root. Repair: run scripts\install\first.py from the brain folder first."
}
$start = Join-Path $Root "start.py"
if (-not (Test-Path -LiteralPath $start -PathType Leaf)) {
    throw "$start is missing. Repair: run start.py status from the installed Python, or first.py again."
}

# The Python of the current version, when none is given: current.json -> MANIFEST.json -> python.name.
if (-not $PythonExe) {
    $currentFile = Join-Path $Root "current.json"
    if (-not (Test-Path -LiteralPath $currentFile -PathType Leaf)) {
        throw "$currentFile is missing, so no version is current. Repair: pass -PythonExe, or run first.py."
    }
    $current = (Get-Content -LiteralPath $currentFile -Raw -Encoding UTF8 | ConvertFrom-Json).current
    if (-not $current -or $current -match '[\\/]|\.\.') {
        throw "$currentFile names no usable current version. Repair: run start.py status."
    }
    $manifestFile = Join-Path $Root "versions\$current\MANIFEST.json"
    if (-not (Test-Path -LiteralPath $manifestFile -PathType Leaf)) {
        throw "$manifestFile is missing. Repair: go back to the previous copy, or install the version again."
    }
    $pythonName = (Get-Content -LiteralPath $manifestFile -Raw -Encoding UTF8 | ConvertFrom-Json).python.name
    if (-not $pythonName -or $pythonName -match '[\\/]|\.\.') {
        throw "$manifestFile names no Python folder. Repair: install the version again."
    }
    $PythonExe = Join-Path $Root "python\$pythonName\pythonw.exe"
}
$PythonExe = Get-FullPath $PythonExe "-PythonExe"
$pythonHome = (Join-Path $Root "python") + "\"
if (-not $PythonExe.StartsWith($pythonHome, [StringComparison]::OrdinalIgnoreCase)) {
    throw "-PythonExe $PythonExe is not inside $pythonHome; the tray starts only from the installed copy's Python."
}
if ((Split-Path -Leaf $PythonExe) -ne "pythonw.exe") {
    throw "-PythonExe $PythonExe is not a pythonw.exe; the tray starts without a console window."
}
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw "$PythonExe is missing. Repair: install the version again."
}

$arguments = "-I -B `"$start`" tray"

if ($Print) {
    [ordered]@{
        target            = $PythonExe
        arguments         = $arguments
        working_directory = $Root
        shortcut          = $shortcutPath
        task              = $taskName
    } | ConvertTo-Json -Compress
    exit 0
}

$wsh = New-Object -ComObject WScript.Shell
$shortcut = $wsh.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $PythonExe
$shortcut.Arguments = $arguments
$shortcut.WorkingDirectory = $Root
$shortcut.WindowStyle = 7
$shortcut.Description = "Portable AI Brain Vault tray agent"
$shortcut.Save()
Write-Host "Created Startup shortcut: $shortcutPath"

try {
    $action = New-ScheduledTaskAction `
        -Execute $PythonExe `
        -Argument $arguments `
        -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Host "Also registered logon task '$taskName'."
} catch {
    Write-Host "Scheduled Task not registered (permission denied is OK)."
    Write-Host "Startup-folder shortcut alone will start the tray after login."
}

Write-Host ""
Write-Host "After reboot/login: tray starts, asks to unlock, grey=locked / red=unlocked."
Write-Host "Start now without reboot:"
Write-Host "  cd `"$Root`""
Write-Host "  & `"$PythonExe`" $arguments"
