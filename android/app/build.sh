#!/usr/bin/env bash
# The shared Android app for one game of ../games. Game-free by default: it then interprets and is far too slow to play.
# usage: build.sh GAME [--emulator] [--translations DIR]
# GAME_REPO: the game's repository, for its patches, icon and licence. Default: beside this one.
# --translations: private folder with libps2game.a, the vector archive and manifest.json (../interactive/prepare.py). The result
# holds compiled code of the game: keep it local.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
shared=$(cd "$src/.." && pwd)
renderer=$shared
game=$(realpath -e "$shared/games/${1:?game}")
shift
source "$game/game.env"
repo=$(realpath -e "${GAME_REPO:-$shared/../../$repo}")
grep -Fq "\"$elf_sha\"" "$game/game.hpp"      # the reference program of game.env is one of the programs
abi=arm64-v8a
flavor=preview
translations=
while (($#)); do
    case "$1" in
        --emulator) abi=x86_64; shift ;;
        --translations) translations=$(realpath -e "${2:?missing private input directory}"); flavor=personal; shift 2 ;;
        *) echo "Usage: bash app/build.sh GAME [--emulator] [--translations DIR]" >&2; exit 2 ;;
    esac
done
if [[ -n $translations && ${GITHUB_ACTIONS:-} == true ]]; then echo "Local builds only." >&2; exit 2; fi
if [[ -n $translations && ${RELEASE:-0} == 1 ]]; then flavor=release; fi      # a player's package by name; nothing here publishes it
# NATIVE_ONLY=1 stops after the link and leaves libdriver.so in the output folder. It needs the NDK but no SDK, Java or key.
native=${NATIVE_ONLY:-0}
test -s "$shared/touch/android.hpp"
test -s "$shared/disc/open.hpp"
if [[ $native == 1 ]]; then sdk=; else sdk=${ANDROID_HOME:?Set ANDROID_HOME}; fi
ndk=${ANDROID_NDK_HOME:-$sdk/ndk/27.2.12479018}
grep -q '^Pkg.Revision = 27.2.12479018' "$ndk/source.properties"
jar=${ANDROID_JAR:-$sdk/platforms/android-35/android.jar}
[[ $native == 1 ]] || test -s "$jar"
export PATH="${ANDROID_BUILD_TOOLS:-$sdk/build-tools/35.0.0}:$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
host_cxx=${CXX_HOST:-/usr/bin/clang++-18}
jobs=${JOBS:-4}
cache=${ANDROID_CACHE:-$shared/../local/android/app/cache}
out=${ANDROID_OUT:-$shared/../local/android/app/$(basename "$game")}/$flavor/$abi
mkdir -p "$out" "$cache"
work=$(mktemp -d "$out/work.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR=$work
engine=$work/engine
python3 -B "$src/prepare.py" "$work" "$cache" "$repo" $patches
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
cmake -G Ninja -S "$engine" -B "$work/native" \
    -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
    -DANDROID_ABI="$abi" -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON \
    -DPS2_WGPU_DIR="$work/wgpu" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -ffp-contract=off"
ninja -C "$work/native" -j "$jobs" ps2runtime
chdr=$work/libchdr
source "$shared/disc/build.sh"
source "$renderer/interactive/build.sh"
"$target-linux-android28-clang++" -std=c++20 -O2 -fPIC -shared -static-libstdc++ \
    -Wl,-z,max-page-size=16384,-z,defs,-s,-soname,libdriver.so \
    "${defines[@]}" -I"$engine/runtime/include" -I"$engine/runtime/src" -DPS2_GPU \
    "-DARCHIVE_NAME=\"$archive\"" -I"$src" -I"$game" \
    -I"$shared" -I"$renderer/interactive" -I"$shared/touch" -I"$shared/touch/gt3" -I"$chdr/include" \
    "$src/driver.cpp" "$work/chdr.o" "$shared"/touch/gt3/input/*.cpp "$shared"/touch/gt3/base/*.cpp "${libs[@]}" "$work/native/libps2runtime.a" \
    "$work/wgpu/lib/libwgpu_native.a" -laaudio -landroid -llog -ldl -o "$work/libdriver.so"
if [[ $native == 1 ]]; then
    mv "$work/libdriver.so" "$out/"
    cd "$out"
    sha256sum libdriver.so
    exit
fi
source "$src/package.sh"
