#!/usr/bin/env bash
# Recheck the APK downloaded from a specific Actions run, without any build workspace.
set -euo pipefail
[[ $1 =~ ^[23]$ && $2 =~ ^[0-9]+$ ]]
cd "$(realpath -e "${3:?pass the game repository root}")"
source android/game.env
[[ $package == "org.pipeknight.toca$1" ]]
export TMPDIR=${TMPDIR:-$PWD/local/android-build}
export PATH="$ANDROID_BUILD_TOOLS:$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export JAVA_TOOL_OPTIONS="-Xmx192m -XX:ActiveProcessorCount=2"
run=ci-$2
target=$PWD/local/android-build/$run
cd "$target"
apk="$name-Android-arm64-v8a-preview.apk"
test "$(find . -maxdepth 1 -type f | wc -l)" = 2
test "$(cat "$apk.sha256")" = "$(sha256sum "$apk")"
sha256sum "$apk"
apksigner verify --verbose --print-certs "$apk" > verification.txt
grep -E '^Verified using v3 scheme .*: true|^Signer #1 certificate SHA-256' verification.txt
grep -Eq '^Verified using v3 scheme .*: true' verification.txt
zipalign -P 16 -c 4 "$apk"
aapt dump badging "$apk" > manifest.txt
grep -F "package: name='$package.preview' versionCode='1' versionName='0.1.0-preview'" manifest.txt
grep -Fx "sdkVersion:'28'" manifest.txt
grep -Fx "targetSdkVersion:'35'" manifest.txt
grep -Fx "native-code: 'arm64-v8a'" manifest.txt
grep -F "launchable-activity: name='org.pipeknight.mobile.Driver'" manifest.txt
if grep -E '^uses-permission|^application-debuggable|^instrumentation' manifest.txt; then exit 1; fi
scratch=$(mktemp -d "$TMPDIR/verify.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
cd "$scratch"
unzip -p "$target/$apk" lib/arm64-v8a/libdriver.so > libdriver.so
llvm-nm -D --defined-only libdriver.so > exports
llvm-readelf -l libdriver.so | grep " LOAD "
python3 -B - "$target/$apk" "$target/../../../store-art/icon.png" "$boot" "$elf_sha" <<'PY'
from pathlib import Path
import re,struct,sys,zipfile
apk,png,boot,digest=sys.argv[1:]
with zipfile.ZipFile(apk) as z:
    so="lib/arm64-v8a/libdriver.so"
    icon="res/mipmap-nodpi-v4/driver.png"
    assert sorted(z.namelist())==sorted(["AndroidManifest.xml","assets/NOTICE.txt","classes.dex","resources.arsc",so,icon])
    assert z.testzip() is None and z.read(icon)==Path(png).read_bytes()
    assert z.getinfo(so).compress_type==zipfile.ZIP_STORED
    elf=z.read(so)
    assert struct.unpack_from("<HH",elf,16)==(3,183)
    off,=struct.unpack_from("<Q",elf,32)
    stride,n=struct.unpack_from("<HH",elf,54)
    loads=[struct.unpack_from("<IIQQQQQQ",elf,off+i*stride) for i in range(n)]
    loads=[h for h in loads if h[0]==1]
    assert loads and all(h[7]>=16384 and (h[2]-h[3])%16384==0 for h in loads)
    exports=Path("exports").read_text()
    assert set(re.findall(r"Java_org_pipeknight_mobile_Driver_(\w+)",exports))=={"boot","screen","state","input"}
    assert not any(name in exports for name in ("register_generated_code","register_mobile_vu","register_leaf_vu"))
    assert b"PS2_INTERP_RANGE" in elf
    print("Ordered Vulkan renderer:", "ordered_draw" in exports)
    assert boot.encode() in elf and digest.encode() in z.read("classes.dex")
    print("Verified downloaded preview: contents, icon, boot revision, native ABI, JNI, interpreter and alignment")
PY
