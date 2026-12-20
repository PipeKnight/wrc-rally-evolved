set -eu
game=$1
case "$game" in
rre) label='R: Racing Evolution'; id=SLUS_207.21;;
toca2) label='TOCA Race Driver 2'; id=SLES_526.38;;
toca3) label='TOCA Race Driver 3'; id=SLUS_211.82;;
wrc) label='WRC: Rally Evolved'; id=SCES_532.47;;
sega) label='Sega Rally 2006'; id=SLPM_662.12;;
*) exit 2;;
esac
umask 077
jar=${ANDROID_JAR:-$PWD/android-35/android.jar}
case "$game" in
rre) repo=r-racing-evolution;;
toca2) repo=toca-race-driver-2;;
toca3) repo=toca-race-driver-3;;
wrc) repo=wrc-rally-evolved;;
sega) repo=sega-rally-2006;;
esac
art=${PILOT_REPOS:-$src/../..}/$repo/local/android/launcher-icon.png
res=packages/$game/res/mipmap-nodpi
mkdir -p "$res"
test -s "$art" || { echo "Missing RecompLauncher icon for $repo" >&2;exit 1; }
cp "$art" "$res/pilot_icon.png"
mkdir -p packages/$game/{classes,dex}
if [ ! -e private.p12 ];then
 test ! -e private.pass || { echo 'Existing password without keystore, check staging directory' >&2; exit 1; }
 openssl rand -hex 32 > private.pass
 keytool -genkeypair -keystore private.p12 -alias pilot -keyalg RSA -keysize 3072 -validity 3650 -storepass:file private.pass -dname "CN=Local Android Pilot"
fi
key=$PWD/private.p12; pw=$PWD/private.pass
cd packages/$game
cat >AndroidManifest.xml <<EOF
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.pipeknight.$game.pilot" android:versionCode="4" android:versionName="0.0.4-local">
  <uses-sdk android:minSdkVersion="28" android:targetSdkVersion="35"/>
  <instrumentation android:name="org.pipeknight.mobile.Probe" android:targetPackage="org.pipeknight.$game.pilot"/>
  <application android:appCategory="game" android:icon="@mipmap/pilot_icon" android:roundIcon="@mipmap/pilot_icon" android:allowBackup="false" android:extractNativeLibs="true" android:label="$label Pilot" android:theme="@android:style/Theme.Material.NoActionBar.Fullscreen">
    <activity android:name="org.pipeknight.mobile.Pilot" android:screenOrientation="landscape" android:configChanges="orientation|screenSize|keyboardHidden|keyboard|navigation|uiMode|screenLayout|smallestScreenSize" android:exported="true">
      <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
    </activity>
  </application>
</manifest>
EOF
native32=false
if [[ ( $game == wrc && ${PILOT_OVERLAY_RASTER:-control} == native32 ) || ( $game != wrc && ${PILOT_RASTER:-control} == native32 ) ]]; then native32=true;fi
hasgpu=false
if [ -n "${PILOT_WGPU:-}" ]; then hasgpu=true;fi
echo "package org.pipeknight.mobile; final class BuildDisc {static final boolean VULKAN=$hasgpu;static final boolean NATIVE32=$native32;static final String ID=\"$id\";}" > BuildDisc.java
python3 - "$src/pilot-routes.json" "$game" <<'DRIVE'
import json,sys
routes=json.load(open(sys.argv[1]))
game=sys.argv[2]
steps=routes[game]["steps"]
# Hand control to the player before the long accelerator hold.
if steps[-1][1]<100 or steps[-1][2]!=16384:
    raise ValueError("review scripted start")
bench=[int(i) for row in steps for i in row]
steps[-1][1]=12 if game=="wrc" else 0
until=dict(wrc=13650,sega=9800,rre=5500,toca2=5650,toca3=4500)[game]
with open("Drive.java","w") as out:
    print("package org.pipeknight.mobile; final class Drive {",file=out)
    print("static final int[] BENCH={"+",".join(map(str,bench))+"};",file=out)
    print("static final int LIMIT="+str(routes[game]["limit"])+";",file=out)
    print("static final int UNTIL="+str(until)+";",file=out)
    print("static final int[] STEPS={"+",".join(str(int(i)) for row in steps for i in row)+"};}",file=out)
DRIVE
javac --release 11 -encoding UTF-8 -classpath "$jar" -d classes "$src/Pilot.java" "$src/Probe.java" BuildDisc.java Drive.java
d8 --lib "$jar" --min-api 28 --output dex classes/org/pipeknight/mobile/*.class
aapt2 compile --no-crunch --dir res -o resources.zip
aapt2 link -I "$jar" --manifest AndroidManifest.xml -o base.apk resources.zip
python3 - <<'PY'
from zipfile import ZipFile,ZIP_DEFLATED
from pathlib import Path
import os
with ZipFile("base.apk","a",compression=ZIP_DEFLATED,compresslevel=2) as z:
 z.write("dex/classes.dex","classes.dex")
 for abi in os.environ.get("PACKAGE_ABIS","arm64-v8a").split():
  if abi not in ("arm64-v8a","x86_64"): raise ValueError(abi)
  z.write(Path("lib")/abi/"libpilot.so")
PY
zipalign -f 4 base.apk aligned.apk
apksigner sign --ks "$key" --ks-pass file:"$pw" --v4-signing-enabled false --out "$game.apk" aligned.apk
apksigner verify --verbose "$game.apk"
zipalign -c 4 "$game.apk"
aapt dump badging "$game.apk" |grep -E 'package:|native-code:|launchable-activity'
unzip -p "$game.apk" 'res/mipmap*/pilot_icon.png' | cmp - res/mipmap-nodpi/pilot_icon.png
sha256sum "$game.apk"
