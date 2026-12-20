[CmdletBinding()]
param(
 [string]$Adb="$env:USERPROFILE\Tools\android-sdk\platform-tools\adb.exe",
 [int]$Port=5037,
 [ValidateSet('rre','toca2','toca3','wrc','sega')][string[]]$Games=@('rre','toca2','toca3','wrc','sega'),
 [switch]$TestLaunch,
 [switch]$TestDisc,
 [switch]$Install
)
$ErrorActionPreference='Stop'
$root=(Get-Item -LiteralPath "$PSScriptRoot\..\..").FullName
$projects=@{rre='r-racing-evolution';toca2='toca-race-driver-2';toca3='toca-race-driver-3';wrc='wrc-rally-evolved';sega='sega-rally-2006'}
function Invoke-PhysicalPilot {
 $lines=& $Adb -P $Port -d @args
 if($LASTEXITCODE){throw "USB device command failed. Check USB authorization and use one physical device."}
 $lines
}
foreach($game in $Games){
 $apk=Join-Path $root "$($projects[$game])\local\android\$game-android-arm64.apk"
 if(!(Test-Path -LiteralPath $apk)){throw "Missing APK for $game"}
 Write-Host "$game $((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash)"
}
if(!$Install -and !$TestLaunch -and !$TestDisc){return}
if((Invoke-PhysicalPilot get-state) -ne 'device'){throw 'Not authorized'}
if((Invoke-PhysicalPilot shell getprop ro.kernel.qemu) -eq '1'){throw 'Use a physical device'}
if((Invoke-PhysicalPilot shell getprop ro.product.cpu.abilist) -notmatch 'arm64-v8a'){throw 'Requires ARM64'}
if([int](Invoke-PhysicalPilot shell getprop ro.build.version.sdk) -lt 28){throw 'Requires Android 9 or later'}
foreach($game in $Games){
 $apk=Join-Path $root "$($projects[$game])\local\android\$game-android-arm64.apk"
 $pkg="org.pipeknight.$game.pilot"
 if($Install){
  $result=Invoke-PhysicalPilot install -r $apk
  if($result -notcontains 'Success'){throw "$game install failed: $result"}
  Write-Host "$game installed"
 }
 if($TestLaunch -or $TestDisc){
  $activity="$pkg/org.pipeknight.mobile.Pilot"
  if($TestDisc){
   Invoke-PhysicalPilot shell test -s "/sdcard/Android/data/$pkg/files/Disc.iso"
   $output=Invoke-PhysicalPilot shell am start -W -S -n $activity --ez qa true
  }else{
   $output=Invoke-PhysicalPilot shell am start -W -n $activity
  }
  if(!($output -match 'Status: ok')){throw "$game activity did not start"}
  Start-Sleep -Seconds 3
  $pidText=Invoke-PhysicalPilot shell pidof $pkg
  $focused=(Invoke-PhysicalPilot shell dumpsys window | Select-String 'mCurrentFocus') -match [regex]::Escape($pkg)
  if(!$pidText -or !$focused){throw "$game not in foreground. Check the phone."}
  if(!$TestDisc){
   Write-Host "$game foreground process $pidText. This does not confirm disc boot."
   continue
  }
  $deadline=[DateTime]::UtcNow.AddSeconds(50)
  $progress=$false
  do {
   $records=Invoke-PhysicalPilot logcat -d "--pid=$pidText" -s PS2Pilot:I
   if($records -match 'PS2Pilot: halt '){throw "$game halted"}
   $points=@(foreach($row in $records){
    if($row -match 'PS2Pilot: frame (\d+) shapes (\d+)'){
     [pscustomobject]@{Field=[long]$Matches[1];Shapes=[long]$Matches[2]}
    }
   })
   if($points.Count -ge 2 -and $points[-1].Field -ge 300 -and
      $points[-1].Field -gt $points[-2].Field -and $points[-1].Shapes -gt $points[-2].Shapes){
    $progress=$true
    break
   }
   Start-Sleep -Seconds 2
  }while([DateTime]::UtcNow -lt $deadline)
  if(!$progress){throw "$game no graphics progress within 50 seconds"}
  Write-Host "$game boot smoke test reached field $($points[-1].Field) with $($points[-1].Shapes) primitives. Check visible output separately."
 }
}
