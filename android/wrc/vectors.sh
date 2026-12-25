#!/usr/bin/env bash
# Compile the recorded vector programs of the player's disc into one archive. Private: run it in the Linux stage.
# usage: vectors.sh ENGINE VU1_DIR VU0_DIR ABI OUT.a     (ABI: arm64-v8a, x86_64 or linux; ENGINE: a runtime prepared by prepare.py)
# VU_FLAGS=-DPS2_VU_CUT_SUMS leaves out the exact sums, for a measurement only
set -euo pipefail
umask 077
engine=$(realpath -e "$1") vu1=$(realpath -e "$2") vu0=$(realpath -e "$3") abi=$4 out=$(realpath -m "$5")
case $abi in
    arm64-v8a) cxx=aarch64-linux-android28-clang++; tune= ;;
    x86_64) cxx=x86_64-linux-android28-clang++; tune= ;;
    linux) cxx=${CXX_HOST:-/usr/bin/clang++-18}; tune=-mavx2 ;;      # for ../interactive/bench/host.sh
    *) exit 2 ;;
esac
export PATH="${ANDROID_NDK_HOME:?}/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
gen=$(mktemp -d)
trap 'rm -rf -- "$gen"' EXIT
"${CXX_HOST:-/usr/bin/clang++-18}" -O2 -std=c++20 -I"$engine/runtime/include" -I"$engine/runtime/src" \
    "$engine"/recomp/{vurecomp,vurecomp_gen}.cpp -o "$gen/tool"
"$gen/tool" "$vu1" "$gen" --vu0-dir "$vu0"
grep -q register_generated_vu "$gen/vu1_table.cpp"
cd "$gen"
printf '%s\0' vu*.cpp | xargs -0 -P "${JOBS:-4}" -n1 "$cxx" $tune ${VU_FLAGS:-} -std=c++20 -fPIC -O3 -DNDEBUG -ffp-contract=off \
    -I"$engine/runtime/include" -I"$engine/runtime/src" -Dgen=mobile_gen -Dregister_generated_vu=register_mobile_vu -c
rm -f "$out"
llvm-ar rcs "$out" vu*.o
