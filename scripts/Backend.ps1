# Once this version is ready: removes the sources and builds of other versions. Only folders with our own names, directly in the setup folder, and
# never through a link. One that is in use stays until the next setup.
function Remove-OldBackends([string]$SetupFolder, [string]$Current) {
    foreach ($folder in [IO.Directory]::GetDirectories($SetupFolder)) {
        $name = [IO.Path]::GetFileName($folder)
        if ($name -eq [IO.Path]::GetFileName($Current) -or $name -cnotmatch '^(ps2-native-recomp-[0-9a-f]{40}-[0-9a-f]{12}|\.old-[0-9a-f]{32})$') { continue }
        try {
            if (([IO.File]::GetAttributes($folder) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
            $marker = Join-Path $folder 'PIPEKNIGHT'
            if (![IO.File]::Exists($marker) -or ([IO.File]::GetAttributes($marker) -band [IO.FileAttributes]::ReparsePoint)) { continue }
            $id = [IO.File]::ReadAllLines($marker)
            if ($id.Length -ne 2 -or $id[0] -cne 'wrc-rally-evolved' -or $id[1] -cnotmatch '^[0-9a-f]{40}$') { continue }
            if (!$name.StartsWith('.') -and !$name.StartsWith("ps2-native-recomp-$($id[1])-")) { continue }
            $gone = $folder
            if (!$name.StartsWith('.')) {
                $gone = Join-Path $SetupFolder ('.old-' + [Guid]::NewGuid().ToString('N'))
                [IO.Directory]::Move($folder, $gone)
            }
            try { [IO.Directory]::Delete($gone, $true) }
            catch [UnauthorizedAccessException] {
                # Windows PowerShell can report access denied after removing a junction.
                # Finish only if this marked directory is now empty.
                [IO.Directory]::Delete($gone, $false)
            }
        } catch { Write-Warning 'The files of an older version are still in use. The next setup removes them.' }
    }
}
