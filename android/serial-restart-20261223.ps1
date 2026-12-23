# Preserve the reviewed plan. The default is an offline check only.
param(
    [switch]$Launch,
    [string]$Stage,
    [string]$Adb = 'adb',
    [int]$Port = 5038
)
$ErrorActionPreference='Stop'
$argsList=@(
    'toca3:normal','toca2:origins','toca3:origins',
    'toca2:position','toca3:position','toca2:entrynormal','toca2:bundle','toca3:bundle',
    'toca2:split','toca3:split','toca2:group','toca3:group',
    'toca2:fixed','toca3:fixed','toca2:recip','toca3:recip',
    'toca2:clip','toca3:clip','toca3:esum','toca2:place',
    'toca2:role','toca3:role','toca2:ram','toca3:ram','toca3:box',
    'toca2:burst','toca3:burst','toca2:matrix','toca3:matrix','toca2:unpack','toca2:leaf',
    'toca2:path1','toca3:path1','toca3:stream','toca3:unpack','toca2:grid','toca3:grid'
)
$reviews=[ordered]@{
    'toca3:normal'='6504dcf2f88ad59929a281567f67671de560872c9ba45f50d412c79791f3d8a2'
    'toca2:origins'='4a5da0a35ddbaa76698968495a1d263297dd7f30ea087ff5468eeedbcc608d18'
    'toca3:origins'='afce8d141ce720a4b22d34b51dc943af5e1fd736fbe39bd16c28710b81a9ea73'
    'toca2:split'='34af67ec5c17c1d7162d7a118c03a70e1ddcc59efdf35a8777ded1df1812bd3e'
    'toca3:split'='6e997af88e4b0c338116c6be3bf457ef96a2d85a56ff00ba02e434ca3274052c'
    'toca2:group'='e58708cbea11bb3ac882a597c88bff29497e77df86f23402a5f5d130901abb30'
    'toca3:group'='9284f276d6544f1d33381632126e5067edcb6664fc368e68786ab34a674fcf30'
    'toca2:unpack'='0ee6de80a73fe4ca65f916e508f0ecc7638b2b0c1453e032f76176aa8914f47f'
    'toca2:leaf'='91a6b94ecfefb597abcfd5c72b9d6fffc3d4a95f9ff14c58b14792a76ded7863'
}
$journal=Join-Path $PSScriptRoot '../local/android/serial-20261223-restart.jsonl'
if (Test-Path $journal) {throw 'Inspect the existing restart journal'}
$bindings=ConvertTo-Json -Compress $reviews
@'
import sys,json
sys.path.insert(0,sys.argv[1])
import toca_queue as queue
from run_pilot import HERE,REPOS
from pilot_manifest import file_hash
reviews=json.loads(sys.argv[2])
tasks=sys.argv[3:]
assert len(set(tasks))==len(tasks)==37 and len(reviews)==9 and set(reviews)<=set(tasks)
for task in tasks:
    game,variant=task.split(":")
    root=HERE.parents[1]/REPOS[game]/"local/android"
    log=queue.next_log(root,game,variant,reviews.get(task))
    assert not log.exists() and file_hash(log.parent/f"{game}-ordered.apk")==queue.builds()[variant][game]
    print(task,log.parent.name,log.name)
'@ | py -3 -B - $PSScriptRoot $bindings @argsList
if ($LASTEXITCODE -or !$Launch) { exit $LASTEXITCODE }
if (!$Stage -or !(Test-Path -LiteralPath $Stage -PathType Container)) {throw 'Missing private stage'}
foreach ($key in $reviews.Keys) { $argsList+=@('--reviewed',$key,$reviews[$key]) }
py -3 -B -u "$PSScriptRoot/toca_queue.py" @argsList --wait-memory --journal $journal --stage $Stage --adb $Adb --port $Port
exit $LASTEXITCODE
