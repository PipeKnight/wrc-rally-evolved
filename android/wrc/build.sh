#!/usr/bin/env bash
# WRC: Rally Evolved for Android. Game-free by default. An APK with --translations holds translated game code: it stays on
# this computer. The release exception in AGENTS.md is for the two TOCA games only.
# PROFILE=file.profdata compiles with a recorded profile (interactive/bench/README.md). It comes from a run of the game: keep it local.
# NATIVE_ONLY=1 stops after the link and leaves libdriver.so in the output folder. It needs the NDK but no SDK, Java or key.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$src/../.." && pwd)
cd "$repo"
source "$src/game.env"
abi=arm64-v8a
flavor=preview
if [[ -n ${PROFILE:-} ]]; then PROFILE=$(realpath -e "$PROFILE"); fi
renderer=$(cd "$src/.." && pwd)
shared=$renderer
translations=
while (($#)); do
    case "$1" in
        --emulator) abi=x86_64; shift ;;
        --translations) translations=$(realpath -e "${2:?missing private input directory}"); shift 2 ;;
        *) echo "Usage: bash android/wrc/build.sh [--emulator] [--translations DIR]" >&2; exit 2 ;;
    esac
done
if [[ -n $translations ]]; then
    if [[ ${GITHUB_ACTIONS:-} == true ]]; then echo "Local only." >&2; exit 2; fi
    translations=$translations/$abi
    test -s "$translations/manifest.json"
    flavor=personal
fi
if [[ ${BENCH:-0} == 1 ]]; then test "$flavor" = personal; flavor=bench; bench=true; fi
test -s "$shared/touch/android.hpp"
test -s "$shared/disc/open.hpp"
native=${NATIVE_ONLY:-0}
if [[ $native == 1 ]]; then sdk=; else sdk=${ANDROID_HOME:?Set ANDROID_HOME}; fi
ndk=${ANDROID_NDK_HOME:-$sdk/ndk/27.2.12479018}
grep -q '^Pkg.Revision = 27.2.12479018' "$ndk/source.properties"
jar=${ANDROID_JAR:-$sdk/platforms/android-35/android.jar}
[[ $native == 1 ]] || test -s "$jar"
export PATH="${ANDROID_BUILD_TOOLS:-$sdk/build-tools/35.0.0}:$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
host_cxx=${CXX_HOST:-/usr/bin/clang++-18}
jobs=${JOBS:-4}
cache=${ANDROID_CACHE:-$PWD/local/android-build/cache}
out=${OUT:-$PWD/local/android-build}/$flavor/$abi
mkdir -p "$out" "$cache"
work=$(mktemp -d "$out/work.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR=$work
engine=$work/engine
python3 -B "$src/prepare.py" "$work" "$cache"
if [[ $abi == arm64-v8a ]]; then
    target=aarch64
    digest=721741f1b05a20c1738166bedf7a5efb2ba4b382da689526d3fc33de22bdd573
else
    target=x86_64
    digest=ef16fc0644bf0e308a39ac4516742da8e22d8c201d3a542cc5baf533d272c491
fi
wgpu="$cache/wgpu-$target.zip"
if [[ ! -s $wgpu ]]; then
    curl -fsSL --retry 3 "https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-android-$target-release.zip" -o "$wgpu"
fi
echo "$digest  $wgpu" | sha256sum -c -
unzip -q "$wgpu" -d "$work/wgpu"
libs=()
defines=()
if [[ ${CHECK_PAD:-0} == 1 ]]; then
    cmake -G Ninja -S "$engine" -B "$work/host" -DCMAKE_CXX_COMPILER="$host_cxx" -DCMAKE_BUILD_TYPE=Release
    ninja -C "$work/host" -j "$jobs" ps2runtime
    "$host_cxx" -std=c++20 -O2 -I"$engine/runtime/include" -I"$engine/runtime/src" \
        "$src/pad_test.cpp" "$work/host/libps2runtime.a" -lpthread -ldl -o "$work/check-pad"
    "$work/check-pad"
fi
# The runtime takes most of the time and rarely changes: keep it by the content of its sources.
key=$(cd "$engine" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | cat - ${PROFILE:+"$PROFILE"} | sha256sum | cut -c1-16)
kept=$cache/runtime-$abi-$key.a
mkdir "$work/native"
if [[ -s $kept ]]; then cp "$kept" "$work/native/libps2runtime.a"
else
    cmake -G Ninja -S "$engine" -B "$work/native" \
        -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
        -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON \
        -DPS2_WGPU_DIR="$work/wgpu" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
        -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -ffp-contract=off${PROFILE:+ -fprofile-instr-use=$PROFILE}"
    ninja -C "$work/native" -j "$jobs" ps2runtime
    cp "$work/native/libps2runtime.a" "$kept.part" && mv "$kept.part" "$kept"
fi
chdr=$work/libchdr
source "$shared/disc/build.sh"
source "$renderer/interactive/build.sh"
if [[ $flavor == bench ]]; then defines+=(-DBENCH -DFRAME_DROP); fi
"$target-linux-android28-clang++" -std=c++20 -O2 -fPIC -shared -static-libstdc++ \
    -Wl,-z,max-page-size=16384,-z,defs,-s,-soname,libdriver.so \
    "${defines[@]}" -I"$engine/runtime/include" -I"$engine/runtime/src" -DPS2_GPU \
    "-DBOOT_FILE=\"$boot\"" "-DARCHIVE_NAME=\"$archive\"" "-DPAL_DISC=$pal" \
    -I"$shared" -I"$shared/touch" -I"$shared/touch/gt3" -I"$chdr/include" \
    "$src/driver.cpp" "$work/chdr.o" "$shared"/touch/gt3/input/*.cpp "$shared"/touch/gt3/base/*.cpp "${libs[@]}" "$work/native/libps2runtime.a" \
    "$work/wgpu/lib/libwgpu_native.a" -laaudio -landroid -llog -ldl -o "$work/libdriver.so"
if [[ $native == 1 ]]; then
    mv "$work/libdriver.so" "$out/"
    cd "$out"
    sha256sum libdriver.so
    exit
fi
source "$src/package.sh"
