[CmdletBinding()]
param(
    [string]$LauncherAssembly,
    [Parameter(Mandatory)][string]$Disc,
    [ValidateSet('Inspect', 'Prepare', 'Play')][string]$Mode = 'Play',
    [string]$DataDirectory,
    [string]$SetupDirectory,
    [string]$BackendArchive,
    [ValidateRange(1, 16)][int]$Jobs = 8,
    [ValidateRange(0, 100000)][int]$FrameLimit = 0,
    [ValidateSet('Standard','SDL')][string]$Presentation,
    [ValidateSet('Auto','On','Off')][string]$VSync = 'Auto',
    [ValidateSet('1', '2', '3', '4', '6', '8', 'auto', 'low-spec', 'low-spec-single')][string]$RenderScale,
    [ValidateSet('off', '2', '4', 'quality')][string]$RoadFilter,
    [ValidateSet('guest', 'base', 'blend')][string]$MipFilter,
    [ValidateSet('classic', 'racing-triggers', 'wheel')][string]$ControllerLayout,
    [ValidatePattern('^[0-9]{3,4}x[0-9]{3,4}$')][string]$WindowSize,
    [int[]]$CaptureFrame,
    [string[]]$Press,
    [switch]$Direct,
    [switch]$Fullscreen,
    [switch]$Widescreen,
    [switch]$WideCamera,
    [switch]$Headless,
    [switch]$NoSave
)

$ErrorActionPreference = 'Stop'
# Loaded by name, before the first command: otherwise Windows PowerShell looks through the modules of the computer one by one for that command, at every start of the game.
Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility
# Limit peak compiler memory on small machines even if Easy Setup runs
# before the launcher sends the player's display settings.
if ($RenderScale -in @('low-spec', 'low-spec-single') -or ([Environment]::ProcessorCount -le 2 -and !$PSBoundParameters.ContainsKey('Jobs'))) {
    $Jobs = [Math]::Min(2, $Jobs)
} elseif (!$PSBoundParameters.ContainsKey('Jobs')) {
    # One compiler for each thread of the processor, and never more than the memory can hold: 2 GB for each.
    $Jobs = [Math]::Min($Jobs, [Environment]::ProcessorCount)
    try {
        $memory = (Get-WmiObject Win32_ComputerSystem -ErrorAction Stop).TotalPhysicalMemory
        $Jobs = [Math]::Max(1, [Math]::Min($Jobs, [int][Math]::Round($memory / 2GB)))
    } catch { $Jobs = [Math]::Min(4, $Jobs) }
}
$root = Split-Path -Parent $PSScriptRoot
$local = Join-Path $root 'local'
$setup = if ($SetupDirectory) { [IO.Path]::GetFullPath($SetupDirectory) } else { Join-Path $local 'setup' }
$backendRevision = '157e1781de61c1b338986a8f6350024838c048f1'
$runnerRevision = 'gs-native32-45'
$toolchain = Join-Path $setup 'portable'
$archive = if ($BackendArchive) { (Resolve-Path -LiteralPath $BackendArchive).Path } else {
    Join-Path $setup "ps2-native-recomp-$backendRevision.zip"
}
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
$lock = $null
$discHandle = $null
$backendStage = $null
try {
    try {
        $lock = [IO.File]::Open((Join-Path $setup '.setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch [System.IO.IOException] {
        if (($_.Exception.HResult -band 65535) -in 32, 33) {
            throw 'WRC is already running or preparing this folder. Wait for it to finish before launching again.'
        }
        throw
    }
    $discHandle = [IO.File]::OpenRead($discPath)
    if ($Mode -eq 'Prepare') { Write-Output 'progress 0.05 Checking the build tools' }
    $env:TEMP = [IO.Directory]::CreateDirectory((Join-Path $setup 'temp')).FullName
    $env:TMP = $env:TEMP
    $helperPath = Join-Path $PSScriptRoot 'Backend.ps1'
    if ($PSVersionTable.PSVersion.Major -le 5) { $helperPath = [Management.Automation.WildcardPattern]::Escape($helperPath) }
    . $helperPath
    $patchFolder = Join-Path $root 'patches'
    $backend = Join-Path $setup (Get-BackendName $archiveHash $patchFolder)
    $sources = $backend
    if (!(Test-BackendFiles $backend)) {
        if ($Direct) { throw 'Run Prepare before launching this disc.' }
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
        # Never publish partly unpacked or partly patched sources.
        $backendStage = Join-Path $setup ('.stage-' + [IO.Path]::GetRandomFileName())
        $sources = Expand-Backend $archive "ps2-native-recomp-$backendRevision" $backendStage
    }
    $helperPath = Join-Path $PSScriptRoot 'VerifiedTools.ps1'
    if ($PSVersionTable.PSVersion.Major -le 5) { $helperPath = [Management.Automation.WildcardPattern]::Escape($helperPath) }
    . $helperPath
    $environment = Join-Path $toolchain 'env.ps1'
    Initialize-VerifiedTools $toolchain (Join-Path $sources 'scripts/portable.ps1') $LauncherAssembly -ReadOnly:$Direct -Progress:($Mode -eq 'Prepare') -Play:(!$backendStage)
    $env:GIT_CEILING_DIRECTORIES = $setup
    if ($backendStage -and $Mode -eq 'Prepare') { Write-Output 'progress 0.15 Preparing the source code' }
    if ($backendStage) { Install-PatchedBackend (Join-Path $toolchain 'mingit/cmd/git.exe') $sources $patchFolder $backend }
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

    $runnerDirectory = Join-Path $backend "build/native-$game"
    $runner = Join-Path $runnerDirectory 'ps2run.exe'
    $ready = Join-Path $runnerDirectory '.wrc-ready'
    $built = (Test-Path -LiteralPath $ready -PathType Leaf) -and [IO.File]::ReadAllText($ready) -eq $runnerRevision -and
        (Test-Path -LiteralPath $runner -PathType Leaf) -and (Test-Path -LiteralPath (Join-Path $runnerDirectory 'SDL2.dll') -PathType Leaf)
    $vectors = Join-Path $backend "games/$game/.vector-programs"
    $vectorsBuilt = (Test-Path -LiteralPath $vectors -PathType Leaf) -and
        [IO.File]::ReadAllText($vectors) -eq (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'Vector-Programs.py')).Hash
    if (!$Direct -and !($built -and $vectorsBuilt)) {
        # Something has to be built. The tidied tools are not enough for that: the full check, which fetches what is missing.
        Initialize-VerifiedTools $toolchain (Join-Path $backend 'scripts/portable.ps1') $LauncherAssembly -Progress:($Mode -eq 'Prepare')
    }

    $env:MSYSTEM = 'MINGW64'
    $env:PS2_JOBS = [string]$Jobs
    $env:PS2_KEEP_DOWNLOADS = '1'
    if ($Mode -eq 'Prepare') {
        $env:PS2_PROGRESS = '1'
        $env:PS2_PROGRESS_SPAN = '28 30'
    }
    & $environment -Quiet -Keep 'PSExecutionPolicyPreference', 'MSYSTEM', 'PS2_KEEP_DOWNLOADS', 'PS2_PROGRESS', 'PS2_PROGRESS_SPAN', 'PS2_JOBS', 'PS2_GS', 'PS2_GPU_BACKEND', 'PS2_EE_LIVE_BG', 'PS2_EE_INTERACTIVE', 'PS2_VU_LIVE_DRAIN', 'PS2_LANGUAGE',
        'PS2_SCALE', 'PS2_ROAD_AF', 'PS2_ROAD_COVERAGE', 'PS2_ROAD_MIPS', 'PS2_MIP_FILTER', 'PS2_PREWARM_ULTRA', 'PS2_INTERP_RANGE', 'PS2_DEPTH16_BESIDE_32', 'PS2_TILE_THREAD', 'PS2_GPU_SUBMIT_THREAD', 'PS2_GPU_LOW_POWER', 'PS2_PAD_PROFILE', 'PS2_PAD_PEDAL_RANGE',
        'PS2_WHEEL_FFB', 'PS2_WHEEL_FFB_INVERT', 'PS2_FAST_OPENING', 'PS2_OPENING_FRAMES', 'PS2_START_HINT', 'PS2_LOOK',
        'PS2_GS_NATIVE32', 'PS2_GS_NATIVE_TRIANGLES', 'PS2_GS_DECODE_SPRITE', 'PS2_GS_TILE_BOUNDS'
    $discUnix = $discPath.Replace('\', '/')
    if (!$built) {
        if ($Direct) { throw 'Run Prepare before launching this disc.' }
        Push-Location -LiteralPath $backend
        try {
            # Some launchers keep only the last lines of setup output.
            $buildTail = New-Object 'System.Collections.Generic.Queue[string]'
            $firstError = $null
            $buildExit = $null
            try {
                # Windows PowerShell tags native stderr as non-terminating errors.
                $ErrorActionPreference = 'Continue'
                $global:LASTEXITCODE = $null
                & (Join-Path $toolchain 'mingit/usr/bin/bash.exe') scripts/port.sh $game $discUnix --native-only --no-explore 2>&1 | ForEach-Object {
                    $line = $_.ToString()
                    Write-Host $line
                    $line = $line.Substring(0, [Math]::Min(2048, $line.Length))
                    if (!$firstError -and $line -match '(?i)error:|cmake error|^failed:|permission denied|no such file|no space left|CreateProcess|cannot execute') {
                        $firstError = $line
                    }
                    if ($buildTail.Count -eq 100) { [void]$buildTail.Dequeue() }
                    $buildTail.Enqueue($line)
                }
                $buildExit = $LASTEXITCODE
            } finally { $ErrorActionPreference = 'Stop' }
            if ($buildExit -ne 0 -or !(Test-Path -LiteralPath $runner -PathType Leaf)) {
                if ($DataDirectory) {
                    try {
                        $logs = [IO.Directory]::CreateDirectory((Join-Path $DataDirectory 'logs')).FullName
                        $details = @("Build exit code $buildExit", $firstError) + $buildTail.ToArray()
                        [IO.File]::WriteAllLines((Join-Path $logs 'last-build-error.txt'), [string[]]$details)
                        Write-Host 'Build details saved to logs/last-build-error.txt. Remove personal paths before sharing.'
                    } catch { Write-Warning 'Could not save the build log.' }
                }
                throw 'Native runner build failed.'
            }
            [IO.File]::WriteAllText($ready, $runnerRevision)
        } finally {
            Pop-Location
        }
    }
    if (!$DataDirectory) { $DataDirectory = Join-Path $local 'player' }
    $player = [IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($DataDirectory)).FullName
    $runtime = Join-Path $player "cache/$backendRevision/$game"
    $compiler = Join-Path $toolchain 'llvm-mingw/bin/clang++.exe'
    & (Join-Path $toolchain 'python/python.exe') -B -I (Join-Path $PSScriptRoot 'Run-PreparedWindows.py') --stage-runtime $compiler $runner
    if ($LASTEXITCODE) { throw 'Could not stage the Windows runner dependencies. Run setup again.' }
    $readyMessage = 'progress 1.0 Ready to play'
    if (!$Direct) {
        # The vector programs lie in the game's packed program. Now that it runs, take them from there and build once more.
        $helperPath = Join-Path $PSScriptRoot 'VectorPrograms.ps1'
        if ($PSVersionTable.PSVersion.Major -le 5) { $helperPath = [Management.Automation.WildcardPattern]::Escape($helperPath) }
        . $helperPath
        Add-VectorPrograms -Python $python -Script (Join-Path $PSScriptRoot 'Vector-Programs.py') `
            -Bash (Join-Path $toolchain 'mingit/usr/bin/bash.exe') -Stager (Join-Path $PSScriptRoot 'Run-PreparedWindows.py') `
            -Backend $backend -Disc $discPath -Game $game -Runner $runner -Compiler $compiler -Progress:($Mode -eq 'Prepare')
        Remove-Item -Path Env:PS2_KEEP_DOWNLOADS, Env:PS2_PROGRESS, Env:PS2_PROGRESS_SPAN -ErrorAction SilentlyContinue
        & $python -B -I (Join-Path $PSScriptRoot 'Shader-Compiler.py') --backend $backend --runner $runner
        if ($LASTEXITCODE) {
            $readyMessage = 'progress 1.0 Setup complete. The shader compiler of Microsoft is missing, so the game uses Vulkan. It tries the download again later.'
        }
        $warmOptions = @('--disc', $discPath, '--runner', $runner, '--compiler', $compiler,
            '--cache', $runtime, '--serial', $identity.serial, '--version', $identity.version)
        if ($Mode -eq 'Prepare') { $warmOptions += '--progress' }
        & $python -B -I (Join-Path $PSScriptRoot 'Warm-Stage.py') @warmOptions
        if ($LASTEXITCODE) {
            $readyMessage = 'progress 1.0 Setup complete. Cache preparation failed. First launch will compile during play.'
            Write-Warning 'WRC warm-up did not finish. Live compilation remains available.'
        }
        # The graphics driver compiles the shaders now and not behind a black window. Its result never stops the setup.
        $cardOptions = @('--disc', $discPath, '--runner', $runner, '--compiler', $compiler, '--cache', $runtime,
            '--revision', $runnerRevision, '--version', $identity.version, '--video', $identity.video)
        if ($Mode -eq 'Prepare') { $cardOptions += '--progress' }
        & $python -B -I (Join-Path $PSScriptRoot 'Warm-Card.py') @cardOptions
        if ($LASTEXITCODE -and $readyMessage -eq 'progress 1.0 Ready to play') {
            $readyMessage = 'progress 1.0 Setup complete. The graphics card was not prepared, so the first start takes longer.'
        }
        Remove-OldBackends $setup $backend
        # The game is ready. Its result never stops the setup.
        & $python -B -I (Join-Path $PSScriptRoot 'Tidy-Build.py') --backend $backend --game $game --runner $runner --compiler $compiler --cache $runtime `
            --disc $discPath --video $identity.video --tools $toolchain
        $global:LASTEXITCODE = 0
    }
    if ($Mode -eq 'Prepare') {
        Write-Output $readyMessage
        Write-Output $runner
        return
    }

    $lock.Dispose()
    $lock = $null
    $logs = [IO.Directory]::CreateDirectory((Join-Path $player 'logs')).FullName
    $env:PS2_EE_LIVE = Join-Path $runtime 'ee'
    if (!$env:PS2_GPU_BACKEND -and (Test-Path -LiteralPath (Join-Path $runtime '.prefer-vulkan') -PathType Leaf)) {
        $env:PS2_GPU_BACKEND = 'vulkan'
    }
    if (!$env:PS2_GPU_BACKEND) {
        $recovery = & $python -B -I (Join-Path $PSScriptRoot 'Run-PreparedWindows.py') --recover-graphics $logs
        if ($LASTEXITCODE -eq 0 -and $recovery -eq 'Vulkan') {
            Write-Host 'Using Vulkan after an NVIDIA Direct3D 12 driver crash.'
            $env:PS2_GPU_BACKEND = 'vulkan'
        }
    }
    $env:PS2_VU_LIVE = Join-Path $runtime 'vu'
    $env:PS2_VU_CXX = $compiler
    $env:PS2_VU_DEFER_XGKICK = '1'
    $env:PS2_EE_LIVE_REPEATED_INTERPRET = '1'
    $prepared = Join-Path $runtime ".easy-setup-monte-carlo-v2-$($identity.version)"
    if ($identity.serial -eq 'SCES-53247' -and (Test-Path -LiteralPath $prepared -PathType Leaf)) {
        if (!$env:PS2_EE_INTERACTIVE) { $env:PS2_EE_INTERACTIVE = '1' }
        if ($Headless -and !$env:PS2_VU_LIVE_DRAIN) { $env:PS2_VU_LIVE_DRAIN = '1' }
    }
    # the game leaves its depth buffer over the mask of the car's reflection (patches/speed-63-depth16-beside-32.patch)
    if (!$env:PS2_DEPTH16_BESIDE_32) { $env:PS2_DEPTH16_BESIDE_32 = '0' }
    if ($identity.serial -eq 'SCES-53247' -and !$env:PS2_INTERP_RANGE) {
        $env:PS2_INTERP_RANGE = '00257220,00257600'
    }
    if (!$env:PS2_LANGUAGE) { $env:PS2_LANGUAGE = '1' }
    # The game shows its logos for this many frames before the language choice (--fast-opening, F1).
    if (!$env:PS2_OPENING_FRAMES) { $env:PS2_OPENING_FRAMES = '985' }
    if (!$Headless -and $Presentation -eq 'SDL') {
        $env:PS2_SDL_RENDERER = '1'
        if ($VSync -ne 'Auto') {
            $env:SDL_RENDER_VSYNC = if ($VSync -eq 'On') { '1' } else { '0' }
        }
    } elseif ($Presentation -eq 'Standard') {
        $env:PS2_SDL_RENDERER = $null
    }
    if (!$Headless -and $VSync -ne 'Auto') {
        $env:PS2_PRESENT_MODE = if ($VSync -eq 'On') { 'fifo' } else { 'immediate' }
    }
    if ($RenderScale -in @('low-spec', 'low-spec-single')) {
        if ($RenderScale -eq 'low-spec-single' -and !$Headless) { $env:PS2_ONE_THREAD = '1' }
        $RenderScale = '1'
        $env:PS2_HW_CHECK_THREADS = '0'
        $env:PS2_NO_VU_THREAD = '1'
        $env:PS2_VU_LIVE_JOBS = '1'
        $env:PS2_EE_LIVE_JOBS = '1'
        if (!$WindowSize -and !$Fullscreen -and !$Headless) { $WindowSize = '640x480' }
    }
    if ($RenderScale) {
        $env:PS2_AUTO_SCALE = if ($RenderScale -eq 'auto') { '1' } else { '0' }
        $env:PS2_SCALE = if ($RenderScale -eq 'auto') { '2' } else { $RenderScale }
    }
    if ($RoadFilter) { $env:PS2_ROAD_AF = if ($RoadFilter -eq 'off') { '0' } else { $RoadFilter } }
    if ($MipFilter) { $env:PS2_MIP_FILTER = $MipFilter.ToLowerInvariant() }
    if ($ControllerLayout) { $env:PS2_PAD_PROFILE = $ControllerLayout }
    # the pressures the car answers to, accelerator and brake; only the layouts with triggers or pedals use them
    if (!$env:PS2_PAD_PEDAL_RANGE) { $env:PS2_PAD_PEDAL_RANGE = '16-80,16-112' }
    # button layouts of controllers that SDL does not know
    if (!$env:PS2_PAD_LIST) { $env:PS2_PAD_LIST = Join-Path $root 'third_party/gamecontrollerdb/gamecontrollerdb.txt' }
    if (!$Headless -and $RenderScale -in @('3', '4', '6', '8')) {
        if ($null -eq $env:PS2_TILE_THREAD) { $env:PS2_TILE_THREAD = '1' }
        if ($null -eq $env:PS2_GPU_SUBMIT_THREAD) { $env:PS2_GPU_SUBMIT_THREAD = '1' }
    }
    if ($WindowSize) { $env:PS2_WINDOW_SIZE = $WindowSize }
    if ($WideCamera) { $env:PS2_WIDE_CAMERA = "1" }
    $runnerArgs = @('--disc', $discUnix, '--game-dir', $player, '--no-record')
    if (!$Headless) { $runnerArgs += '--window' }
    if ($Fullscreen) { $runnerArgs += '--fullscreen' }
    if ($Widescreen -or $WideCamera) { $runnerArgs += '--widescreen' }
    $runnerArgs += if ($identity.video -eq 'PAL') { '--pal' } else { '--ntsc' }
    if (!$NoSave) {
        # The running game holds this lock. A second game would get no memory card and could not save.
        $card = Join-Path $player ("wrc-" + $identity.serial.ToLowerInvariant() + '.ps2')
        try {
            [IO.File]::Open("$card.lock", 'Open', 'ReadWrite', 'ReadWrite').Dispose()
        } catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
        } catch [IO.IOException] { throw 'The game is already running. Close it before you start it again.' }
        $runnerArgs += '--memcard', $card
    }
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
    # Start-Process interprets bracketed player and log paths as wildcards on Windows PowerShell.
    # Drain both pipes concurrently and keep the original UTF-8 bytes for diagnostics.
    $process = [Diagnostics.Process]::new()
    $stderr = $stdout = $null
    try {
        $info = $process.StartInfo
        $info.FileName = $runner
        $info.Arguments = $argLine -join ' '
        $info.WorkingDirectory = $player
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardError = $true
        $info.RedirectStandardOutput = $true
        $stderr = [IO.File]::Open($log, 'CreateNew', 'Write', 'ReadWrite')
        $stdout = [IO.File]::Open((Join-Path $logs "runner-$started.stdout.log"), 'CreateNew', 'Write', 'ReadWrite')
        [void]$process.Start()
        $errors = $process.StandardError.BaseStream.CopyToAsync($stderr)
        $output = $process.StandardOutput.BaseStream.CopyToAsync($stdout)
        $process.WaitForExit()
        [Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($errors, $output))
        $code = $process.ExitCode
    } finally {
        if ($stderr) { $stderr.Dispose() }
        if ($stdout) { $stdout.Dispose() }
        $process.Dispose()
    }
    if ($code) {
        Get-Content -LiteralPath $log -Tail 30 | Write-Host
        throw "The runner stopped with exit code $code."
    }
} catch {
    $failure = $_
    if ($DataDirectory -and $Mode -ne 'Inspect') {
        try {
            $folder = [IO.Directory]::CreateDirectory((Join-Path $DataDirectory 'logs')).FullName
            $path = Join-Path $folder 'last-launch-error.txt'
            [IO.File]::WriteAllLines($path, [string[]]@(
                [DateTime]::UtcNow.ToString('o'), $Mode, $failure.Exception.Message, $failure.ScriptStackTrace
            ))
            [Console]::Error.WriteLine("Launch error details saved in $path")
        } catch { [Console]::Error.WriteLine('Could not write the launch error log.') }
    }
    throw $failure
} finally {
    if ($backendStage -and [IO.Directory]::Exists($backendStage)) {
        try { [IO.Directory]::Delete($backendStage, $true) } catch { Write-Warning 'Could not remove the temporary sources. The next setup does.' }
    }
    if ($discHandle) { $discHandle.Dispose() }
    if ($lock) { $lock.Dispose() }
    foreach ($key in [Environment]::GetEnvironmentVariables('Process').Keys) {
        if (!$priorEnvironment.ContainsKey($key)) { [Environment]::SetEnvironmentVariable($key, $null, 'Process') }
    }
    foreach ($key in $priorEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($key, $priorEnvironment[$key], 'Process')
    }
}
