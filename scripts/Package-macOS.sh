#!/usr/bin/env bash
# Package the same game-free sources and patches as the Linux release.
set -euo pipefail
[[ $(uname -sm) == 'Darwin arm64' ]]
archive=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
base=$2
version=$(basename "$archive" | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
[[ -n $version && $base =~ ^[a-zA-Z0-9]+$ ]]
target="$base-v$version-macOS-arm64"
stage=$(mktemp -d)
app="$stage/distribution/$base.app"
res="$app/Contents/Resources"
bin="$app/Contents/MacOS/$base"
mkdir -p "$res/tools" "$(dirname "$bin")" "$stage/mount" build/mac
tar -xzf "$archive" -C "$res"
[[ -f $res/AppRun && -f $res/recomplauncher.json ]]
# Neither the Linux compiler wrappers nor the AppImage desktop files are needed.
rm -f "$res"/{.DirIcon,*.desktop,*.svg} "$res/support"/{LinuxCompiler.sh,LinuxPortableTools.sh,linux-sdk.explicit}
sed -i '' -e '/source .*LinuxPortableTools.sh/d' -e 's/^[ ]*select_linux_tools$/    :/' \
    -e 's/linux-ps2-native-recomp/mac-ps2-native-recomp/g' -e 's/linux-runtime/mac-runtime/g' "$res/AppRun"
# Use the same inherited descriptor lock on macOS, where flock(1) is absent.
cat > "$res/tools/flock" <<'PY'
#!/usr/bin/env python3
import fcntl
import sys
flags = {"-n": fcntl.LOCK_EX | fcntl.LOCK_NB, "-u": fcntl.LOCK_UN}
try:
    fcntl.flock(int(sys.argv[-1]), flags.get(sys.argv[1], fcntl.LOCK_EX))
except BlockingIOError:
    sys.exit(1)
PY
chmod +x "$res/tools/flock"
bash -n "$res/AppRun"
test -x /opt/homebrew/bin/bash
test -x /opt/homebrew/opt/gnu-sed/libexec/gnubin/sed
test -x /opt/homebrew/opt/coreutils/libexec/gnubin/sha256sum
python3 - "$res" "$base" "$version" <<'PY'
import json, plistlib, sys
from pathlib import Path
res = Path(sys.argv[1])
base, version = sys.argv[2:]
name = json.loads((res / "recomplauncher.json").read_text())["name"]
(res.parent / "Info.plist").write_bytes(plistlib.dumps(dict(
    CFBundleExecutable=base, CFBundleName=name, CFBundlePackageType="APPL",
    CFBundleIdentifier="io.github.pipeknight." + base.lower(),
    CFBundleShortVersionString=version, CFBundleVersion=version,
    LSMinimumSystemVersion="15.0", NSHighResolutionCapable=True)))
PY
xcrun swiftc -O -target arm64-apple-macosx15.0 scripts/Launcher.swift -o "$bin"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
ln -s /Applications "$stage/distribution/Applications"
dmg="$PWD/build/mac/$target.dmg"
hdiutil create -quiet -volname "$base" -srcfolder "$stage/distribution" -format UDZO "$dmg"
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$stage/mount" "$dmg"
trap 'hdiutil detach -quiet "$stage/mount"' EXIT
exe="$stage/mount/$base.app/Contents/MacOS/$base"
lipo "$exe" -verify_arch arm64
python3 tests/achievements/check.py "$stage/mount/$base.app/Contents/Resources/support"
"$exe" --version | grep -F " $version"
"$exe" --help | grep -i 'disc'
hdiutil detach -quiet "$stage/mount"
trap - EXIT
(cd build/mac && shasum -a 256 "$target.dmg" > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
