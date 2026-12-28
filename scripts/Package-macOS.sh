#!/usr/bin/env bash
# Package the same game-free sources and patches as the Linux release.
set -Eeuo pipefail
trap 'echo "Package-macOS.sh: line $LINENO failed with $?: $BASH_COMMAND" >&2' ERR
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
rm -f "$res"/{.DirIcon,*.desktop,*.svg,*.png} "$res/support"/{LinuxCompiler.sh,LinuxPortableTools.sh,linux-sdk.explicit}
cp store-art/icon.icns "$res/AppIcon.icns"
iconutil -c iconset -o "$stage/AppIcon.iconset" "$res/AppIcon.icns"  # fails if macOS cannot read the icon
sed -i '' -e '/source .*LinuxPortableTools.sh/d' -e 's/^[ ]*select_linux_tools$/    :/' \
    -e 's/linux-ps2-native-recomp/mac-ps2-native-recomp/g' -e 's/linux-backend/mac-backend/g' -e 's/linux-runtime/mac-runtime/g' "$res/AppRun"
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
    CFBundleExecutable=base, CFBundleName=name, CFBundlePackageType="APPL", CFBundleIconFile="AppIcon",
    CFBundleIdentifier="io.github.pipeknight." + base.lower(),
    CFBundleShortVersionString=version, CFBundleVersion=version,
    LSMinimumSystemVersion="15.0", NSHighResolutionCapable=True)))
PY
xcrun swiftc -O -target arm64-apple-macosx15.0 scripts/Launcher.swift -o "$bin"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
ln -s /Applications "$stage/distribution/Applications"
dmg="$PWD/build/mac/$target.dmg"
# The tool fails at times on a busy machine, and a second attempt succeeds. Without -quiet it says why.
for try in 1 2 3; do
    if hdiutil create -ov -volname "$base" -srcfolder "$stage/distribution" -format UDZO "$dmg"; then break; fi
    echo "hdiutil could not create the disk image, attempt $try of 3" >&2
    if (( try == 3 )); then exit 1; fi
    sleep 10
done
hdiutil attach -nobrowse -readonly -mountpoint "$stage/mount" "$dmg"
trap 'hdiutil detach -quiet "$stage/mount"' EXIT
exe="$stage/mount/$base.app/Contents/MacOS/$base"
lipo "$exe" -verify_arch arm64
# Verify that RecompLauncher can prepare and start the mounted app with the same save directory.
python3 - "$stage/mount/$base.app" <<'PY'
import json
import sys
from pathlib import Path
bundle = Path(sys.argv[1])
profile = json.loads((bundle / "Contents/Resources/recomplauncher.json").read_text())
for step in ("prepare", "start"):
    command = profile[step]
    args = command["args"]
    if bundle.name not in command["program"] or args[args.index("--data-dir") + 1] != "{data}":
        sys.exit(f"RecompLauncher {step} must target {bundle.name} and use the managed data directory")
if "{data}/*.ps2" not in profile["saves"]:
    sys.exit("RecompLauncher must back up the memory cards in its data directory")
PY
python3 tests/achievements/check.py "$stage/mount/$base.app/Contents/Resources/support"
"$exe" --version | grep -F " $version"
"$exe" --help | grep -i 'disc'
# Exercise the packaged Swift entry point and patch stack without a game.
python3 - "$exe" "$stage" <<'PY'
from pathlib import Path
import subprocess
import sys
exe = Path(sys.argv[1])
root = Path(sys.argv[2]) / "Upgrade [test]"
support = exe.parents[1] / "Resources"
settings = dict(line.split("=", 1) for line in (support / "AppRun").read_text().splitlines()
                if line.startswith(("revision=", "runner_revision=")))
cache = root / "setup"
prefix = "mac-ps2-native-recomp-" + settings["revision"]
old = cache / prefix
old.mkdir(parents=True)
marker = old / "previous"
marker.write_text("unchanged")
disc = root / "invalid [disc].iso"
disc.write_bytes(bytes(2048 * 32))
import hashlib
digest = hashlib.sha256((support / "support/backend.zip").read_bytes()).hexdigest()
current = cache / (prefix + "-" + digest[:12] + "-" + settings["runner_revision"])
source = current / "host/window.cpp"
stamp = None
for attempt in range(2):
    run = subprocess.run([exe, "--inspect-disc", "--setup-dir", cache, "--data-dir",
                          root / "data", "--disc", disc], capture_output=True, text=True, timeout=120)
    if run.returncode != 1 or "no primary volume descriptor at sector 16" not in run.stderr:
        raise SystemExit(f"Unexpected inspection result {run.returncode} {run.stderr[-800:]}")
    assert "g_audio_start_frames" in source.read_text()
    if "SegaRally" in exe.name:
        assert "const bool stalled = overdue_push" in (current / "host/stretch.cpp").read_text()
    now = (source.stat().st_ino, source.stat().st_mtime_ns)
    assert stamp is None or now == stamp
    stamp = now
    assert marker.read_text() == "unchanged"
    assert not list(cache.glob(".*-stage.*"))
print("Mounted upgrade and repeat inspection passed")
PY
hdiutil detach -quiet "$stage/mount"
trap - EXIT
# RecompLauncher reads its profile beside the signed app at the ZIP root.
cp "$res/recomplauncher.json" "$stage/distribution/"
(cd "$stage/distribution" && /usr/bin/zip -qry "../$target.zip" "$base.app" recomplauncher.json)
ditto -x -k "$stage/$target.zip" "$stage/unpacked"
unpacked="$stage/unpacked/$base.app"
cmp "$stage/unpacked/recomplauncher.json" "$unpacked/Contents/Resources/recomplauncher.json"
codesign --verify --strict "$unpacked"
"$unpacked/Contents/MacOS/$base" --version | grep -F " $version"
cp "$stage/$target.zip" build/mac/
(cd build/mac && shasum -a 256 "$target.dmg" "$target.zip" > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
