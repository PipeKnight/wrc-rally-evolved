[CmdletBinding()]
param(
    [string]$BackendArchive,
    [string]$Destination = (Join-Path (Split-Path -Parent $PSScriptRoot) 'build/windows-release-x64')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = 'ps2-native-recomp-4814ac0986bfa44f2387a50639f03c59c9d61b11.zip'
$archiveHash = 'C50FF722B0A6B61B921B216CF4EF4073CD0ECDD56B85B740C84486452027757D'
if (!$BackendArchive) {
    $BackendArchive = Join-Path $root "local/setup/$backend"
    if (!(Test-Path -LiteralPath $BackendArchive -PathType Leaf)) {
        & py -3 (Join-Path $PSScriptRoot 'ps2nr_sdk.py') $BackendArchive
        if ($LASTEXITCODE) { throw 'ps2nr SDK export failed.' }
    }
}
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
if ((Get-FileHash -LiteralPath $archive).Hash -ne $archiveHash) {
    throw 'The packaged ps2nr SDK does not match the pinned snapshot.'
}
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
$output = [IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($Destination)).FullName
$exeName = 'WrcRecomp-Windows-x64.exe'
$exe = Join-Path $output $exeName
$stage = [IO.Directory]::CreateDirectory((Join-Path $output ('.wrc-build-' + [Guid]::NewGuid().ToString('N')))).FullName
$candidate = Join-Path $stage $exeName
$response = Join-Path $stage 'compile.rsp'
$resources = [ordered]@{
    'support/scripts/Backend.ps1' = (Join-Path $PSScriptRoot 'Backend.ps1')
    'support/scripts/VerifiedTools.ps1' = (Join-Path $PSScriptRoot 'VerifiedTools.ps1')
    'support/scripts/Run-Windows.ps1' = (Join-Path $PSScriptRoot 'Run-Windows.ps1')
    'support/scripts/Inspect-Disc.py' = (Join-Path $PSScriptRoot 'Inspect-Disc.py')
    'support/scripts/Run-PreparedWindows.py' = (Join-Path $PSScriptRoot 'Run-PreparedWindows.py')
    'support/scripts/Warm-Stage.py' = (Join-Path $PSScriptRoot 'Warm-Stage.py')
    'support/scripts/Warm-Card.py' = (Join-Path $PSScriptRoot 'Warm-Card.py')
    'support/scripts/Shader-Compiler.py' = (Join-Path $PSScriptRoot 'Shader-Compiler.py')
    'support/scripts/Vector-Programs.py' = (Join-Path $PSScriptRoot 'Vector-Programs.py')
    'support/scripts/VectorPrograms.ps1' = (Join-Path $PSScriptRoot 'VectorPrograms.ps1')
    'support/recomplauncher.json' = (Join-Path $root 'recomplauncher.json')
    'support/LICENSE' = (Join-Path $root 'LICENSE')
    "support/sources/$backend" = $archive
}
$resources['support/patches/LICENSE'] = Join-Path $root 'patches/LICENSE'
foreach ($name in 'gamecontrollerdb.txt', 'LICENSE', 'COMMIT') {
    $resources["support/third_party/gamecontrollerdb/$name"] = Join-Path $root "third_party/gamecontrollerdb/$name"
}
$options = @('/nologo', '/optimize+', '/target:exe', '/platform:x64', '/reference:System.Windows.Forms.dll', "/out:`"$candidate`"", "/win32icon:`"$(Join-Path $root 'store-art/icon.ico')`"")
foreach ($resource in $resources.GetEnumerator()) {
    $options += "/resource:`"$($resource.Value)`",$($resource.Key),private"
}
$options += '"' + (Join-Path $PSScriptRoot 'ToolIntegrity.cs') + '"'
$options += '"' + (Join-Path $PSScriptRoot 'WrcRecomp.cs') + '"'
try {
    [IO.File]::WriteAllLines($response, [string[]]$options, [Text.Encoding]::UTF8)
    & $compiler "@$response"
    if ($LASTEXITCODE) { throw 'The Windows launcher did not build.' }
    if ([IO.File]::Exists($exe)) { [IO.File]::Replace($candidate, $exe, [NullString]::Value, $true) }
    else { [IO.File]::Move($candidate, $exe) }
} finally {
    [IO.File]::Delete($response)
    [IO.File]::Delete($candidate)
    [IO.Directory]::Delete($stage)
}
$version = & $exe --version
if ($LASTEXITCODE -or $version -notmatch 'Recomp ([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?)$') {
    throw 'The version of the portable launcher is unavailable.'
}
$zip = Join-Path $output "WrcRecomp-v$($Matches[1])-Windows-x64.zip"
$profile = Join-Path $output 'recomplauncher.json'
Copy-Item -LiteralPath (Join-Path $root 'recomplauncher.json') -Destination $profile -Force
Compress-Archive -LiteralPath @($exe, $profile) -DestinationPath $zip -Force
$checksums = foreach ($asset in $exe, $zip) {
    $sha = (Get-FileHash -LiteralPath $asset).Hash.ToLowerInvariant()
    "$sha  $(Split-Path -Leaf $asset)"
}
[IO.File]::WriteAllText((Join-Path $output 'SHA256SUMS'), ($checksums -join "`n") + "`n")
Write-Output $exe, $zip
