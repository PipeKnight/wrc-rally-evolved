#!/usr/bin/env bash
# Private offline pilot only. Never edit either pinned engine or replace the normal APK.
set -euo pipefail
umask 077
export src=$(cd "$(dirname "$0")" && pwd)
export PILOT_WGPU=$PWD/wg WRC_ENGINE=$PWD/engine-wrc WRC_OVERLAY_DIR=$PWD
export PATH="$PWD/android-15:$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export PILOT_RASTER=native32 PILOT_OVERLAY_RASTER=native32
game=$1
backend=engine
export PILOT_OPT_EE=0
case $game in
 wrc) repo=wrc-rally-evolved; backend=engine-wrc;;
 sega) repo=sega-rally-2006; export PILOT_OPT_EE=1;;
 toca2) repo=toca-race-driver-2;;
 toca3) repo=toca-race-driver-3;;
 rre) repo=r-racing-evolution;;
 *) exit 2;;
esac
test -s private.p12 && test -s private.pass || exit 3
base="$PWD/$backend/runtime/src"
grep -q PS2_PILOT_NATIVE32 "$base/gs/gpu/gpu.cpp"
tmp=$(mktemp -d "$PWD/architecture.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
python3 -B "$src/profile_frontend.py" "$base" "$tmp" "$game"
for unit in vif vu_micro; do
 aarch64-linux-android28-clang++ -std=gnu++20 -DPS2_GPU -DANDROID -D__BIONIC_NO_PAGE_SIZE_MACRO -O3 -DNDEBUG -ffunction-sections -fdata-sections -fstack-protector-strong -funwind-tables -fPIC -I"$base" -I"$base/../include" -I"$backend/recomp" -I"$PWD/wg/include" -I"$src" -c "$tmp/$unit.cpp" -o "$tmp/$unit.cpp.o"
done
cp "gpu-$backend/libps2runtime.a" "$tmp/runtime.a"
for unit in vif vu_micro; do
 [[ $(llvm-ar t "$tmp/runtime.a" | grep -Fxc "$unit.cpp.o") == 1 ]]
 llvm-ar rcs "$tmp/runtime.a" "$tmp/$unit.cpp.o"
done
# Place only staged outputs in the private build subdirectory.
export tmp
bash "$tmp/link.sh" "$game" arm64-v8a
bash "$tmp/package.sh" "$game"
cp "$tmp/packages/$game/$game.apk" "$src/../../$repo/local/android/$game-frontend.apk"
