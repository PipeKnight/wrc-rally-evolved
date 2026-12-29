# Exercise the exact SDK installation block used by the launcher in Windows PowerShell.
# Work only on synthetic setup folders. No released SDK, compiler or disc is needed.
param([Parameter(Mandatory = $true)][string]$BackendArchive)
$ErrorActionPreference = 'Stop'
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
$script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Run-Windows.ps1'))
$directScript = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Run-PreparedWindows.py'))
$from = $script.IndexOf('    function Test-BackendFiles(')
$to = $script.IndexOf("    `$helperPath = Join-Path `$PSScriptRoot 'VerifiedTools.ps1'")
if ($from -lt 0 -or $to -le $from) { throw 'Cannot locate the installation block.' }
$step = [scriptblock]::Create($script.Substring($from, $to - $from))
foreach ($key in 'backendRevision', 'archiveHash') {
    $value = [regex]::Match($script, "(?m)^\`$$key = '([0-9A-Fa-f]+)'").Groups[1].Value
    if (!$value) { throw "Missing $key" }
    Set-Variable -Name $key -Value $value
}
$name = 'ps2-native-recomp-' + $backendRevision + '-' + $archiveHash.Substring(0,12).ToLowerInvariant()
$location = [regex]::Match($script, '(?m)^\$backend = Join-Path \$setup "[^"]+"').Value
if (!$location -or !$directScript.Contains($name.Replace($backendRevision, '{BACKEND_REVISION}')) -or
    !$directScript.Contains($backendRevision)) { throw 'The direct launcher and setup disagree on SDK identity.' }
$where = [scriptblock]::Create($location)
function Install([string]$setup, [string]$archive, [bool]$Direct = $false) {
    . $where
    if ($backend -cne (Join-Path $setup $name)) { throw 'Wrong setup folder.' }
    . $step
    if (!(Test-BackendFiles $backend)) { throw 'Incomplete SDK.' }
}
function Contents([string]$folder) {
    $names = [IO.Directory]::GetFiles($folder, '*', 'AllDirectories')
    [Array]::Sort($names, [StringComparer]::Ordinal)
    foreach ($file in $names) { "$($file.Substring($folder.Length)) $((Get-FileHash -LiteralPath $file).Hash)" }
}
function Refused([scriptblock]$action, [string]$message) {
    try { & $action } catch {
        if ($_.Exception.Message -ceq $message) { return }
        throw
    }
    throw "Expected setup to refuse: $message"
}
$work = Join-Path ([IO.Path]::GetTempPath()) ('sdk-update-' + [Guid]::NewGuid().ToString('N'))
$clean = Join-Path $work 'clean'
$update = Join-Path $work "player [2] & friend's setup"
$old = Join-Path $update ('ps2-native-recomp-' + ('a' * 40))
try {
    foreach ($dir in $clean, $old) { [void][IO.Directory]::CreateDirectory($dir) }
    $marker = Join-Path $old 'previous.txt'
    [IO.File]::WriteAllText($marker, 'preserve')
    $bad = Join-Path $work 'bad.zip'
    [IO.File]::WriteAllText($bad, 'damaged')
    Refused { Install $update $archive $true } 'Run Prepare before launching this disc.'
    Refused { Install $update $bad } 'The local backend archive does not match the pinned snapshot.'
    if ([IO.Directory]::GetDirectories($update).Length -ne 1) { throw 'A failed update left a partial setup.' }
    Install $clean $archive
    Install $update $archive
    $current = Join-Path $update $name
    if (Compare-Object @(Contents (Join-Path $clean $name)) @(Contents $current) -CaseSensitive) {
        throw 'Installation and upgrade produced different SDKs.'
    }
    $built = Join-Path $current 'built.txt'
    [IO.File]::WriteAllText($built, 'first setup')
    Install $update $archive
    Install $update $archive $true
    if ([IO.File]::ReadAllText($built) -cne 'first setup') { throw 'Second launch discarded the build.' }
    [IO.File]::WriteAllText((Join-Path $current 'PIPEKNIGHT'), "wrong-game`n$backendRevision`n")
    Refused { Install $update $archive $true } 'Run Prepare before launching this disc.'
    Install $update $archive
    $saved = [IO.Directory]::GetDirectories($update, 'incomplete-*')
    if ($saved.Length -ne 1 -or ![IO.File]::Exists((Join-Path $saved[0] 'built.txt'))) { throw 'Damaged setup was lost.' }
    if ([IO.File]::ReadAllText($marker) -cne 'preserve') { throw 'Old setup was modified.' }
    if ($script.Contains('Remove-OldBackends $setup $backend')) {
        . ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Backend.ps1'))))
        $stale = $old + '-0123456789ab'
        $foreign = $old + '-1123456789ab'
        $unknown = $old + '-2123456789ab'
        $mismatch = $old + '-3123456789ab'
        foreach ($dir in $stale, $foreign, $unknown, $mismatch) { [void][IO.Directory]::CreateDirectory($dir) }
        [IO.File]::WriteAllLines((Join-Path $stale 'PIPEKNIGHT'), [string[]]@('wrc-rally-evolved', ('a' * 40)))
        [IO.File]::WriteAllLines((Join-Path $foreign 'PIPEKNIGHT'), [string[]]@('wrc-3', ('a' * 40)))
        [IO.File]::WriteAllLines((Join-Path $mismatch 'PIPEKNIGHT'), [string[]]@('wrc-rally-evolved', ('b' * 40)))
        $target = Join-Path $work 'junction target'
        [void][IO.Directory]::CreateDirectory($target)
        $sentinel = Join-Path $target 'keep.txt'
        [IO.File]::WriteAllText($sentinel, 'untouched')
        $link = Join-Path $stale 'nested'
        [void](New-Item -ItemType Junction -Path $link -Target $target -ErrorAction Stop)
        Remove-OldBackends $update $current
        if ([IO.Directory]::Exists($stale)) { throw 'Old game SDK was not cleaned up.' }
        if ([IO.Directory]::GetDirectories($update, '.old-*').Length) { throw 'Cleanup left a retired folder.' }
        if ([IO.File]::ReadAllText($sentinel) -cne 'untouched') { throw 'Cleanup followed a junction.' }
        # A DLL in use must leave a recognizable folder for the next cleanup.
        $busy = Join-Path $update ('.old-' + ('4' * 32))
        [void][IO.Directory]::CreateDirectory($busy)
        [IO.File]::WriteAllLines((Join-Path $busy 'PIPEKNIGHT'), [string[]]@('wrc-rally-evolved', ('a' * 40)))
        $handle = [IO.File]::Open((Join-Path $busy 'busy.dll'), 'Create', 'Write', 'None')
        try {
            Remove-OldBackends $update $current
            $left = [IO.Directory]::GetDirectories($update, '.old-*')
            if ($left.Length -ne 1 -or ![IO.File]::Exists((Join-Path $left[0] 'PIPEKNIGHT'))) {
                throw 'Cleanup cannot retry a busy SDK.'
            }
        } finally { $handle.Dispose() }
        Remove-OldBackends $update $current
        if ([IO.Directory]::GetDirectories($update, '.old-*').Length) { throw 'Cleanup did not retry a busy SDK.' }
        foreach ($dir in $current, $old, $foreign, $unknown, $mismatch, $saved[0]) {
            if (![IO.Directory]::Exists($dir)) { throw "Cleanup touched $dir" }
        }
    }
    Write-Host "Verified Windows SDK installation, upgrade, reuse, rejection and recovery: $name"
} finally {
    if ([IO.Directory]::Exists($work)) { [IO.Directory]::Delete($work, $true) }
}
