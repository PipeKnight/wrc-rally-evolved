[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Disc,
    [ValidateSet('Inspect', 'Prepare', 'Play')][string]$Mode = 'Play',
    [string]$DataDirectory,
    [ValidateRange(1, 16)][int]$Jobs = 8,
    [ValidateRange(0, 100000)][int]$FrameLimit = 0,
    [int[]]$CaptureFrame,
    [string[]]$Press,
    [switch]$Headless,
    [switch]$NoSave
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$local = Join-Path $root 'local'
$setup = Join-Path $local 'setup'
$backendRevision = '157e1781de61c1b338986a8f6350024838c048f1'
$runnerRevision = 'gif-path3-field-snapshot-iop-1'
$backend = Join-Path $setup "ps2-native-recomp-$backendRevision"
$toolchain = Join-Path $setup 'portable'
$archive = Join-Path $setup "ps2-native-recomp-$backendRevision.zip"
$archiveHash = '4548F2B3354BB7CD10A42E93B1769AC4D21F69A1F22037F41A8B12A3C146DC4E'
$discPath = (Resolve-Path -LiteralPath $Disc).Path
if (![IO.File]::Exists($discPath) -or [IO.Path]::GetExtension($discPath) -ine '.iso') {
    throw 'Choose an extracted PS2 DVD ISO.'
}

$priorEnvironment = @{}
foreach ($entry in [Environment]::GetEnvironmentVariables('Process').GetEnumerator()) {
    $priorEnvironment[$entry.Key] = $entry.Value
}

[void][IO.Directory]::CreateDirectory($setup)
$lock = [IO.File]::Open((Join-Path $setup '.setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
$discHandle = $null
try {
    $discHandle = [IO.File]::OpenRead($discPath)
    $env:TEMP = (New-Item -ItemType Directory -Force -Path (Join-Path $local 'temp')).FullName
    $env:TMP = $env:TEMP
    if (!(Test-Path -LiteralPath (Join-Path $backend 'scripts/port.sh') -PathType Leaf)) {
        if (!(Test-Path -LiteralPath $archive -PathType Leaf)) {
            $ProgressPreference = 'SilentlyContinue'
            Invoke-WebRequest -Uri "https://codeload.github.com/exoteric33/ps2-native-recomp/zip/$backendRevision" -OutFile "$archive.partial" -TimeoutSec 120
            if ((Get-FileHash -LiteralPath "$archive.partial").Hash -ne $archiveHash) {
                throw 'The downloaded backend archive does not match the pinned snapshot.'
            }
            Move-Item -LiteralPath "$archive.partial" -Destination $archive
        }
        if ((Get-FileHash -LiteralPath $archive).Hash -ne $archiveHash) {
            throw 'The local backend archive does not match the pinned snapshot.'
        }
        tar.exe -xf $archive -C $setup
        if ($LASTEXITCODE) { throw 'Extracting the backend failed.' }
    }
    $environment = Join-Path $toolchain 'env.ps1'
    if (!(Test-Path -LiteralPath $environment -PathType Leaf)) {
        & (Join-Path $backend 'scripts/portable.ps1') -Dir $toolchain
    }
    $python = Join-Path $toolchain 'python/python.exe'
    $identityJson = & $python -B -I (Join-Path $PSScriptRoot 'Inspect-Disc.py') $backend $discPath
    if ($LASTEXITCODE) { throw 'Disc inspection failed.' }
    if ($Mode -eq 'Inspect') {
        Write-Output $identityJson
        return
    }
    $identity = $identityJson | ConvertFrom-Json
    $game = $identity.runner_slot
    Write-Host "WRC: Rally Evolved $($identity.serial) $($identity.version) ($($identity.video))"

    $env:MSYSTEM = 'MINGW64'
    $env:PS2_JOBS = [string]$Jobs
    & $environment -Quiet -Keep 'MSYSTEM', 'PS2_JOBS', 'PS2_GS', 'PS2_GPU_BACKEND', 'PS2_EE_LIVE_BG', 'PS2_LANGUAGE'
    $env:GIT_CEILING_DIRECTORIES = $setup
    foreach ($patchName in 'ps2-native-recomp-v0.0.5-windows-setup.patch', 'ps2-native-recomp-gif-path3.patch',
        'ps2-native-recomp-gs-field-snapshot.patch', 'ps2-native-recomp-iop-loader-stack.patch') {
        $patch = Join-Path $root "patches/$patchName"
        git -C $backend apply --check --reverse --no-index $patch 2>$null
        if ($LASTEXITCODE) {
            git -C $backend apply --no-index $patch
            if ($LASTEXITCODE) { throw "Could not apply $patchName to the pinned backend." }
        }
    }

    $runnerDirectory = Join-Path $backend "build/native-$game"
    $runner = Join-Path $runnerDirectory 'ps2run.exe'
    $ready = Join-Path $runnerDirectory '.wrc-ready'
    $discUnix = $discPath.Replace('\', '/')
    if (!(Test-Path -LiteralPath $ready -PathType Leaf) -or [IO.File]::ReadAllText($ready) -ne $runnerRevision -or
        !(Test-Path -LiteralPath $runner -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $runnerDirectory 'SDL2.dll') -PathType Leaf)) {
        Push-Location -LiteralPath $backend
        try {
            bash scripts/port.sh $game $discUnix --native-only --no-explore
            if ($LASTEXITCODE -or !(Test-Path -LiteralPath $runner -PathType Leaf)) {
                throw 'Native runner build failed.'
            }
            [IO.File]::WriteAllText($ready, $runnerRevision)
        } finally {
            Pop-Location
        }
    }
    if ($Mode -eq 'Prepare') {
        Write-Output $runner
        return
    }

    $lock.Dispose()
    $lock = $null
    if (!$DataDirectory) { $DataDirectory = Join-Path $local 'player' }
    $player = [IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($DataDirectory)).FullName
    $logs = [IO.Directory]::CreateDirectory((Join-Path $player 'logs')).FullName
    $runtime = Join-Path $player "cache/$backendRevision/$game"
    $env:PS2_EE_LIVE = Join-Path $runtime 'ee'
    $env:PS2_VU_LIVE = Join-Path $runtime 'vu'
    $env:PS2_VU_CXX = Join-Path $toolchain 'llvm-mingw/bin/clang++.exe'
    if (!$env:PS2_LANGUAGE) { $env:PS2_LANGUAGE = '1' }
    $runnerArgs = @('--disc', $discUnix, '--game-dir', $player, '--no-record')
    if (!$Headless) { $runnerArgs += '--window' }
    $runnerArgs += if ($identity.video -eq 'PAL') { '--pal' } else { '--ntsc' }
    if (!$NoSave) { $runnerArgs += '--memcard', (Join-Path $player ("wrc-" + $identity.serial.ToLowerInvariant() + '.ps2')) }
    if ($FrameLimit) { $runnerArgs += '--frames', $FrameLimit.ToString() }
    if ($CaptureFrame) {
        $frames = [IO.Directory]::CreateDirectory((Join-Path $player 'frames')).FullName
        $runnerArgs += '--frames-dir', $frames, '--frame-every', '0'
        foreach ($frame in $CaptureFrame) { $runnerArgs += '--frame-at', $frame.ToString() }
    }
    foreach ($inputPress in $Press) { $runnerArgs += '--press', $inputPress }
    $started = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $log = Join-Path $logs "runner-$started.stderr.log"
    $argLine = $runnerArgs | ForEach-Object { '"' + ($_ -replace '(\\+)$', '$1$1') + '"' }
    Write-Host "Runner log: $log"
    $process = Start-Process -FilePath $runner -ArgumentList $argLine -WorkingDirectory $player -WindowStyle Hidden -Wait -PassThru -RedirectStandardError $log -RedirectStandardOutput (Join-Path $logs "runner-$started.stdout.log")
    if ($process.ExitCode) {
        Get-Content -LiteralPath $log -Tail 30 | Write-Host
        throw "The runner stopped with exit code $($process.ExitCode)."
    }
} finally {
    if ($discHandle) { $discHandle.Dispose() }
    if ($lock) { $lock.Dispose() }
    foreach ($key in [Environment]::GetEnvironmentVariables('Process').Keys) {
        if (!$priorEnvironment.ContainsKey($key)) { [Environment]::SetEnvironmentVariable($key, $null, 'Process') }
    }
    foreach ($key in $priorEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($key, $priorEnvironment[$key], 'Process')
    }
}
