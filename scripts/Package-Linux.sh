#!/usr/bin/env bash
set -euo pipefail

if (($# != 4)); then
    echo 'Usage: Package-Linux.sh BACKEND_ZIP OUTPUT_DIR APPIMAGETOOL X64_RUNTIME' >&2
    exit 2
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
version=$(sed -nE 's/^ *internal const string Version = "([0-9]+\.[0-9]+\.[0-9]+)";\r?$/\1/p' "$root/scripts/WrcRecomp.cs")
[[ -n "$version" ]] || { echo 'Cannot read the release version.' >&2; exit 3; }
backend=$(realpath -e -- "$1")
tool=$(realpath -e -- "$3")
runtime=$(realpath -e -- "$4")
printf '%s  %s\n' 4548f2b3354bb7cd10a42e93b1769ac4d21f69a1f22037f41a8b12a3c146dc4e "$backend" | sha256sum --check

mkdir -p -- "$2"
out=$(realpath -e -- "$2")
stage=$(mktemp -d -- "$out/.package.XXXXXXXX")
trap 'if [[ $stage == "$out"/.package.* && -d $stage && ! -L $stage ]]; then rm -rf -- "$stage"; fi' EXIT
app="$stage/AppDir"
mkdir -p -- "$app/support/patches"
install -m 755 -- "$root/scripts/AppRun" "$app/AppRun"
install -m 644 -- "$root/recomplauncher.json" "$app/recomplauncher.json"
install -m 644 -- "$root/store-art/icon.png" "$app/wrc-recomp.png"
ln -s -- wrc-recomp.png "$app/.DirIcon"
install -m 644 -- "$root/LICENSE" "$app/support/LICENSE"
install -m 644 -- "$backend" "$app/support/backend.zip"
install -m 644 -- "$root/scripts/"{Inspect-Disc.py,Warm-Stage.py,Vector-Programs.py,LinuxPortableTools.sh,LinuxCompiler.sh,linux-sdk.explicit} "$app/support"
install -m 644 -- "$root/patches/"*.patch "$root/patches/vu1-migration.diff" "$root/patches/LICENSE" "$app/support/patches"
mkdir -p -- "$app/support/third_party/gamecontrollerdb"
install -m 644 -- "$root/third_party/gamecontrollerdb/"{gamecontrollerdb.txt,LICENSE,COMMIT} "$app/support/third_party/gamecontrollerdb"
printf '%s\n' "$version" > "$app/support/version.txt"
cat > "$app/wrc-recomp.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=WRC: Rally Evolved Recomp
Exec=AppRun
Icon=wrc-recomp
Categories=Game;SportsGame;
Terminal=true
DESKTOP

base="WrcRecomp-v$version-Linux-x64"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --runtime-file "$runtime" "$app" "$stage/$base.AppImage"
tar -czf "$stage/$base.tar.gz" -C "$app" .
mkdir -- "$stage/unpacked" "$stage/image"
tar -xzf "$stage/$base.tar.gz" -C "$stage/unpacked"
(
    cd -- "$stage/image"
    "$stage/$base.AppImage" --appimage-extract >/dev/null
    diff -qr --no-dereference "$stage/unpacked" squashfs-root
)
[[ $(env -u APPIMAGE "$stage/unpacked/AppRun" --version) == "WRC: Rally Evolved Recomp $version" ]]
[[ $(APPIMAGE_EXTRACT_AND_RUN=1 "$stage/$base.AppImage" --version) == "WRC: Rally Evolved Recomp $version" ]]
(
    cd -- "$stage"
    sha256sum -- "$base.AppImage" "$base.tar.gz" > SHA256SUMS
)
mv -- "$stage/$base.AppImage" "$stage/$base.tar.gz" "$stage/SHA256SUMS" "$out/"
