# The setup of Run-Windows.ps1 with a made-up disc, up to its last line, in a folder whose name has letters of several languages.
# WITHOUT BUSYBOX: its site refuses GitHub's machines, and this test respects that. In a copy of the scripts, BusyBox is taken off the list of tools, and
# the backend's own switch PS2_SHARED_RUNTIME=0 builds the runtime inside the game's folder, which needs no cksum. One question is answered with nothing:
# cxx.sh asks stat for the age of the compiler, and without any stat it ends without a word. Everything
# else is the player's way: the same functions, downloads, checksums, Python, CMake, translator, compiler and linker, the output in a pipe.
# NOT TESTED HERE: the download and check of BusyBox, the hard link to the disc image (ln), the shared folder of the runtime (cksum),
# the remembered age of the compiler (stat). The tool check comes out of the finished EXE, as for a player; the EXE itself is not started.
param([Parameter(Mandatory = $true)][string]$BackendArchive, [Parameter(Mandatory = $true)][string]$Folder,
      [Parameter(Mandatory = $true)][string]$Exe)
$ErrorActionPreference = 'Stop'
$checkout = Split-Path -Parent $PSScriptRoot
$Folder = (New-Item -ItemType Directory -Force $Folder).FullName
$support = Join-Path $Folder 'support'
New-Item -ItemType Directory "$support/third_party" | Out-Null
Copy-Item -Recurse "$checkout/scripts", "$checkout/patches", "$checkout/recomplauncher.json", "$checkout/LICENSE" $support
Copy-Item -Recurse "$checkout/third_party/gamecontrollerdb" "$support/third_party"

function Edit-Copy([string]$Name, [string]$Old, [string]$New) {
    $path = Join-Path $support "scripts/$Name"
    $bytes = [IO.File]::ReadAllBytes($path)
    $mark = $bytes.Length -gt 2 -and $bytes[0] -eq 0xEF
    $text = [IO.File]::ReadAllText($path)
    if ($text.Split([string[]]@($Old), 'None').Count -ne 2) { throw "$Name has changed, this test does not find its place: $Old" }
    [IO.File]::WriteAllText($path, $text.Replace($Old, $New), (New-Object Text.UTF8Encoding $mark))
}
Edit-Copy 'VerifiedTools.ps1' '$pending = @($tools | Where-Object { ![ToolIntegrity]' '$pending = @($tools | Where-Object { $_.Name -ne ''busybox'' -and ![ToolIntegrity]'
Edit-Copy 'Run-Windows.ps1' "-Keep 'MSYSTEM'," "-Keep 'PS2_SHARED_RUNTIME', 'BASH_ENV', 'MSYSTEM',"
$leaveOut = Join-Path ([IO.Path]::GetTempPath()) 'without-busybox.sh'  # outside the folder with letters
[IO.File]::WriteAllText($leaveOut, "stat() { :; }`n")
$env:BASH_ENV = $leaveOut.Replace('\', '/')
$env:PS2_SHARED_RUNTIME = '0'
Write-Host 'THIS TEST LEAVES BUSYBOX OUT: not downloaded, no other copy. "stat" answers nothing. The runtime is built inside the game''s folder instead of a shared one.'

$disc = Join-Path $Folder 'made-up disc.iso'
python -X utf8 -B "$checkout/scripts/Check-FinishedExe.py" none --disc-only $disc
if ($LASTEXITCODE) { throw 'No made-up disc.' }
$data = Join-Path $Folder 'recompdata'
$shell = "$env:SystemRoot/System32/WindowsPowerShell/v1.0/powershell.exe"
$env:PSModulePath = $null  # the one of PowerShell 7 is of no use to 5.1
$ErrorActionPreference = 'Continue'
$said = @(& $shell -NoProfile -ExecutionPolicy RemoteSigned -File "$support/scripts/Run-Windows.ps1" -LauncherAssembly (Resolve-Path -LiteralPath $Exe).Path -Disc $disc -Mode Prepare -DataDirectory $data `
    -SetupDirectory "$data/cache/setup" -BackendArchive (Resolve-Path -LiteralPath $BackendArchive).Path 2>&1 | ForEach-Object { $line = "$_"; Write-Host $line; $line })
$code = $LASTEXITCODE
$ErrorActionPreference = 'Stop'

$wrong = 0
function Test-That([bool]$Condition, [string]$What) {
    if ($Condition) { Write-Host "ok    $What" } else { Write-Host "WRONG $What"; $script:wrong++ }
}
Write-Host '== Result, without BusyBox =='
$setup = "$data/cache/setup"
Test-That (@($said -match '^Restoring ').Count -eq 5) 'five of six tools downloaded, checked and unpacked'
Test-That (!(Test-Path -LiteralPath "$setup/portable/busybox")) 'BusyBox is not there'
Test-That (@(Get-ChildItem -LiteralPath $setup -Recurse -Filter eerecomp.exe).Count -gt 0) 'CMake and the compiler built the translator'
Test-That (@(Get-ChildItem -Path "$([Management.Automation.WildcardPattern]::Escape($setup))/backend-*/generated/*/*.cpp").Count -gt 0) 'the program of the disc was translated'
Test-That (@(Get-ChildItem -LiteralPath $setup -Recurse -Filter ps2run.exe).Count -gt 0) 'the game was compiled and linked'
Test-That ($code -eq 0 -and @($said -match '^progress 1\.0 ').Count -eq 1) "the setup came to its last line, exit code $code"
Test-That (@($said -match 'codec can|UnicodeDecodeError|UnicodeEncodeError|command not found').Count -eq 0) 'no trouble with letters and no missing command in the output'
Write-Host '== The tools after the clean-up =='
$portable = (Resolve-Path -LiteralPath "$setup/portable").Path
$installer = @(Get-ChildItem -Path "$([Management.Automation.WildcardPattern]::Escape($setup))/backend-*/scripts/portable.ps1")[0].FullName
& "$portable/python/python.exe" -B -I -c "import runpy, pathlib, sys; sys.exit(not runpy.run_path(sys.argv[1])['tidy_tools'](pathlib.Path(sys.argv[2])))" "$support/scripts/Tidy-Build.py" $portable
Test-That ($LASTEXITCODE -eq 0 -and !(Test-Path -LiteralPath "$portable/cmake") -and !(Test-Path -LiteralPath "$portable/mingit") -and !(Test-Path -LiteralPath "$portable/.tidy")) 'the tools for building are gone'
$late = Join-Path $Folder 'late.cpp'
[IO.File]::WriteAllText($late, "#include <immintrin.h>`n#include <cmath>`n#include <vector>`nextern `"C`" __declspec(dllexport) int late(int n) { std::vector<float> v(n, 4.0f); float s = 0; for (float x : v) s += std::sqrt(x); return int(s); }`n")
& "$portable/llvm-mingw/bin/clang++.exe" -std=c++20 -O2 -shared $late -o "$late.dll"
Test-That ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath "$late.dll")) 'the compiler that is left compiles a library'
$check = Join-Path $Folder 'check.ps1'
[IO.File]::WriteAllText($check, @'
param($Script, $Portable, $Installer, $Exe, [switch]$Play, [switch]$ReadOnly)
$ErrorActionPreference = 'Stop'
. ([scriptblock]::Create([IO.File]::ReadAllText($Script)))
try { Initialize-VerifiedTools $Portable $Installer $Exe -Play:$Play -ReadOnly:$ReadOnly; 'accepted' } catch { "refused: $($_.Exception.Message)" }
'@)
function Ask([string[]]$How = @()) {
    $lines = @(& $shell -NoProfile -ExecutionPolicy RemoteSigned -File $check -Script "$support/scripts/VerifiedTools.ps1" -Portable $portable -Installer $installer -Exe (Resolve-Path -LiteralPath $Exe).Path @How 2>&1 | ForEach-Object { "$_" })
    $lines | Select-Object -Last 12 | Write-Host
    return $lines
}
$ErrorActionPreference = 'Continue'
$lines = Ask '-Play', '-ReadOnly'
Test-That ($lines -contains 'accepted' -and @($lines -match '^Restoring ').Count -eq 0) 'a finished game starts with what is left'
$lines = Ask '-ReadOnly'
Test-That (@($lines -match '^refused').Count -eq 1) 'a build does not accept it'
$lines = Ask
Test-That ($lines -contains 'accepted' -and @($lines -match '^Restoring ').Count -eq 4) 'a build fetches the four tools again'
Test-That (@(Get-ChildItem -LiteralPath $portable -Directory | Where-Object Name -like '*.invalid-*').Count -eq 0) 'and the tidied compiler does not stay beside the new one'
$ErrorActionPreference = 'Stop'
if ($wrong) {
    foreach ($name in 'last-launch-error.txt', 'last-build-error.txt') {
        Write-Host "== $name"
        if (Test-Path -LiteralPath "$data/logs/$name") { Get-Content -LiteralPath "$data/logs/$name" -Encoding UTF8 -Tail 60 | Write-Host } else { Write-Host 'not there' }
    }
    foreach ($log in Get-ChildItem -LiteralPath $setup -Recurse -Include 'ninja.log', 'cmake.log', 'CMakeConfigureLog.yaml' -ErrorAction SilentlyContinue) {
        Write-Host "== $($log.FullName.Substring($Folder.Length))"
        Get-Content -LiteralPath $log.FullName -Encoding UTF8 -Tail 40 | Write-Host
    }
    exit 1
}
