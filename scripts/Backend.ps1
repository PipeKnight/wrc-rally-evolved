# The patched sources of the runtime. Their folder is named after the backend archive and the patches, so a version with other patches gets a folder
# of its own and never touches the one before. AppRun and Run-PreparedWindows.py form the name in the same way.

# The first 12 digits of a SHA-256 over the archive's hash and the lines "HASH  NAME" of all patches, sorted by name.
function Get-BackendName([string]$ArchiveHash, [string]$PatchFolder) {
    $names = [string[]]@([IO.Directory]::GetFiles($PatchFolder, '*.patch') | ForEach-Object { [IO.Path]::GetFileName($_) })
    if (!$names.Count) { throw 'The patches are missing. Restore the original launcher support files.' }
    [Array]::Sort($names, [StringComparer]::Ordinal)
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $text = $ArchiveHash.ToLowerInvariant() + "`n"
        foreach ($name in $names) {
            $hash = $sha.ComputeHash([IO.File]::ReadAllBytes((Join-Path $PatchFolder $name)))
            $text += [BitConverter]::ToString($hash).Replace('-', '').ToLowerInvariant() + "  $name`n"
        }
        $key = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($text))).Replace('-', '').ToLowerInvariant()
    } finally { $sha.Dispose() }
    return 'backend-' + $key.Substring(0, 12)
}

function Test-BackendFiles([string]$Folder) {
    foreach ($file in 'scripts/port.sh','scripts/portable.ps1','CMakeLists.txt','host/window.cpp','runtime/src/system.cpp') {
        if (![IO.File]::Exists((Join-Path $Folder $file))) { return $false }
    }
    return $true
}

# Unpacks the verified archive into a private folder beside the real one and returns the sources in it.
function Expand-Backend([string]$Zip, [string]$Name, [string]$Stage) {
    [void][IO.Directory]::CreateDirectory($Stage)
    $tar = Join-Path $env:SystemRoot 'System32\tar.exe'
    $sources = Join-Path $Stage $Name
    if ([IO.File]::Exists($tar)) {
        try {
            & $tar -xmf $Zip -C $Stage
            if ($LASTEXITCODE -eq 0 -and (Test-BackendFiles $sources)) { return $sources }
        } catch {
            Write-Warning $_.Exception.Message
        }
    }
    Write-Warning 'Retrying the verified backend ZIP with .NET.'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $retry = Join-Path $Stage 'zip'
    [IO.Compression.ZipFile]::ExtractToDirectory($Zip, $retry)
    $sources = Join-Path $retry $Name
    if (!(Test-BackendFiles $sources)) { throw 'The extracted backend is incomplete.' }
    return $sources
}

# Applies all patches in the private folder. Only complete sources get the real name.
function Install-PatchedBackend([string]$Git, [string]$Sources, [string]$PatchFolder, [string]$Target) {
    $names = [string[]]@([IO.Directory]::GetFiles($PatchFolder, '*.patch') | ForEach-Object { [IO.Path]::GetFileName($_) })
    [Array]::Sort($names, [StringComparer]::Ordinal)
    foreach ($name in $names) {
        & $Git -C $Sources apply --no-index (Join-Path $PatchFolder $name)
        if ($LASTEXITCODE) { throw "Could not apply $name to the pinned backend." }
    }
    if ([IO.Directory]::Exists($Target)) {
        $saved = Join-Path ([IO.Path]::GetDirectoryName($Target)) ('incomplete-' + [IO.Path]::GetRandomFileName())
        [IO.Directory]::Move($Target, $saved)
        Write-Warning "Preserved the incomplete backend in $saved"
    }
    # A virus scanner can hold new files for a moment.
    for ($try = 1; ; $try++) {
        try { [IO.Directory]::Move($Sources, $Target); return }
        catch [IO.IOException] { if ($try -ge 10) { throw } }
        catch [UnauthorizedAccessException] { if ($try -ge 10) { throw } }
        Start-Sleep -Milliseconds 500
    }
}

# Once this version is ready: removes the sources and builds of other versions. Only folders with our own names, directly in the setup folder, and
# never through a link. One that is in use stays until the next setup.
function Remove-OldBackends([string]$SetupFolder, [string]$Current) {
    foreach ($folder in [IO.Directory]::GetDirectories($SetupFolder)) {
        $name = [IO.Path]::GetFileName($folder)
        if ($name -eq [IO.Path]::GetFileName($Current) -or $name -cnotmatch '^(ps2-native-recomp-[0-9a-f]{40}|backend-[0-9a-f]{12}|\.old-[0-9a-f]{32}|\.stage-[0-9a-z]{8}\.[0-9a-z]{3})$') { continue }
        try {
            if (([IO.File]::GetAttributes($folder) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
            $gone = $folder
            if (!$name.StartsWith('.')) {
                $gone = Join-Path $SetupFolder ('.old-' + [Guid]::NewGuid().ToString('N'))
                [IO.Directory]::Move($folder, $gone)
            }
            [IO.Directory]::Delete($gone, $true)
        } catch { Write-Warning 'The files of an older version are still in use. The next setup removes them.' }
    }
}
