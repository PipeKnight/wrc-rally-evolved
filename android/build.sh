#!/usr/bin/env bash
# Run from the private staging directory created with prepare.sh.
set -euo pipefail
umask 077
export src=$(cd "$(dirname "$0")" && pwd)
ndk=${ANDROID_NDK_HOME:-$PWD/android-ndk-r27c}
export PATH="${ANDROID_BUILD_TOOLS:-$PWD/android-15}:$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export ANDROID_JAR=${ANDROID_JAR:-$PWD/android-35/android.jar}
test -f "$ANDROID_JAR"
test -f "$ndk/build/cmake/android.toolchain.cmake"
abis=(arm64-v8a)
if [[ ${1:-} == --emulator ]]; then abis+=(x86_64); elif [[ $# != 0 ]]; then exit 2; fi
games=(rre toca2 toca3)
if [[ -f sega/table.cpp ]]; then games+=(sega); fi
if [[ -f wrc/table.cpp ]]; then
  export WRC_ENGINE=$PWD/engine-wrc WRC_OVERLAY_DIR=$PWD
  test -s "$WRC_ENGINE/runtime/src/system.cpp" && test -s wrc-offline/table.cpp || {
    echo "Run prepare-wrc.sh with the WRC runtime and the local EE captures first." >&2
    exit 2
  }
  games+=(wrc)
fi
for abi in "${abis[@]}"; do
build_target() {
 local engine=$1 p=$2 generated=$3
 shift 3
 cmake -G Ninja -S "$engine" -B "$p" -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" -DANDROID_ABI=$abi -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON -DPS2_EMBED_COMPILER_PATH=OFF -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DPS2_GENERATED="$PWD/$generated" >"$p.conf" 2>&1 || { tail -13 "$p.conf"; exit 1; }
 nice -n 10 ninja -C "$p" -j"${JOBS:-6}" -k3 "$@" >"$p.log" 2>&1 || { grep -E "error:|FAILED" "$p.log"|head -14; exit 1; }; tail -2 "$p.log"
}
for game in "${games[@]}";do
 p=$abi-$game
 if [ "$abi-$game" = arm64-v8a-rre ];then p=arm;fi
 if [[ $game = wrc ]]; then
   build_target "$WRC_ENGINE" "$abi-pinned" wrc ps2runtime ps2game
   build_target engine "$abi-overlay" wrc-offline ps2game
 elif [[ $game = rre ]]; then
   build_target engine "$p" "$game" ps2runtime ps2game
 else
   build_target engine "$p" "$game" ps2game
 fi
 bash "$src/link.sh" "$game" "$abi"
done
done
export PACKAGE_ABIS="${abis[*]}"
for game in "${games[@]}"; do bash "$src/package.sh" "$game"; done
