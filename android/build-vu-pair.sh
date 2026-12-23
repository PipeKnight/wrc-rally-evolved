#!/usr/bin/env bash
# Link a duplicate of the experimental archive using private symbol names.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
export PATH="$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
game=$1
case "$game" in toca2|toca3) ;; *) exit 2;; esac
tmp=$(mktemp -d "$PWD/vu-pair.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
suffix=
if [[ ${2:-} == joint && $game == toca3 ]]; then suffix=-joint
elif [[ -n ${2:-} ]]; then exit 2; fi
a=arm64-v8a-$game-vu$suffix.a
b=${a%.a}-arm.a
llvm-nm -g --defined-only "$b" | awk '$2=="T" {n=$3;sub(/10mobile_gen/,"10neon_gen_x",n);sub(/18register_mobile_vu/,"16register_neon_vu",n);if(n==$3)exit 1;print $3,n}' > "$tmp/names"
llvm-objcopy --redefine-syms="$tmp/names" "$b" "$tmp/arm.a"
llvm-ranlib "$tmp/arm.a"
aarch64-linux-android28-clang++ -std=c++20 -O3 -DNDEBUG -ffp-contract=off -static-libstdc++ \
    -Iengine/runtime/include "$src/vu_pair.cpp" "$a" "$tmp/arm.a" -o "$tmp/replay"
# Use this same renamed archive in the live comparison. A sidecar binds
# its hash to the two inputs and to the exact standalone replay binary.
exe=vu-pair-$game$suffix
renamed=${a%.a}-neon.a
mv "$tmp/replay" "$exe"
mv "$tmp/arm.a" "$renamed"
sha256sum "$a" "$b" "$renamed" "$exe" | tee "$exe.sha256"
