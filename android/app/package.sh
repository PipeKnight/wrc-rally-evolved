# Sourced by build.sh after a successful native link. All packaging inputs are explicit.
number=$version-$flavor
if [[ $flavor == release ]]; then number=$version; else package=$package.$flavor; fi
mode=Interpreter
if [[ -n ${translations:-} ]]; then mode="Offline EE + VU"; fi
if [[ -n ${renderer:-} ]]; then mode="$mode · Ordered Vulkan"; fi
keydir=$out/signing
if [[ ${GITHUB_ACTIONS:-} == true ]]; then keydir=$work/signing; fi
if mkdir "$keydir" 2>/dev/null; then
    openssl rand -hex 32 > "$keydir/password"
    keytool -genkeypair -keystore "$keydir/key.p12" -storetype PKCS12 \
        -alias android -keyalg RSA -keysize 3072 -validity 3650 \
        -storepass:file "$keydir/password" -dname "CN=Android $flavor build"
fi
test -s "$keydir/key.p12" && test -s "$keydir/password" || { echo "Incomplete local signing directory" >&2; exit 1; }
cd "$work"
mkdir -p res/mipmap-nodpi classes dex assets
label=$title icon="$repo/store-art/icon.png"
if [[ ! -s $icon ]]; then icon="$repo/packaging/icon.png"; fi
# On a phone a player sees one app per game, by its plain name. What is only for tests says so in its name and on its icon.
if [[ $flavor == preview ]]; then label="$title preview"; fi
if [[ $flavor == bench ]]; then
    label="TEST $title"
    java -Djava.awt.headless=true "$shared/interactive/bench/TestIcon.java" "$icon" res/mipmap-nodpi/driver.png
else cp "$icon" res/mipmap-nodpi/driver.png; fi
cat "$repo/LICENSE" "$engine/LICENSE" "$engine/runtime/src/ipu/NOTICE" \
    "$ndk/toolchains/llvm/prebuilt/linux-x86_64/NOTICE" > assets/NOTICE.txt
printf '\nTouch controls from GT3 Revisited\n' >> assets/NOTICE.txt
cat "$shared/touch/gt3/LICENSE" >> assets/NOTICE.txt
printf '\nlibchdr 0.3.0 with LZMA SDK, miniz, zstd and dr_flac\n' >> assets/NOTICE.txt
cat "$chdr/LICENSE.txt" "$chdr"/deps/lzma-*/LICENSE "$shared/disc/NOTICE" >> assets/NOTICE.txt
printf '\nwgpu-native 29.0.1.1 and wgpu (MIT)\nCopyright (c) 2021, 2025 The gfx-rs developers\n' >> assets/NOTICE.txt
sed -n '/^Permission is hereby granted/,$p' "$engine/LICENSE" >> assets/NOTICE.txt
# The empty memory card of a new installation, made by the backend's own formatter. A gzip file; the name keeps every packer from unpacking it.
python3 -B "$engine/scripts/mcformat.py" card.ps2 --date "2026-01-01 00:00:00"
gzip -9 -n < card.ps2 > assets/card.bin
cat >AndroidManifest.xml <<EOF
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="$package"
          android:versionCode="$code" android:versionName="$number">
  <uses-sdk android:minSdkVersion="28" android:targetSdkVersion="35"/>
  <application android:allowBackup="false" android:extractNativeLibs="false" android:appCategory="game"
               android:icon="@mipmap/driver" android:label="$label"
               android:theme="@android:style/Theme.Material.NoActionBar.Fullscreen">
    <activity android:name="org.pipeknight.mobile.Driver" android:screenOrientation="landscape" android:launchMode="singleTask"
              android:configChanges="orientation|screenSize|keyboardHidden|keyboard|navigation|uiMode|screenLayout|smallestScreenSize"
              android:exported="true">
      <intent-filter>
        <action android:name="android.intent.action.MAIN"/>
        <category android:name="android.intent.category.LAUNCHER"/>
      </intent-filter>
    </activity>
  </application>
</manifest>
EOF
about="$discs · $mode\nExperimental build. Slowdowns and audio gaps are expected."
if [[ $flavor == release ]]; then about="Version $number · needs your own disc as an ISO or CHD: $discs.\nEach edition of the game keeps its own saves."; fi
cat >BuildDisc.java <<EOF
package org.pipeknight.mobile;
final class BuildDisc {
    static final String ABOUT = "$about", VERSION = "$number";
    static final boolean BENCH = ${bench:-false}, HALF = ${half:?};   // HALF: every second picture unless the player changes it
}
EOF
javac --release 11 -encoding UTF-8 -classpath "$jar" -d classes "$src/Driver.java" "$src/Discs.java" "$src/NewCard.java" "$shared/touch/TouchView.java" BuildDisc.java
java -cp classes "$src/NewCardTest.java" assets/card.bin
java -cp classes "$src/DiscTest.java" "$elf_sha"
d8 --lib "$jar" --min-api 28 --output dex classes/org/pipeknight/mobile/*.class
aapt2 compile --no-crunch --dir res -o resources.zip
aapt2 link -I "$jar" --manifest AndroidManifest.xml -A assets -o base.apk resources.zip
python3 - "$abi" <<'PY'
import sys, zipfile
with zipfile.ZipFile("base.apk", "a") as apk:
    apk.write("dex/classes.dex", "classes.dex")
    apk.write("libdriver.so", f"lib/{sys.argv[1]}/libdriver.so")
PY
zipalign -P 16 -f 4 base.apk aligned.apk
apk="$name-Android-$abi-$flavor.apk"
apksigner sign --ks "$keydir/key.p12" --ks-pass "file:$keydir/password" \
    --v1-signing-enabled false --v4-signing-enabled false --out "$apk" aligned.apk
apksigner verify --verbose --print-certs "$apk" | tee signature.txt
grep -Eq '^Verified using v3 scheme .*: true' signature.txt
zipalign -P 16 -c 4 "$apk"
aapt dump badging "$apk" > badging.txt
grep -F "package: name='$package' versionCode='$code' versionName='$number'" badging.txt
grep -F "launchable-activity: name='org.pipeknight.mobile.Driver'" badging.txt
grep -Fx "sdkVersion:'28'" badging.txt
grep -Fx "targetSdkVersion:'35'" badging.txt
grep -Fx "native-code: '$abi'" badging.txt
if grep -E '^uses-permission|^application-debuggable|^instrumentation' badging.txt; then exit 1; fi
python3 -B "$src/verify.py" "$apk" "$abi" "$flavor" ordered "${translations:+register_mobile_vu}"
sha256sum "$apk" > "$apk.sha256"
mv "$apk" "$apk.sha256" "$out/"
cd "$out"
sha256sum -c "$apk.sha256"
echo "$out/$apk"
