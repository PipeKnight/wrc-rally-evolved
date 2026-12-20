#!/usr/bin/env bash
# Build just the private translated EE library. No extra ISA extensions.
set -euo pipefail
game=${1:?game}
case "$game" in
  sega|toca2|toca3|rre) backend=engine;;
  *) echo "Use a separate WRC overlay build for its pinned runtime.";exit 2;;
esac
ndk=${ANDROID_NDK_HOME:-$PWD/android-ndk-r27c}
build=arm64-opt-$game
cmake -G Ninja -S "$backend" -B "$build" -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON \
  -DPS2_EMBED_COMPILER_PATH=OFF -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -g0 -mtune=cortex-a76" -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DPS2_GENERATED="$PWD/$game"
ninja -C "$build" -j"${JOBS:-6}" ps2game
