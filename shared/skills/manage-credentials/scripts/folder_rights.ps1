# Folder rights for the code folder and the Python folder on Windows.
#
# Only the person's own account, SYSTEM and Administrators may change these folders; every other
# account may read them. A folder made directly under C:\ (for example C:\dev or C:\Python313)
# lets every signed-in account change it, and some agent sandboxes add a write entry of their own
# on each folder they work in. The Vault Agent runs code from these folders with the person's
# secrets, so anyone who can change that code can reach the secrets.
#
# With no switch the script only lists what it would change. -Apply changes it, and needs
# PowerShell opened with "Run as administrator". Run it with Windows PowerShell 5.1:
#
#   cd <brain root>   (the folder holding CONTRACT.md)
#   powershell -NoProfile -ExecutionPolicy Bypass -File shared\skills\manage-credentials\scripts\folder_rights.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File shared\skills\manage-credentials\scripts\folder_rights.ps1 -EnsureUsersRead -Apply
#
#   -Root <folder>[,<folder>]  folders to check; default C:\dev and every C:\Python* folder
#   -User <DOMAIN\name>        the account that keeps write rights; default the signed-in person
#   -EnsureUsersRead           also make sure Users (every local account) can read and run
#   -Apply                     make the changes; without it nothing is changed
#   -AllowWithoutAdmin         let -Apply run without administrator rights, for a folder the
#                              person owns (a test folder); C:\dev usually needs administrator
#
# What -Apply does, for each root folder:
#   1. stops the root inheriting rights from the folder above it (the drive), keeping copies of what it inherited
#   2. gives the person, SYSTEM and Administrators full control of the root and everything in it
#      (and Users read and execute, with -EnsureUsersRead)
#   3. on the root and everything in it, takes the write rights out of every entry of any other
#      account and keeps that entry's read rights
# A rule's rights are tested against the write bits only (WriteData, AppendData,
# WriteExtendedAttributes, WriteAttributes, Delete, DeleteSubdirectoriesAndFiles,
# ChangePermissions, TakeOwnership, and the generic write and all bits), so a read and execute
# entry is never touched.
#
# Exit code: 0 nothing left to change; 2 list mode found something to change; 1 failure.

param(
    [string[]]$Root,
    [string]$User,
    [switch]$EnsureUsersRead,
    [switch]$Apply,
    [switch]$AllowWithoutAdmin
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$SidSystem = 'S-1-5-18'
$SidAdministrators = 'S-1-5-32-544'
$SidUsers = 'S-1-5-32-545'
$Synchronize = 0x100000
# The write bits. Nothing else counts as write: read, read attributes, execute and read
# permissions stay with every account that has them.
$WriteMask = [int](0x2 -bor 0x4 -bor 0x10 -bor 0x40 -bor 0x100 -bor 0x10000 -bor 0x40000 -bor 0x80000 -bor 0x10000000 -bor 0x40000000)
$FullControl = [System.Security.AccessControl.FileSystemRights]::FullControl
$ReadAndExecute = [System.Security.AccessControl.FileSystemRights]::ReadAndExecute
$Inherit = [System.Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
$NoPropagation = [System.Security.AccessControl.PropagationFlags]::None
$SidType = [System.Security.Principal.SecurityIdentifier]

function Fail($step, $why) {
    Write-Host "FAILED at step '$step': $why"
    exit 1
}

function Get-Name($sid) {
    try { (New-Object System.Security.Principal.SecurityIdentifier $sid).Translate([System.Security.Principal.NTAccount]).Value }
    catch { $sid }
}

function Get-PersonSid {
    if ($User) {
        return (New-Object System.Security.Principal.NTAccount $User).Translate($SidType).Value
    }
    # The owner of this session's Explorer is the signed-in person, also when this PowerShell runs
    # elevated under another administrator account.
    try {
        $session = (Get-Process -Id $PID).SessionId
        $explorer = Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" |
            Where-Object { $_.SessionId -eq $session } | Select-Object -First 1
        if ($explorer) {
            $owner = Invoke-CimMethod -InputObject $explorer -MethodName GetOwnerSid
            if ($owner.Sid) { return $owner.Sid }
        }
    } catch { }
    return [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
}

function Read-Rights($item) {
    if ($item.PSObject.Methods['GetAccessControl']) { return $item.GetAccessControl('Access') }
    return Get-Acl -LiteralPath $item.FullName
}

function Write-Rights($item, $acl) {
    # Writing only the access part avoids Set-Acl's attempt to rewrite the owner, which fails
    # when the folder belongs to another account.
    if ($item.PSObject.Methods['SetAccessControl']) { $item.SetAccessControl($acl) }
    else { Set-Acl -LiteralPath $item.FullName -AclObject $acl }
}

function Get-Rules($acl) {
    return @($acl.GetAccessRules($true, $true, $SidType))
}

function Get-ForeignWriteRules($acl, $keep) {
    return @(Get-Rules $acl | Where-Object {
        -not $_.IsInherited -and $_.AccessControlType -eq 'Allow' -and
        (([int]$_.FileSystemRights) -band $WriteMask) -ne 0 -and
        ($keep -notcontains $_.IdentityReference.Value) })
}

function Test-Grant($acl, $sid, $rights) {
    $need = [int]$rights
    foreach ($rule in Get-Rules $acl) {
        if ($rule.IdentityReference.Value -eq $sid -and $rule.AccessControlType -eq 'Allow' -and
            (([int]$rule.FileSystemRights) -band $need) -eq $need -and
            ($rule.InheritanceFlags -band $Inherit) -eq $Inherit -and
            -not ($rule.PropagationFlags -band [System.Security.AccessControl.PropagationFlags]::InheritOnly)) {
            return $true
        }
    }
    return $false
}

function Get-Tree($folder) {
    # Every folder and file under $folder, not following junctions or links, so a link to
    # another place is listed but not entered.
    $pending = New-Object System.Collections.Stack
    $pending.Push($folder)
    while ($pending.Count -gt 0) {
        $current = $pending.Pop()
        try { $children = @(Get-ChildItem -LiteralPath $current.FullName -Force -ErrorAction Stop) }
        catch { $script:unreadable++; continue }
        foreach ($child in $children) {
            $child
            if ($child.PSIsContainer -and -not ($child.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                $pending.Push($child)
            }
        }
    }
}

function Expand-Generic([int]$rights) {
    # An entry copied from the drive (when a folder stops inheriting) may hold generic rights
    # (GENERIC_READ, _WRITE, _EXECUTE, _ALL), which FileSystemRights cannot take back. Map each to
    # the file rights it stands for, so the read part of the entry can be kept on its own.
    $out = $rights -band 0x0FFFFFFF
    if ($rights -band 0x80000000) { $out = $out -bor 0x120089 }  # GENERIC_READ: Read
    if ($rights -band 0x40000000) { $out = $out -bor 0x120116 }  # GENERIC_WRITE: Write
    if ($rights -band 0x20000000) { $out = $out -bor 0x1200A0 }  # GENERIC_EXECUTE: ExecuteFile, ReadAttributes
    if ($rights -band 0x10000000) { $out = $out -bor 0x1F01FF }  # GENERIC_ALL: FullControl
    return $out
}

function Repair-Item($item, $keep) {
    # Lists, and with -Apply removes, the write rights other accounts hold on one item.
    try { $acl = Read-Rights $item } catch { $script:unreadable++; return }
    $bad = @(Get-ForeignWriteRules $acl $keep)
    if ($bad.Count -eq 0) { return }
    foreach ($rule in $bad) {
        $script:found++
        "  write entry: {0}  {1}  {2}" -f $item.FullName, (Get-Name $rule.IdentityReference.Value), $rule.FileSystemRights
        if ($Apply) {
            [void]$acl.RemoveAccessRuleSpecific($rule)
            $rest = (Expand-Generic ([int]$rule.FileSystemRights)) -band (-bnot $WriteMask) -band (-bnot $Synchronize)
            if ($rest -ne 0) {
                $reduced = New-Object System.Security.AccessControl.FileSystemAccessRule(
                    $rule.IdentityReference, [System.Security.AccessControl.FileSystemRights]($rest -bor $Synchronize),
                    $rule.InheritanceFlags, $rule.PropagationFlags, 'Allow')
                $acl.AddAccessRule($reduced)
            }
        }
    }
    if ($Apply) {
        try { Write-Rights $item $acl }
        catch { Fail "remove write entries" "$($item.FullName): $($_.Exception.Message)" }
    }
}

# Step 1: who keeps write rights, and which folders.
try { $person = Get-PersonSid } catch { Fail 'find your account' $_.Exception.Message }
$keep = @($person, $SidSystem, $SidAdministrators)

if (-not $Root) {
    $Root = @('C:\dev') + @(Get-ChildItem -LiteralPath 'C:\' -Directory -Filter 'Python*' -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName })
}

if ($Apply -and -not $AllowWithoutAdmin) {
    $principal = New-Object System.Security.Principal.WindowsPrincipal([System.Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $principal.IsInRole([System.Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Fail 'check administrator rights' 'this PowerShell is not running as administrator. Open PowerShell with "Run as administrator" and paste the command again.'
    }
}

"Write rights stay with: {0}, SYSTEM and Administrators." -f (Get-Name $person)
if (-not $Apply) { 'List only: nothing is changed. Add -Apply to make the changes.' }

$script:found = 0
$script:unreadable = 0
foreach ($path in $Root) {
    if (-not (Test-Path -LiteralPath $path)) { "Skipped {0}: it does not exist." -f $path; continue }
    $folder = Get-Item -LiteralPath $path -Force
    if ($folder.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        $target = @($folder.Target)[0]
        if (-not $target) { Fail 'follow the link' "$path is a link whose target could not be read" }
        "{0} points to {1}; checking {1}." -f $path, $target
        $folder = Get-Item -LiteralPath $target -Force
    }
    "Checking {0}" -f $folder.FullName

    # Step 2: the root folder itself.
    try { $acl = Read-Rights $folder } catch { Fail 'read the root folder rights' $_.Exception.Message }
    if (-not $acl.AreAccessRulesProtected) {
        $script:found++
        "  {0} takes its rights from the folder above it (for a folder directly under C:\, that lets every signed-in account change it)." -f $folder.FullName
        if ($Apply) {
            $acl.SetAccessRuleProtection($true, $true)
            try { Write-Rights $folder $acl } catch { Fail 'stop inheriting from the folder above' $_.Exception.Message }
            $acl = Read-Rights $folder
        }
    }
    $grants = @(@{ Sid = $person; Rights = $FullControl }, @{ Sid = $SidSystem; Rights = $FullControl },
                @{ Sid = $SidAdministrators; Rights = $FullControl })
    if ($EnsureUsersRead) { $grants += @{ Sid = $SidUsers; Rights = $ReadAndExecute } }
    $changed = $false
    foreach ($grant in $grants) {
        if (Test-Grant $acl $grant.Sid $grant.Rights) { continue }
        $script:found++
        "  missing on the root: {0} {1}, for everything inside" -f (Get-Name $grant.Sid), $grant.Rights
        if ($Apply) {
            $identity = New-Object System.Security.Principal.SecurityIdentifier $grant.Sid
            $acl.AddAccessRule((New-Object System.Security.AccessControl.FileSystemAccessRule(
                $identity, $grant.Rights, $Inherit, $NoPropagation, 'Allow')))
            $changed = $true
        }
    }
    if ($changed) {
        try { Write-Rights $folder $acl } catch { Fail 'give the root its rights' $_.Exception.Message }
    }

    # Step 3: write entries of other accounts on the root and everything in it.
    Repair-Item $folder $keep
    foreach ($item in Get-Tree $folder) { Repair-Item $item $keep }
}

if ($script:unreadable -gt 0) { "{0} items could not be read and were not checked." -f $script:unreadable }
if ($script:found -eq 0) {
    'Nothing to change: only you, SYSTEM and Administrators can change these folders.'
    exit 0
}
if ($Apply) {
    "Made {0} changes. Run again without -Apply to check that nothing is left." -f $script:found
    exit 0
}
"{0} things to change, listed above. Run again with -Apply, as administrator, to change them." -f $script:found
exit 2
