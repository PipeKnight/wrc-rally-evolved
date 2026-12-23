#!/usr/bin/env bash
# Only local disc-derived inputs. Discard intermediate ARM objects after linking the archive.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
game=${1:?Tokyo pilot id}
case "$game" in txrz|txrd2|txrd|txr3) ;; *) exit 2;; esac
export PATH="$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export base=$PWD
test -s engine/runtime/include/ps2/generated.hpp
tmp=$(mktemp -d "$PWD/tokyo-ee.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
python3 -B "$src/tokyo_static.py" stage "$game" "$tmp" "${2:-}"
(
    cd "$tmp/units"
    printf '%s\0' *.cpp | xargs -0 -P "${JOBS:-5}" -n1 aarch64-linux-android28-clang++ \
        -std=gnu++20 -ffp-contract=off -fPIC -ffunction-sections -fdata-sections -O3 -DNDEBUG \
        -mtune=cortex-a76 -I"$base/engine/runtime/include" -c
    llvm-ar rcs ../libps2game.a *.o
)
llvm-nm --defined-only -C "$tmp/libps2game.a" > "$tmp/members.txt"
test "$(grep -c ' T register_generated_code()' "$tmp/members.txt")" -eq 1
dest=arm64-v8a-$game
mkdir -p "$dest"
sha256sum "$tmp/libps2game.a"
(
    cd "$tmp"
    sha256sum core.elf libps2game.a selection.json > checksums.txt
)
mv "$tmp"/{libps2game.a,core.elf,selection.json,checksums.txt} "$dest/"
