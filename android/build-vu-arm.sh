#!/usr/bin/env bash
# Only stage generated VU objects privately. Keep the original archive intact.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
export PATH="$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
game=$1
suffix=
generator=vurecomp-engine
if [[ ${2:-} == joint && $game == toca3 ]]; then
    suffix=-joint
    generator=vurecomp-joint
elif [[ -n ${2:-} ]]; then exit 2; fi
case "$game" in
    toca2) repo=toca-race-driver-2;;
    toca3) repo=toca-race-driver-3;;
    *) exit 2;;
esac
base=$PWD/engine/runtime
inputs="$src/../../$repo/local/android"
tmp=$(mktemp -d "$PWD/vu-arm.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
python3 -B "$src/vu_arm.py" "$base/include" "$tmp"
opts=(-std=c++20 -O3 -fPIC -ffp-contract=off -I"$tmp" -I"$base/include/ps2" -I"$base/include" -I"$base/src")
aarch64-linux-android28-clang++ "${opts[@]}" -static-libstdc++ "$src/test_vu_arm.cpp" -o "$tmp/check-vu-arm"
mv "$tmp/check-vu-arm" check-vu-arm
./"$generator" "$inputs/recorded-vu1" "$tmp" --vu0-dir "$inputs/recorded-vu0"
for unit in "$tmp"/vu1_*.cpp; do
    aarch64-linux-android28-clang++ "${opts[@]}" -DNDEBUG -Dgen=mobile_gen \
        -Dregister_generated_vu=register_mobile_vu -c "$unit" -o "${unit%.cpp}.o"
done
llvm-ar rcs "$tmp/variant.a" "$tmp"/vu1_*.o
archive=arm64-v8a-$game-vu$suffix.a
for lib in "$archive" "$tmp/variant.a"; do
    llvm-nm --defined-only --extern-only "$lib" | awk '$2=="T" {print $3}' | sort > "$tmp/$(basename "$lib").symbols"
done
test -s "$tmp/variant.a.symbols"
cmp "$tmp/$archive.symbols" "$tmp/variant.a.symbols"
cmp <(llvm-ar p "$archive" vu1_table.o) <(llvm-ar p "$tmp/variant.a" vu1_table.o)
mv "$tmp/variant.a" "${archive%.a}-arm.a"
sha256sum check-vu-arm "$archive" "${archive%.a}-arm.a"
