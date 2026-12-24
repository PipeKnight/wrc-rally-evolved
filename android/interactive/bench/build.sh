#!/usr/bin/env bash
# Link the race bench for TOCA 2 or 3 from an existing private build. Run inside the Linux stage.
# usage: build.sh GAME [NAME] [EXTRA_OBJECT ...]   (extra objects and archives come first and win)
# OBJECTS: folder with the ordered renderer objects. Everything stays local: the APK has game code.
set -euo pipefail
umask 077
n=${1:?game number}
name_tag=${2:-base}
shift $(( $# > 1 ? 2 : 1 ))
root=${STAGE:?private Linux stage}
renderer=$(realpath -e "${RENDERER:?shared Android sources in the stage}")
shared=$renderer
fast=${OBJECTS:-$root/interactive}
export JAVA_TOOL_OPTIONS="-Xmx512m -XX:ActiveProcessorCount=2"
ndk=${ANDROID_NDK_HOME:?}
jar=${ANDROID_JAR:?}
export PATH="${ANDROID_BUILD_TOOLS:?}:$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
repo=$root/toca-race-driver-$n
src=$repo/android
source "$src/game.env"
abi=arm64-v8a
flavor=bench
bench=true
translations=yes
out=$repo/local/android-build/bench/$name_tag
mkdir -p "$out"
original=$(ls -dtr "$repo"/local/android-build/personal/$abi/work.* | head -1)
engine=$original/engine
wg=$original/wgpu
work=$(mktemp -d "$root/tmp/bench-$n.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
target=aarch64 chdr=$original/libchdr
source "$shared/disc/build.sh"
vu=("$fast/arm64-v8a-toca3-vu-joint.a")
if [[ $n == 2 ]]; then vu=("$fast/leaf.o" "$fast/arm64-v8a-toca2-vu.a"); fi
objects=()
for unit in gs.cpp gpu.cpp tiles.cpp queue.cpp vu_micro.cpp; do objects+=("$fast"/*-"$unit".o); done
aarch64-linux-android28-clang++ -std=c++20 -O2 -fPIC -shared -static-libstdc++ \
    -Wl,-z,max-page-size=16384,-z,defs,-s,-soname,libdriver.so -DNDEBUG -ffp-contract=off -DPS2_GPU \
    -DBENCH ${DEFINES:-} -DPERSONAL -DOFFLINE_VU -DORDERED_RENDERER \
    -I"$renderer/interactive" -I"$renderer" -I"$fast/runtime/include" -I"$fast/runtime/src" \
    -I"$fast/runtime/src/gs" -I"$fast/runtime/src/gs/gpu" -I"$wg/include" -I"$src" \
    "-DBOOT_FILE=\"$boot\"" "-DARCHIVE_NAME=\"$archive\"" "-DPAL_DISC=$pal" \
    -I"$renderer/touch" -I"$renderer/touch/gt3" -I"$chdr/include" \
    "$src/driver.cpp" "$work/chdr.o" "$renderer"/touch/gt3/input/*.cpp "$renderer"/touch/gt3/base/*.cpp "$@" "${objects[@]}" "$original/native/libps2game.a" "${vu[@]}" \
    "$original/native/libps2runtime.a" "$wg/lib/libwgpu_native.a" -laaudio -landroid -llog -ldl -o "$work/libdriver.so"
# One private key for every bench variant, so that adb install -r keeps the disc copy.
keys=$repo/local/android-build/bench/signing
if [[ -d $keys ]]; then ln -s "$keys" "$out/signing" 2>/dev/null || true; fi
source "$src/package.sh"
if [[ ! -d $keys ]]; then mv "$out/signing" "$keys"; ln -s "$keys" "$out/signing"; fi
