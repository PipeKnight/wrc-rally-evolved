# Runs Add-VectorPrograms (VectorPrograms.ps1) with a made-up game: a small program that writes its memory as ps2run does, and a table that fits it.
# No disc, no game data, no compiler of the setup. Needs Windows PowerShell 5.1, Python and Git for Windows.
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -ErrorAction Stop).Source
$bash = Join-Path $env:ProgramFiles 'Git/usr/bin/bash.exe'
if (![IO.File]::Exists($bash)) { throw "No bash at $bash" }
. (Join-Path $PSScriptRoot 'VectorPrograms.ps1')

$work = Join-Path ([IO.Path]::GetTempPath()) ('vectors [' + [Guid]::NewGuid().ToString('N') + ']')  # a path with brackets, as some players have
$backend = Join-Path $work 'backend'
$runner = Join-Path $backend 'build/native-made-up/ps2run.exe'
$game = Join-Path $backend 'games/made-up'
$disc = Join-Path $work 'made up.iso'
foreach ($folder in (Split-Path $runner), $game, (Join-Path $backend 'scripts')) { [void][IO.Directory]::CreateDirectory($folder) }
[IO.File]::WriteAllText($disc, 'no disc')

# The runner: memory.bin beside it becomes the file that PS2_DUMP names. exit.txt beside it makes it fail.
$source = @'
using System; using System.IO;
class Runner { static int Main() {
    string here = AppDomain.CurrentDomain.BaseDirectory;
    if (File.Exists(Path.Combine(here, "exit.txt"))) return 5;
    File.Copy(Path.Combine(here, "memory.bin"), Environment.GetEnvironmentVariable("PS2_DUMP"));
    return 0; } }
'@
$built = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N') + '.exe')  # Add-Type takes no brackets
Add-Type -TypeDefinition $source -OutputAssembly $built -OutputType ConsoleApplication
[IO.File]::Copy($built, $runner)
[IO.File]::Delete($built)

# The step with a table for the made-up memory. The real script does the work.
$script = Join-Path $work 'step.py'
[IO.File]::WriteAllText($script, @"
import hashlib, importlib.util, struct, sys
spec = importlib.util.spec_from_file_location('vectors', r'$(Join-Path $PSScriptRoot 'Vector-Programs.py')')
vectors = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vectors)
memory = bytearray(0x4000)
def upload(at, target, size, value):
    memory[at:at + 4 + size] = struct.pack('<I', 0x4A000000 | (size // 8 & 255) << 16 | target // 8) + bytes([value]) * size
upload(0x100, 0, 248, 1)
upload(0x400, 248, 800, 2)
upload(0x1000, 0, 1600, 3)
upload(0x2000, 0, 1192, 4)
if sys.argv[1:] == ['--memory']:
    sys.stdout.buffer.write(memory)
    sys.exit(0)
vectors.TABLE = (0x100, 0x3000, hashlib.sha256(memory[0x100:0x3100]).hexdigest())
vectors.BASE, vectors.VU0_BASE, vectors.VU1 = 0x100, 0x1000, ((0x400, 800, '108'),)
vectors.VU0 = ((None, ('A_0000',)), (0x2000, ('B_0000',)))
sys.exit(vectors.main())
"@)
$memory = Join-Path (Split-Path $runner) 'memory.bin'
& $python -c "import subprocess, sys; open(sys.argv[2], 'wb').write(subprocess.run([sys.executable, sys.argv[1], '--memory'], stdout=subprocess.PIPE, check=True).stdout)" $script $memory
if ($LASTEXITCODE) { throw 'The made-up memory was not written.' }

# The build notes that it ran, and what it was given. broken.txt makes it remove the runner and fail, as a failed link does.
[IO.File]::WriteAllText((Join-Path $backend 'scripts/port.sh'), @'
echo "$*" >> calls.txt
echo "a note on stderr" >&2
if [ -f broken.txt ]; then rm -f "build/native-$1/ps2run.exe"; exit 1; fi
'@.Replace("`r", ''))
$stager = Join-Path $work 'stager.py'
[IO.File]::WriteAllText($stager, "import sys`nopen('staged.txt', 'w').write(' '.join(sys.argv[1:2]))`n")

$calls = Join-Path $backend 'calls.txt'
$stamp = Join-Path $game '.vector-programs'
function Invoke-Step {
    Remove-Item -LiteralPath $calls -ErrorAction SilentlyContinue
    # 6 is Write-Host's stream; anything the function returns by accident would be on 1
    $output = Add-VectorPrograms -Python $python -Script $script -Bash $bash -Stager $stager -Backend $backend -Disc $disc -Game 'made-up' `
        -Runner $runner -Compiler 'clang++' -Progress 6>&1
    $output | ForEach-Object { "  $_" } | Write-Host
    if ($ErrorActionPreference -ne 'Stop') { throw 'The step changed the error preference of its caller.' }
    return ,@($output | ForEach-Object { "$_" })
}
function Reset-Game {
    Remove-Item -LiteralPath $game -Recurse -Force
    [void][IO.Directory]::CreateDirectory($game)
}
function Assert([bool]$condition, [string]$what) {
    if (!$condition) { throw "Failed: $what" }
    Write-Host "ok: $what"
}
function Get-Built { if ([IO.File]::Exists($calls)) { @([IO.File]::ReadAllLines($calls)).Count } else { 0 } }

try {
    $hash = (Get-FileHash -LiteralPath $runner).Hash
    Write-Host '== success'
    $said = Invoke-Step
    Assert ((Get-Built) -eq 1) 'the game is built once more'
    Assert ([IO.File]::ReadAllText($calls) -like 'made-up *made up.iso --native-only --no-explore*') 'with the disc and the options of the first build'
    Assert ([IO.File]::Exists((Join-Path $game 'vu1/0000000000000400_0108.bin')) -and [IO.File]::Exists((Join-Path $game 'vu0/B_0000.bin'))) 'the programs are where the build looks'
    Assert ([IO.File]::Exists((Join-Path $backend 'staged.txt'))) 'the runner gets its libraries again'
    Assert (($said -join "`n") -match 'progress 0\.60') 'the launcher sees the progress'
    [void](Invoke-Step)
    Assert ((Get-Built) -eq 0) 'a second setup does not build again'

    Write-Host '== closed during the second build'
    Reset-Game
    & $python -B -I $script --disc $disc --backend $backend --game 'made-up' | Write-Host
    Assert ($LASTEXITCODE -eq 3 -and [IO.File]::Exists($stamp)) 'the programs are taken, and the setup ends here'
    [void](Invoke-Step)
    Assert ((Get-Built) -eq 1) 'the next setup builds them in'
    [void](Invoke-Step)
    Assert ((Get-Built) -eq 0) 'and the one after it does not'

    Write-Host '== wrong checksum'
    Reset-Game
    $good = [IO.File]::ReadAllBytes($memory)
    $other = [byte[]]$good.Clone()
    $other[0x3000] = $other[0x3000] -bxor 1
    [IO.File]::WriteAllBytes($memory, $other)
    $said = Invoke-Step
    Assert ((Get-Built) -eq 0) 'an unknown version is not built again'
    Assert (($said -join "`n") -match 'version of the game is not known') 'and the setup says why'
    Assert (![IO.Directory]::Exists((Join-Path $game 'vu1'))) 'nothing is written'
    [IO.File]::WriteAllBytes($memory, $good)

    Write-Host '== the step fails'
    Reset-Game
    [IO.File]::WriteAllText((Join-Path (Split-Path $runner) 'exit.txt'), '')
    $said = Invoke-Step
    Assert ((Get-Built) -eq 0 -and ![IO.File]::Exists($stamp)) 'the setup goes on, and the next one tries again'
    Assert (($said -join "`n") -match 'compiled while playing') 'and says what that means'
    [IO.File]::Delete((Join-Path (Split-Path $runner) 'exit.txt'))

    Write-Host '== the second build fails'
    [IO.File]::WriteAllText((Join-Path $backend 'broken.txt'), '')
    $said = Invoke-Step
    Assert ((Get-Built) -eq 1 -and ![IO.File]::Exists($stamp)) 'the build was tried, and the next setup tries again'
    Assert ((Get-FileHash -LiteralPath $runner).Hash -eq $hash) 'the runner of the first build is back'
    Assert (($said -join "`n") -match 'not built in') 'and the setup says so'
    Write-Host 'PASS'
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
exit 0  # The broken build above left its exit code, and GitHub would take it for ours.
