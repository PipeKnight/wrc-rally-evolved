[CmdletBinding()]
param(
    [string]$BackendArchive,
    [string]$Destination = (Join-Path (Split-Path -Parent $PSScriptRoot) 'build/windows-preview-x64')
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
$stamp = Join-Path $output ('.wrc-build-' + [Guid]::NewGuid().ToString('N'))
$resources = [ordered]@{
    'support/scripts/Run-Windows.ps1' = (Join-Path $PSScriptRoot 'Run-Windows.ps1')
    'support/scripts/Inspect-Disc.py' = (Join-Path $PSScriptRoot 'Inspect-Disc.py')
    'support/recomplauncher.json' = (Join-Path $root 'recomplauncher.json')
    'support/LICENSE' = (Join-Path $root 'LICENSE')
    "support/sources/$backend" = $archive
}
foreach ($patch in Get-ChildItem -LiteralPath (Join-Path $root 'patches') -File) {
    $resources["support/patches/$($patch.Name)"] = $patch.FullName
}
$options = @('/nologo', '/optimize+', '/target:exe', '/platform:x64', '/reference:System.Windows.Forms.dll', "/out:`"$stamp.exe`"")
foreach ($resource in $resources.GetEnumerator()) {
    $options += "/resource:`"$($resource.Value)`",$($resource.Key),private"
}
$options += '"' + (Join-Path $PSScriptRoot 'WrcRecomp.cs') + '"'
try {
    [IO.File]::WriteAllLines("$stamp.rsp", [string[]]$options, [Text.Encoding]::UTF8)
    & $compiler "@$stamp.rsp"
    if ($LASTEXITCODE) { throw 'The Windows launcher did not build.' }
    if ([IO.File]::Exists($exe)) { [IO.File]::Replace("$stamp.exe", $exe, [NullString]::Value, $true) }
    else { [IO.File]::Move("$stamp.exe", $exe) }
} finally {
    [IO.File]::Delete("$stamp.rsp")
    [IO.File]::Delete("$stamp.exe")
}
$version = & $exe --version
if ($LASTEXITCODE -or $version -notmatch 'Recomp ([0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?)$') {
    throw 'The version of the portable launcher is unavailable.'
}
$zip = Join-Path $output "WrcRecomp-v$($Matches[1])-Windows-x64.zip"
$profile = Join-Path $output 'recomplauncher.json'
Copy-Item -LiteralPath (Join-Path $root 'recomplauncher.json') -Destination $profile -Force
Compress-Archive -LiteralPath @($exe, $profile) -DestinationPath $zip -Force
foreach ($asset in $exe, $zip) {
    $sha = (Get-FileHash -LiteralPath $asset).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText("$asset.sha256", "$sha  $(Split-Path -Leaf $asset)`n")
    Write-Output $asset
}
