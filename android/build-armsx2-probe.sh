#!/usr/bin/env bash
# Run from the private stage, with the pinned Android checkout and its shaderc dependencies.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
python3 -B "$src/armsx2_stage.py" armsx2
cmake -S armsx2/platforms/android/app/src/main/cpp -B armsx2-ndk29 -Wno-dev -G Ninja \
    "-DCMAKE_TOOLCHAIN_FILE=$PWD/android-ndk-r29/build/cmake/android.toolchain.cmake" \
    -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 -DANDROID_STL=c++_shared \
    -DCMAKE_BUILD_TYPE=Release -DLTO_PCSX2_CORE=ON -DCMAKE_C_FLAGS=-O3 -DCMAKE_CXX_FLAGS=-O3 >runner-configure.log 2>&1 ||
    { tail -n 25 runner-configure.log; exit 1; }
cmake --build armsx2-ndk29 --target pcsx2-gsrunner -j "${BUILD_JOBS:-8}" >runner-probe.log 2>&1 ||
    { grep -E 'error:|undefined symbol' runner-probe.log | head -n 16; tail -n 10 runner-probe.log | cut -c1-250; exit 1; }
tail -n 2 runner-probe.log
android-ndk-r29/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip --strip-all \
    -o gsrunner-pgs1 armsx2-ndk29/pcsx2-gsrunner/pcsx2-gsrunner
# librashader also depends on libc++_shared. Use one runtime for the process,
# rather than interposing static iostream symbols on a vendor copy.
readelf -d gsrunner-pgs1 | grep -F 'Shared library: [libc++_shared.so]'
sha256sum gsrunner-pgs1 armsx2-ndk29/3rdparty/librashader/cargo/aarch64-linux-android/release/liblibrashader_capi.so \
    android-ndk-r29/toolchains/llvm/prebuilt/linux-x86_64/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so
