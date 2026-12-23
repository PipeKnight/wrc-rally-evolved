#!/usr/bin/env bash
# Private offline ARM64 translation of the microprograms seen on one disc.
set -euo pipefail
umask 077
game=${1:?game id}
backend=engine
case "$game" in
wrc) backend=engine-wrc;;
rre|toca2|toca3|sega|txrz|txrd2|txrd|txr3) ;;
*) exit 2;;
esac
export PATH="${ANDROID_NDK_HOME:-$PWD/android-ndk-r27c}/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
source_dir=${2:?path to recorded-vu1}
source_dir=$(realpath "$source_dir")
src=$(cd "$(dirname "$0")" && pwd)
test -n "$(find "$source_dir" -maxdepth 1 -name '*.bin' -print -quit)"
args=()
if [[ -n ${3:-} && -d $3 ]]; then args=(--vu0-dir "$3");fi
gen=$(mktemp -d "$PWD/vu-$game.XXXXXX")
trap 'rm -rf -- "$gen"' EXIT
host=$PWD/vurecomp-$backend
if [[ ! -x $host || $backend/recomp/vurecomp.cpp -nt $host || $backend/recomp/vurecomp_gen.cpp -nt $host ]]; then
    clang++ -O2 -std=c++20 -I"$backend/runtime/include" -I"$backend/runtime/src" "$backend"/recomp/{vurecomp,vurecomp_gen}.cpp -o "$gen/tool"
    mv "$gen/tool" "$host"
fi
"$host" "$source_dir" "$gen" "${args[@]}"
grep -q register_generated_vu "$gen/vu1_table.cpp"
export backend="$PWD/$backend"
(
cd "$gen"
printf '%s\0' vu1_*.cpp | xargs -0 -P "${JOBS:-5}" -n1 aarch64-linux-android28-clang++ -std=c++20 -fPIC -O3 -DNDEBUG -ffp-contract=off -I"$backend/runtime/include" -I"$backend/runtime/src" -Dgen=mobile_gen -Dregister_generated_vu=register_mobile_vu -c
llvm-ar rcs mobile.a vu1_*.o
)
if [[ $game == txr* ]]; then
    python3 -B "$src/tokyo_vu.py" "$game" "$source_dir" "$gen"
    mv "$gen/mobile.json" "arm64-v8a-$game-vu.json"
fi
mv "$gen/mobile.a" "arm64-v8a-$game-vu.a"
