#!/usr/bin/env bash
# Run from the private staging directory.
set -euo pipefail
umask 077
export src=$(cd "$(dirname "$0")" && pwd)
ndk=${ANDROID_NDK_HOME:-$PWD/android-ndk-r27c}
export PATH="${ANDROID_BUILD_TOOLS:-$PWD/android-15}:$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export PILOT_WGPU=$PWD/wg
test -s "$ndk/build/cmake/android.toolchain.cmake"
test -s engine/runtime/src/gs/gpu/gpu.cpp

if [[ ! -s wg.zip ]]; then
    curl -fL --retry 2 -o wg.zip.part https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-android-aarch64-release.zip
    mv wg.zip.part wg.zip
fi
echo '721741f1b05a20c1738166bedf7a5efb2ba4b382da689526d3fc33de22bdd573  wg.zip' | sha256sum -c -
unzip -qo wg.zip -d wg
build_runtime() {
    local backend=$1 game=$2 p=gpu-$1
    python3 "$src/window_android.py" "$backend"
    python3 -B "$src/gpu_counters.py" "$backend"
    python3 -B "$src/depth_fifo.py" "$backend"
    python3 -B "$src/early_submit.py" "$backend"
    python3 -B "$src/native_coverage.py" "$backend"
    python3 -B "$src/mobile_sampler.py" "$backend"
    python3 -B "$src/mobile_geometry.py" "$backend"
    if [[ $backend == engine-wrc ]]; then
        python3 -B "$src/raster_variant.py" "$backend" "${PILOT_OVERLAY_RASTER:-control}"
    else
        python3 -B "$src/raster_variant.py" "$backend" "${PILOT_RASTER:-control}"
    fi
    cmake -G Ninja -S "$backend" -B "$p" -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
      -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON \
      -DPS2_EMBED_COMPILER_PATH=OFF -DPS2_WGPU_DIR="$PILOT_WGPU" -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG" -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DPS2_GENERATED="$PWD/$game"
    ninja -C "$p" -j"${JOBS:-5}" ps2runtime
}
build_runtime engine rre
if [[ -f wrc/table.cpp ]]; then
    python3 -B "$src/stage_overlay.py" engine-wrc
    build_runtime engine-wrc wrc
fi
bash "$src/build.sh"
