[CmdletBinding()]
param(
    [string]$BackendArchive,
    [string]$Destination = (Join-Path (Split-Path -Parent $PSScriptRoot) 'build/windows-release-x64')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = 'ps2-native-recomp-157e1781de61c1b338986a8f6350024838c048f1.zip'
$archiveHash = '4548F2B3354BB7CD10A42E93B1769AC4D21F69A1F22037F41A8B12A3C146DC4E'
if (!$BackendArchive) { $BackendArchive = Join-Path $root "local/setup/$backend" }
$archive = (Resolve-Path -LiteralPath $BackendArchive).Path
if ((Get-FileHash -LiteralPath $archive).Hash -ne $archiveHash) {
    throw 'The packaged upstream archive does not match the pinned snapshot.'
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
    'support/scripts/Tidy-Build.py' = (Join-Path $PSScriptRoot 'Tidy-Build.py')
    'support/scripts/VectorPrograms.ps1' = (Join-Path $PSScriptRoot 'VectorPrograms.ps1')
    'support/recomplauncher.json' = (Join-Path $root 'recomplauncher.json')
    'support/LICENSE' = (Join-Path $root 'LICENSE')
    "support/sources/$backend" = $archive
}
foreach ($patch in Get-ChildItem -LiteralPath (Join-Path $root 'patches') -File) {
    $resources["support/patches/$($patch.Name)"] = $patch.FullName
}
foreach ($name in 'gamecontrollerdb.txt', 'LICENSE', 'COMMIT') {
    $resources["support/third_party/gamecontrollerdb/$name"] = Join-Path $root "third_party/gamecontrollerdb/$name"
}
$options = @('/nologo', '/optimize+', '/target:exe', '/platform:x64', '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', "/out:`"$candidate`"", "/win32icon:`"$(Join-Path $root 'store-art/icon.ico')`"")
foreach ($resource in $resources.GetEnumerator()) {
    $options += "/resource:`"$($resource.Value)`",$($resource.Key),private"
}
$options += '"' + (Join-Path $PSScriptRoot 'ToolIntegrity.cs') + '"'
$options += '"' + (Join-Path $PSScriptRoot 'GameFolder.cs') + '"'
$options += '"' + (Join-Path $PSScriptRoot 'SetupError.cs') + '"'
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
