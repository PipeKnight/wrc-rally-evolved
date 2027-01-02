# Windows refuses PowerShell scripts unless it is told otherwise. The start program tells it for its own process only, and PowerShell notes that in a
# variable, which the setup must not clear with the others: the scripts after that step would be refused on every PC with the setting Windows comes with.
# 0.2.27 to 1.0.4 did, and the setup ended there. Asks for the permission of the process, so it says the same whatever this computer allows.
# No disc, no game data, no tools. Needs Windows PowerShell 5.1.
param([Parameter(Mandatory = $true)][string]$BackendArchive)  # the pinned backend as a ZIP
$ErrorActionPreference = 'Stop'
$script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Run-Windows.ps1'))
$from = $script.IndexOf('    & $environment -Quiet')
$to = $script.IndexOf('    $discUnix = ')
if ($from -lt 0 -or $to -lt $from) { throw 'The step of Run-Windows.ps1 is not where this test looks for it.' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $BackendArchive).Path)
try {
    $entry = @($zip.Entries | Where-Object { $_.FullName -match '^[^/]+/scripts/portable\.ps1$' })
    if ($entry.Count -ne 1) { throw 'The backend has no scripts/portable.ps1.' }
    $reader = New-Object IO.StreamReader($entry[0].Open())
    try { $portable = $reader.ReadToEnd() } finally { $reader.Dispose() }
} finally { $zip.Dispose() }
$made = [regex]::Match($portable, "(?s)\`$envPs1 = @'\r?\n(.*?)\r?\n'@")
if (!$made.Success) { throw 'scripts/portable.ps1 does not make env.ps1 as before.' }
$folder = [IO.Directory]::CreateDirectory((Join-Path ([IO.Path]::GetTempPath()) "script-policy-$PID")).FullName
try {
    [IO.File]::WriteAllText((Join-Path $folder 'env.ps1'), $made.Groups[1].Value)
    [IO.File]::WriteAllText((Join-Path $folder 'step.ps1'), "`$environment = Join-Path `$PSScriptRoot 'env.ps1'`r`n" + $script.Substring($from, $to - $from) +
        "`r`n`"left: `$env:WRC_TEST_LEFT`"`r`n`"policy: `$(Get-ExecutionPolicy -Scope Process)`"`r`n")
    $env:WRC_TEST_LEFT = 'not cleared'
    $said = @(& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy RemoteSigned -File (Join-Path $folder 'step.ps1'))
    if ($LASTEXITCODE -or $said -notcontains 'left: ') { throw "The step did not clear the variables: $said" }
    if ($said -notcontains 'policy: RemoteSigned') { throw "FAILED: the setup loses the permission to run its own scripts: $said" }
    Write-Host 'ok: the setup clears the variables and keeps the permission to run its own scripts'
} finally {
    Remove-Item -Path Env:WRC_TEST_LEFT -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $folder -Recurse -Force
}
