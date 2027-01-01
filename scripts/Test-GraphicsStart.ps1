# Which graphics API and which shader compiler does the game take on Windows, with and without Microsoft's DXC beside it? For a computer without a
# graphics card: Direct3D 12 then has Microsoft's software card (WARP), which the game itself refuses and this test allows.
# No disc, no game data. Downloads the tools and libraries that a player's setup downloads. The times say little about a real card.
param([Parameter(Mandatory = $true)][string]$BackendArchive,  # the pinned backend as a ZIP
      [string]$WorkFolder = (Join-Path ([IO.Path]::GetTempPath()) 'graphics-start'))
$ErrorActionPreference = 'Stop'
$run = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Run-Windows.ps1'))
$revision = [regex]::Match($run, "(?m)^\`$backendRevision = '([0-9a-f]+)'").Groups[1].Value
$hash = [regex]::Match($run, "(?m)^\`$archiveHash = '([0-9A-F]+)'").Groups[1].Value
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
if (!$revision -or (Get-FileHash -LiteralPath $archive).Hash -ne $hash) { throw 'The backend archive does not match the pinned snapshot.' }

. (Join-Path $PSScriptRoot 'Backend.ps1')
$work = [IO.Directory]::CreateDirectory($WorkFolder).FullName
$backend = Join-Path $work 'backend'
$sources = Expand-Backend $archive "ps2-native-recomp-$revision" (Join-Path $work 'stage')
Install-PatchedBackend (Get-Command git.exe | Select-Object -First 1).Source $sources (Join-Path (Split-Path -Parent $PSScriptRoot) 'patches') $backend
$tools = Join-Path $work 'tools'
# The five tools that a player's setup installs, without BusyBox: its server refuses GitHub's machines, and nothing here needs it.
$install = Join-Path $work 'install.ps1'
[IO.File]::WriteAllText($install, @'
param([string]$Script, [string]$Folder)
. $Script -Dir $Folder
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
New-Item -ItemType Directory -Force -Path $Dir, $archives | Out-Null
foreach ($tool in $tools) {
    if ($tool.Name -eq 'busybox') { continue }
    Write-Host $tool.Title
    Install-Tool $tool
}
'@)
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $install -Script (Join-Path $backend 'scripts/portable.ps1') -Folder $tools
if ($LASTEXITCODE) { throw 'The tools could not be installed.' }

function Invoke-Tool([string]$Program) {
    # Windows PowerShell takes the notes of native programs for errors.
    $ErrorActionPreference = 'Continue'
    & $Program @args 2>&1 | ForEach-Object { Write-Host $_.ToString() }
    if ($LASTEXITCODE) { throw "$(Split-Path -Leaf $Program) failed with $LASTEXITCODE." }
}
$env:PATH = "$tools\llvm-mingw\bin;$tools\cmake\bin;$tools\ninja;$tools\python;$tools\mingit\cmd;$tools\mingit\usr\bin;$env:SystemRoot\System32"  # as in a player's setup
$env:MSYSTEM = 'MINGW64'
foreach ($script in 'fetch_wgpu.sh', 'fetch_sdl2.sh', 'fetch_dxc.sh') {
    Invoke-Tool "$tools\mingit\usr\bin\bash.exe" "$($backend.Replace('\', '/'))/scripts/$script"
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Test-GraphicsStart.cpp') -Destination (Join-Path $backend 'tests/graphics_start.cpp')
[IO.File]::AppendAllText((Join-Path $backend 'CMakeLists.txt'), @'

add_executable(ps2graphicsstart EXCLUDE_FROM_ALL tests/graphics_start.cpp)
target_include_directories(ps2graphicsstart PRIVATE runtime/src "${PS2_WGPU_DIR}/include")
target_link_libraries(ps2graphicsstart PRIVATE ps2runtime synchronization)
target_link_options(ps2graphicsstart PRIVATE -static)
'@)
$build = Join-Path $work 'build'
Invoke-Tool "$tools\cmake\bin\cmake.exe" -S $backend -B $build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++
Invoke-Tool "$tools\cmake\bin\cmake.exe" --build $build --target ps2graphicsstart
$program = Join-Path $build 'ps2graphicsstart.exe'

function Assert([bool]$Condition, [string]$What) {
    if (!$Condition) { throw "FAILED: $What" }
    Write-Host "ok: $What"
}
# The log of one start, and how long it took. After the limit it is ended, and its log says how far it came.
function Start-Graphics([string]$Name, [int]$Limit, [hashtable]$Settings) {
    foreach ($variable in Get-ChildItem Env:PS2_*) { Remove-Item "Env:$($variable.Name)" }
    foreach ($key in $Settings.Keys) { Set-Item "Env:$key" $Settings[$key] }
    $log = Join-Path $work "$Name.log"
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $process = Start-Process -FilePath $program -WorkingDirectory $build -RedirectStandardError $log -RedirectStandardOutput "$log.out" -PassThru -NoNewWindow
    [void]$process.Handle  # else Windows PowerShell loses the exit code
    $ended = $process.WaitForExit($Limit * 1000)
    if (!$ended) { $process.Kill(); $process.WaitForExit() }
    $text = [IO.File]::ReadAllText($log)
    Write-Host "== $Name`: $(if ($ended) { "exit $($process.ExitCode)" } else { 'ended by the time limit' }) after $([Math]::Round($watch.Elapsed.TotalSeconds, 1)) s"
    Write-Host $text
    return $text
}
$allowed = @{ PS2_GPU_SOFTWARE_ADAPTER = '1' }
$dxc = Join-Path $backend 'third_party/dxc'
foreach ($name in 'dxcompiler.dll', 'dxil.dll') { Copy-Item -LiteralPath (Join-Path $dxc $name) -Destination $build }

$text = Start-Graphics 'with-dxc' 300 $allowed
Assert ($text -match '(?m)^\[gpu\] .+ on Direct3D 12\s*$') 'with DXC the game takes Direct3D 12'
Assert ($text -match 'Direct3D 12 shader compiler: DXC') 'and DXC compiles the shaders'
Assert ($text -match '\d+ shaders compiled in \d+ ms' -and $text -match 'graphics start: ready') 'the shaders of one resolution are ready'
Assert ($text -notmatch 'prepared [1-8]x programs|FAILED|\[gpu\] error') 'no other resolution is built before the start is over, and nothing failed'

foreach ($name in 'dxcompiler.dll', 'dxil.dll') { Remove-Item -LiteralPath (Join-Path $build $name) }
$text = Start-Graphics 'without-dxc' 600 $allowed
$vulkan = [regex]::Match($text, 'no adapter for Vulkan|Vulkan has only a software adapter|Vulkan: no instance|on Vulkan')
$old = [regex]::Match($text, 'on Direct3D 12')
Assert $vulkan.Success 'without DXC the game asks for Vulkan'
Assert (!$old.Success -or $vulkan.Index -lt $old.Index) 'before it takes Direct3D 12 with the old compiler'
if ($text -match 'on Vulkan') { Assert ($text -match 'graphics API: Vulkan') 'and says that it uses Vulkan' }
else { Assert ($text -match 'the old shader compiler can need minutes') 'and says that only the old compiler is left' }

$text = Start-Graphics 'refused' 120 @{}
Assert ($text -match 'graphics start: (no card|ready)') 'a normal start without a graphics card ends with an answer'
# A window whose pictures the helper thread shows (3x and more), with a message to it before each one.
Invoke-Tool "$tools\python\python.exe" -B (Join-Path $PSScriptRoot 'Test-HelperWait.py') $backend $build
Write-Host 'PASS'
exit 0
