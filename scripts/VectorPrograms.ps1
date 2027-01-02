# Compile the game's vector programs into the finished runner. Vector-Programs.py takes them from the disc and ends with 3 when it has
# written files. Nothing here may stop the setup: without them the game compiles its programs while playing, as before.
function Add-VectorPrograms {
    param(
        [Parameter(Mandatory)][string]$Python,
        [Parameter(Mandatory)][string]$Script,
        [Parameter(Mandatory)][string]$Bash,
        [Parameter(Mandatory)][string]$Stager,
        [Parameter(Mandatory)][string]$Backend,
        [Parameter(Mandatory)][string]$Disc,
        [Parameter(Mandatory)][string]$Game,
        [Parameter(Mandatory)][string]$Runner,
        [Parameter(Mandatory)][string]$Compiler,
        [switch]$Progress
    )

    # Windows PowerShell tags native stderr as non-terminating errors. The outer script stops at those.
    $ErrorActionPreference = 'Continue'
    & $Python -B -I $Script --disc $Disc --backend $Backend --game $Game 2>&1 | ForEach-Object { Write-Host $_.ToString() }
    if ($LASTEXITCODE -ne 3) { return }
    if ($Progress) { Write-Host 'progress 0.60 Compiling the vector programs' }
    $before = [IO.File]::ReadAllBytes($Runner)
    if ($env:PS2_PROGRESS) { $env:PS2_PROGRESS_SPAN = '60 14' }
    Push-Location -LiteralPath $Backend
    try {
        & $Bash scripts/port.sh $Game $Disc.Replace('\', '/') --native-only --no-explore 2>&1 | ForEach-Object { Write-Host $_.ToString() }
        $code = $LASTEXITCODE
        if (!$code) {
            & $Python -B -I $Stager --stage-runtime $Compiler $Runner 2>&1 | ForEach-Object { Write-Host $_.ToString() }
            $code = $LASTEXITCODE
        }
    } finally {
        Pop-Location
    }
    if ($code -or ![IO.File]::Exists($Runner)) {
        # A failed link removes the runner. The first one is good. The next setup tries again.
        [IO.File]::WriteAllBytes($Runner, $before)
        [IO.File]::Delete((Join-Path $Backend "games/$Game/.vector-programs"))
        Write-Host 'The vector programs were not built in. They are compiled while playing.'
    } else {
        & $Python -B -I $Script --backend $Backend --game $Game --built 2>&1 | ForEach-Object { Write-Host $_.ToString() }
    }
}
