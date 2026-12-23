# Attach an offline reader to one running serial queue. Only a journal write
# or the exit of that exact process wakes it; the reader never opens ADB.
param(
    [Parameter(Mandatory)][int]$QueuePid,
    [Parameter(Mandatory)][string]$Journal,
    [Parameter(Mandatory)][string]$Stage
)
$ErrorActionPreference = 'Stop'
$file = Get-Item -LiteralPath $Journal
$queue = Get-Process -Id $QueuePid
$cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$QueuePid").CommandLine
if ($cmd -notmatch 'toca_queue\.py' -or $cmd -match '--leased-task' -or !$cmd.Contains($file.Name)) {
    throw 'Expected the parent of the selected journal'
}
$watch = [IO.FileSystemWatcher]::new($file.DirectoryName,$file.Name)
$watch.NotifyFilter = [IO.NotifyFilters]::Size
function Read-CompletedTasks {
    py -3 -B -u "$PSScriptRoot/toca_review.py" --journal $file.FullName --stage $Stage
    if ($LASTEXITCODE) { throw "Review failed: $LASTEXITCODE" }
}
try {
    $null = Register-ObjectEvent $watch Changed -SourceIdentifier ReviewWrite
    $null = Register-ObjectEvent $watch Error -SourceIdentifier ReviewFailure
    $null = Register-ObjectEvent $queue Exited -SourceIdentifier QueueExit
    $queue.EnableRaisingEvents = $true
    $watch.EnableRaisingEvents = $true
    Read-CompletedTasks
    while (!$queue.HasExited) {
        $eventRecord = Wait-Event
        Remove-Event -EventIdentifier $eventRecord.EventIdentifier
        if ($eventRecord.SourceIdentifier -eq 'QueueExit') { break }
        if ($eventRecord.SourceIdentifier -eq 'ReviewFailure') { throw 'Journal observer failed' }
        if ($eventRecord.SourceIdentifier -eq 'ReviewWrite') { Read-CompletedTasks }
    }
    Read-CompletedTasks
}
finally {
    foreach ($name in 'ReviewWrite','ReviewFailure','QueueExit') {
        Unregister-Event -SourceIdentifier $name -ErrorAction SilentlyContinue
    }
    $watch.Dispose()
    $queue.Dispose()
}
