# The sources that Windows keeps, as a player's setup treats them: a folder of the last release is there, this version makes its own beside it, and the
# old one goes when the new one is ready. The step is taken out of Run-Windows.ps1 and run as it is, only the download of the tools is left out.
# No disc, no game data, no compiler. Needs Windows PowerShell 5.1, Git for Windows and Python.
param([Parameter(Mandatory = $true)][string]$BackendArchive)  # the pinned backend as a ZIP
$ErrorActionPreference = 'Stop'
$checkout = Split-Path -Parent $PSScriptRoot
$python = (Get-Command python.exe -ErrorAction Stop | Select-Object -First 1).Source
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
$script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Run-Windows.ps1'))
$from = $script.IndexOf("    `$helperPath = Join-Path `$PSScriptRoot 'Backend.ps1'")
$to = $script.IndexOf('    $python = Join-Path $toolchain')
if ($from -lt 0 -or $to -lt $from) { throw 'The step of Run-Windows.ps1 is not where this test looks for it.' }
# A block made from text has no $PSScriptRoot.
$step = [scriptblock]::Create($script.Substring($from, $to - $from).Replace('$PSScriptRoot', '$scriptFolder'))
$constants = foreach ($name in 'backendRevision', 'archiveHash') { [regex]::Match($script, "(?m)^\`$$name = '[0-9A-Fa-f]+'").Value }

function Assert([bool]$Condition, [string]$What) {
    if (!$Condition) { throw "FAILED: $What" }
    Write-Host "ok: $What"
}
function Get-Contents([string]$Folder) {
    @(foreach ($file in [IO.Directory]::GetFiles($Folder, '*', 'AllDirectories')) {
        "$($file.Substring($Folder.Length)) $((Get-FileHash -LiteralPath $file).Hash)"
    }) -join "`n"
}
# The step with the variables that it uses. Returns the folder of the sources.
function Invoke-Step([string]$setup, [string]$root) {
    foreach ($constant in $constants) { . ([scriptblock]::Create($constant)) }
    $scriptFolder = Join-Path $root 'scripts'
    $toolchain = Join-Path $setup 'portable'
    $Direct = $false
    $LauncherAssembly = $null
    $backendStage = $null
    # The step loads the real function, which would download the tools. An alias goes before a function.
    Set-Alias -Name Initialize-VerifiedTools -Value Skip-Tools -Scope Local
    try { . $step }
    finally { if ($backendStage -and [IO.Directory]::Exists($backendStage)) { [IO.Directory]::Delete($backendStage, $true) } }
    return $backend
}
function Skip-Tools { if (![IO.File]::Exists($args[1])) { throw 'The installer of the tools is not in the sources.' } }

$work = Join-Path ([IO.Path]::GetTempPath()) ('update-' + [Guid]::NewGuid().ToString('N'))
$prior = $env:GIT_CEILING_DIRECTORIES
$links = @()
[void][IO.Directory]::CreateDirectory($work)
try {
    # Two setup folders: a new player's and one with files of v0.2.28. Git for Windows stands in for the portable one.
    $git = Split-Path -Parent (Split-Path -Parent (Get-Command git.exe -ErrorAction Stop | Select-Object -First 1).Source)
    $setups = foreach ($name in 'new player', 'update') {
        $folder = Join-Path $work $name
        [void][IO.Directory]::CreateDirectory((Join-Path $folder 'portable'))
        $links += Join-Path $folder 'portable\mingit'
        [void](New-Item -ItemType Junction -Path $links[-1] -Target $git)
        $folder
    }
    $old = Join-Path $setups[1] 'ps2-native-recomp-157e1781de61c1b338986a8f6350024838c048f1'
    [void][IO.Directory]::CreateDirectory((Join-Path $old 'build'))
    foreach ($file in 'CMakeLists.txt', 'build\ps2run.exe') { [IO.File]::WriteAllText((Join-Path $old $file), 'of the version before') }
    $before = Get-Contents $old

    $clean = Invoke-Step $setups[0] $checkout
    $updated = Invoke-Step $setups[1] $checkout
    $expected = & $python -B -c "import runpy, sys; print(runpy.run_path(sys.argv[1])['backend_name']())" (Join-Path $PSScriptRoot 'Run-PreparedWindows.py')
    Assert ([IO.Path]::GetFileName($clean) -ceq $expected) "setup and the start with --direct use the same folder, $expected"
    Assert ((Get-Contents $clean) -ceq (Get-Contents $updated)) 'an update gives the same sources as a clean setup'
    # The last patch names the file and the line to look for, so this holds for a later last patch too.
    $names = [string[]]@([IO.Directory]::GetFiles((Join-Path $checkout 'patches'), '*.patch') | ForEach-Object { [IO.Path]::GetFileName($_) })
    [Array]::Sort($names, [StringComparer]::Ordinal)
    $patch = [IO.File]::ReadAllText((Join-Path $checkout "patches/$($names[-1])"))
    $file = [regex]::Match($patch, '(?m)^\+\+\+ b/([^\r\n]+)').Groups[1].Value
    $line = [regex]::Match($patch, '(?m)^\+(?!\+\+ )([^\r\n]{30,})').Groups[1].Value
    Assert ($file -and $line -and [IO.File]::ReadAllText((Join-Path $clean $file)).Contains($line)) "the last patch is in them, $($names[-1])"
    Assert ((Get-Contents $old) -ceq $before) 'the folder of the version before is untouched'

    [IO.File]::WriteAllText((Join-Path $updated 'built.txt'), 'by the first setup')
    [void](Invoke-Step $setups[1] $checkout)
    Assert ([IO.File]::Exists((Join-Path $updated 'built.txt'))) 'a second setup keeps the folder and what was built in it'

    # A patch that does not fit: a message, and no folder that a later start would take for a good one.
    $broken = Join-Path $work 'broken'
    foreach ($folder in 'patches', 'scripts') { Copy-Item -LiteralPath (Join-Path $checkout $folder) -Destination (Join-Path $broken $folder) -Recurse }
    [IO.File]::WriteAllText((Join-Path $broken 'patches/zz-broken.patch'), "--- a/CMakeLists.txt`n+++ b/CMakeLists.txt`n@@ -1 +1 @@`n-not in the file`n+anything`n")
    $folders = [IO.Directory]::GetDirectories($setups[1]).Count
    $seen = ''
    try { [void](Invoke-Step $setups[1] $broken) } catch { $seen = $_.Exception.Message }
    Assert ($seen -ceq 'Could not apply zz-broken.patch to the pinned backend.') 'a patch that does not fit stops the setup'
    Assert ([IO.Directory]::GetDirectories($setups[1]).Count -eq $folders) 'and leaves no folder behind'

    # What goes and what stays.
    . (Join-Path $PSScriptRoot 'Backend.ps1')
    $others = Join-Path $work 'elsewhere'
    [void][IO.Directory]::CreateDirectory($others)
    [IO.File]::WriteAllText((Join-Path $others 'mine.txt'), 'not ours')
    $links += Join-Path $setups[1] 'backend-000000000000'
    [void](New-Item -ItemType Junction -Path $links[-1] -Target $others)
    foreach ($name in 'backend-0123456789ab', '.stage-abcdefgh.ijk', 'backend-notes', 'downloads') { [void][IO.Directory]::CreateDirectory((Join-Path $setups[1] $name)) }
    Remove-OldBackends $setups[1] $updated
    $left = @([IO.Directory]::GetDirectories($setups[1]) | ForEach-Object { [IO.Path]::GetFileName($_) } | Sort-Object) -join ' '
    $right = @('backend-000000000000', [IO.Path]::GetFileName($updated), 'backend-notes', 'downloads', 'portable' | Sort-Object) -join ' '
    Assert ($left -ceq $right) "only our own old folders go: $left"
    Assert ([IO.File]::Exists((Join-Path $others 'mine.txt'))) 'nothing behind a link is touched'
    Write-Host 'PASSED'
    $global:LASTEXITCODE = 0
} finally {
    $env:GIT_CEILING_DIRECTORIES = $prior
    foreach ($link in $links) { if ([IO.Directory]::Exists($link)) { [IO.Directory]::Delete($link) } }  # the link alone
    [IO.Directory]::Delete($work, $true)
}
