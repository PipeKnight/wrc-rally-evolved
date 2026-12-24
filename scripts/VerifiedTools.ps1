# Called under the game's setup lock. Never execute the cached installer or
# environment script on the strength of a ready marker alone.
function Initialize-VerifiedTools {
    param([string]$RootPath, [string]$Installer, [string]$LauncherAssembly,
          [switch]$ReadOnly, [switch]$AutoModellista)

    if (-not ('ToolIntegrity' -as [type])) {
        if ($LauncherAssembly) {
            [void][Reflection.Assembly]::LoadFile([IO.Path]::GetFullPath($LauncherAssembly))
        } else {
            Add-Type -LiteralPath (Join-Path $PSScriptRoot 'ToolIntegrity.cs')
        }
    }
    $RootPath = [IO.Path]::GetFullPath($RootPath)
    [ToolIntegrity]::CheckRoot($RootPath)
    $bootstrap = if ($AutoModellista) { '20feaa08a9ea36d27435024649c14c6f783a72bdbbaf8f526b07116e7cd022ed' }
                 else { 'e7c27f50767b82e80936dd106b282300f69984a8338ca4ad6b69cd7ecafd8100' }
    if (![ToolIntegrity]::TextMatches($Installer, $bootstrap)) {
        throw 'Portable installer integrity check failed. Restore the original launcher support files.'
    }
    $scriptPath = $Installer
    if ($PSVersionTable.PSVersion.Major -le 5) { $scriptPath = [Management.Automation.WildcardPattern]::Escape($Installer) }
    . $scriptPath -Dir $RootPath
    $environmentPath = Join-Path $RootPath 'env.ps1'
    $environmentHash = '85227866814312eef494664396e8829f18ecaedc6ff7db11e53a87c74a967dfc'
    $environmentOK = $AutoModellista -or [ToolIntegrity]::TextMatches($environmentPath, $environmentHash)
    $pending = @($tools | Where-Object { ![ToolIntegrity]::Matches((Join-Path $RootPath $_.Name), $_.Name) })
    if (!$pending.Count -and $environmentOK) { return }
    if ($ReadOnly) {
        throw 'Missing or damaged portable tools. Run --prepare for managed tools or restore the custom toolchain.'
    }

    [ToolIntegrity]::CheckRoot($archives)
    [void][IO.Directory]::CreateDirectory($archives)
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
    # Install-Tool only sees a fresh private destination. Retain the original
    # downloads folder and the upstream SHA-256 checks and retry logic.
    $Dir = Join-Path $RootPath ('.verify-' + [Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($Dir)
    $scratch = Join-Path $Dir '.unpack'
    try {
        foreach ($tool in $pending) {
            Write-Host "Restoring $($tool.Name) from its verified archive"
            try { Install-Tool $tool }
            catch {
                if ($_.Exception.Message -notlike 'tar.exe could not unpack *') { throw }
                $NoTar = $true
                Install-Tool $tool
            }
            $new = Join-Path $Dir $tool.Name
            if (![ToolIntegrity]::Matches($new, $tool.Name)) { throw "Invalid extracted $($tool.Name) files." }
            $old = Join-Path $RootPath $tool.Name
            $backup = $null
            if ([IO.Directory]::Exists($old)) {
                $backup = "$old.invalid-$([Guid]::NewGuid().ToString('N'))"
                [IO.Directory]::Move($old, $backup)
                Write-Host "Preserved previous folder at $backup"
            }
            try { [IO.Directory]::Move($new, $old) }
            catch {
                if ($backup) { [IO.Directory]::Move($backup, $old) }
                throw
            }
        }
        if (!$environmentOK) {
            Write-EnvFiles
            $fresh = Join-Path $Dir 'env.ps1'
            if (![ToolIntegrity]::TextMatches($fresh, $environmentHash)) { throw 'Unexpected environment script.' }
            if ([IO.File]::Exists($environmentPath)) {
                [IO.File]::Replace($fresh, $environmentPath, "$environmentPath.invalid-$([Guid]::NewGuid().ToString('N'))")
            } else { [IO.File]::Move($fresh, $environmentPath) }
        }
    } finally {
        if ([IO.Directory]::Exists($Dir)) { [IO.Directory]::Delete($Dir, $true) }
    }
}
