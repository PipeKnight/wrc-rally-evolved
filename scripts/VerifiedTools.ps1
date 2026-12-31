# A virus scanner can hold the files of a folder for a moment. Windows does not move the folder then.
function Move-ToolFolder([string]$From, [string]$To) {
    for ($try = 1; ; $try++) {
        try { [IO.Directory]::Move($From, $To); return }
        catch [IO.IOException] { if ($try -ge 20) { throw } }
        catch [UnauthorizedAccessException] { if ($try -ge 20) { throw } }
        Start-Sleep -Milliseconds 500
    }
}

# Called under the game's setup lock. Never execute the cached installer or
# environment script on the strength of a ready marker alone.
function Initialize-VerifiedTools {
    param([string]$RootPath, [string]$Installer, [string]$LauncherAssembly,
          [switch]$ReadOnly, [switch]$AutoModellista, [switch]$Progress,
          [switch]$Play)  # the tidied tools are enough: a finished game only starts

    if (-not ('ToolIntegrity' -as [type])) {
        if ($LauncherAssembly) {
            # As bytes: .NET refuses to load a file by its path when Windows marked it as downloaded from the internet.
            [void][Reflection.Assembly]::Load([IO.File]::ReadAllBytes([IO.Path]::GetFullPath($LauncherAssembly)))
        } else {
            # As text: the C# compiler of Windows cannot open a path with letters of another language.
            Add-Type -TypeDefinition ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ToolIntegrity.cs')))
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
    $pending = @($tools | Where-Object { ![ToolIntegrity]::Matches((Join-Path $RootPath $_.Name), $_.Name, [bool]$Play) })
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
        $step = 0
        if ($Progress) {
            # With $ForApp the installer reports its bytes twice a second. Each hundredth of the whole and each tenth of a file goes to the launcher.
            $ForApp = $true
            $shown = @{ Text = '' }
            function Say([string]$text) {
                if ($text -notmatch '^@app download (\d+) (\d+)$') { if ($text -notlike '@app *') { Write-Host $text }; return }
                $part = [double]$Matches[1] / [double]$Matches[2]
                $line = 'progress {0} Downloading build tool {1} of {2}: {3}, {4} %' -f (
                    (0.05 + 0.1 * ($step - 1 + 0.8 * $part) / $pending.Count).ToString('0.00', [Globalization.CultureInfo]::InvariantCulture)),
                    $step, $pending.Count, $tool.Name, ([Math]::Floor($part * 10) * 10)
                if ($line -ne $shown.Text) { $shown.Text = $line; Write-Host $line }
            }
        }
        foreach ($tool in $pending) {
            $step++
            if ($Progress) {
                $at = (0.05 + 0.1 * ($step - 1) / $pending.Count).ToString('0.00', [Globalization.CultureInfo]::InvariantCulture)
                Write-Host "progress $at Downloading and unpacking build tool $step of $($pending.Count): $($tool.Name)"
            }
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
            $tidied = $false
            if ([IO.Directory]::Exists($old)) {
                $tidied = [ToolIntegrity]::Matches($old, $tool.Name, $true)
                $backup = "$old.invalid-$([Guid]::NewGuid().ToString('N'))"
                Move-ToolFolder $old $backup
                if (!$tidied) { Write-Host "Preserved previous folder at $backup" }
            }
            try { Move-ToolFolder $new $old }
            catch {
                if ($backup) { Move-ToolFolder $backup $old }
                throw
            }
            if ($tidied) {  # our own clean-up made it, so nothing in it is worth keeping
                try { [IO.Directory]::Delete($backup, $true) } catch { Write-Warning "Could not remove $backup" }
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
