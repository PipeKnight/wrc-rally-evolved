# Updates the patched sources that Windows keeps, as a player's setup does: the patch step of the last release on a clean backend, then the patch step
# of this version over it. Each step is taken out of its own Run-Windows.ps1 and run as it is. No disc, no game data, no compiler.
# Needs Windows PowerShell 5.1 and Git. Run it in a checkout of this repository; tags are fetched when they are missing.
param(
    [Parameter(Mandatory = $true)][string]$BackendArchive,  # the pinned backend as a ZIP
    [string]$Released,    # tag of the version before; empty: the newest one that is not this version
    [string]$Candidate    # commit to update to; empty: the files of this checkout
)
$ErrorActionPreference = 'Stop'
$checkout = Split-Path -Parent $PSScriptRoot
$git = (Get-Command git.exe -ErrorAction Stop | Select-Object -First 1).Source
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'

function Invoke-Checked([string]$What, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE) { throw "$What failed with exit code $LASTEXITCODE." }
}
# patches/ and scripts/ of a tag or commit in a folder of its own.
function Get-VersionFiles([string]$Ref, [string]$Folder) {
    Invoke-Checked "Fetching $Ref" { & $git -C $checkout fetch --quiet --depth 1 origin $Ref }
    [void][IO.Directory]::CreateDirectory($Folder)
    Invoke-Checked "Reading $Ref" { & $git -C $checkout archive --format=tar -o "$Folder.tar" FETCH_HEAD patches scripts }
    Invoke-Checked "Unpacking $Ref" { & $tar -xf "$Folder.tar" -C $Folder }
}
function New-Backend([string]$Folder) {
    [void][IO.Directory]::CreateDirectory($Folder)
    Invoke-Checked 'Unpacking the backend' { & $tar -xmf $archive -C $Folder }
    return @([IO.Directory]::GetDirectories($Folder))[0]
}
# The lines of Run-Windows.ps1 from the migration of old sources to the last patch, with the variables that they use.
function Invoke-PatchStep([string]$root, [string]$backend) {
    $script = [IO.File]::ReadAllText((Join-Path $root 'scripts/Run-Windows.ps1'))
    $from = $script.IndexOf('$migration = Join-Path $root')
    $to = $script.IndexOf('$runnerDirectory = Join-Path $backend')
    if ($from -lt 0 -or $to -lt $from) { throw 'The patch step of Run-Windows.ps1 is not where this test looks for it.' }
    $Direct = $false
    $ErrorActionPreference = 'Stop'
    . ([scriptblock]::Create($script.Substring($from, $to - $from)))
    Write-Host "  $($patches.Count) patches in the list, all in place"
}
function Get-Contents([string]$Folder) {
    foreach ($file in [IO.Directory]::GetFiles($Folder, '*', 'AllDirectories')) {
        "$($file.Substring($Folder.Length)) $((Get-FileHash -LiteralPath $file).Hash)"
    }
}
function Assert-Same([string]$Left, [string]$Right, [string]$What) {
    $different = @(Compare-Object @(Get-Contents $Left) @(Get-Contents $Right))
    if ($different.Count) { throw "$What gives other sources: $(($different | Select-Object -First 5 | ForEach-Object { $_.InputObject }) -join '; ')" }
}

if (!$Released) {
    $own = 'v' + [regex]::Match([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'WrcRecomp.cs')), 'Version = "([0-9.]+)"').Groups[1].Value
    $tags = @(& $git -C $checkout ls-remote --tags --refs origin 'v*')
    if ($LASTEXITCODE) { throw 'Could not read the released versions.' }
    $Released = $tags | ForEach-Object { $_ -replace '.*refs/tags/', '' } | Where-Object { $_ -match '^v[0-9]+\.[0-9]+\.[0-9]+$' -and $_ -ne $own } |
        Sort-Object { [version]$_.Substring(1) } | Select-Object -Last 1
    if (!$Released) { throw 'There is no released version to update from.' }
}
$work = Join-Path ([IO.Path]::GetTempPath()) ('update-' + [Guid]::NewGuid().ToString('N'))
$prior = @{ TEMP = $env:TEMP; TMP = $env:TMP; GIT_CEILING_DIRECTORIES = $env:GIT_CEILING_DIRECTORIES }
[void][IO.Directory]::CreateDirectory($work)
try {
    $old = Join-Path $work 'old'
    Get-VersionFiles $Released $old
    $new = $checkout
    if ($Candidate) { $new = Join-Path $work 'new'; Get-VersionFiles $Candidate $new }
    $env:TEMP = $env:TMP = [IO.Directory]::CreateDirectory((Join-Path $work 'temp')).FullName
    $env:GIT_CEILING_DIRECTORIES = $work

    Write-Host "Clean setup of this version"
    $clean = New-Backend (Join-Path $work 'clean')
    Invoke-PatchStep $new $clean
    Write-Host "Clean setup of $Released"
    $player = New-Backend (Join-Path $work 'player')
    Invoke-PatchStep $old $player
    Write-Host "Update of it to this version"
    Invoke-PatchStep $new $player
    Assert-Same $clean $player "The update from $Released"
    Write-Host "Setup of this version once more"
    Invoke-PatchStep $new $player
    Assert-Same $clean $player 'A second setup'
    Write-Host "PASSED: the update from $Released gives the same sources as a clean setup."
    $global:LASTEXITCODE = 0
} finally {
    foreach ($name in $prior.Keys) { [Environment]::SetEnvironmentVariable($name, $prior[$name]) }
    [IO.Directory]::Delete($work, $true)
}
