#!/usr/bin/env bash
# Private stage only. Compare the optimization level without changing tune,
# math flags, generated units, or either VU archive. WRC has two EE archives.
set -euo pipefail
umask 077
ndk=$PWD/android-ndk-r27c
case "${1:-}" in
    toca2) parts=(toca2);;
    wrc) parts=(wrc wrc-offline);;
    *) exit 2;;
esac
for part in "${parts[@]}"; do
    backend=engine
    if [[ $part == wrc ]]; then backend=engine-wrc; fi
    test -d "$part"
    for level in 1 3; do
        out=ee-O$level-$part
        cmake -G Ninja -S "$backend" -B "$out" \
            -DCMAKE_TOOLCHAIN_FILE="$ndk/build/cmake/android.toolchain.cmake" \
            -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-28 \
            -DANDROID_SUPPORT_FLEXIBLE_PAGE_SIZES=ON -DPS2_EMBED_COMPILER_PATH=OFF \
            -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O$level -DNDEBUG" \
            -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DPS2_GENERATED="$PWD/$part" > "$out-configure.log"
        ninja -C "$out" -t commands ps2game | grep ' -c .*/.*\.cpp$' |
            grep 'CMakeFiles/ps2game.dir/' > "$out/ee-commands.txt"
        grep -c " -O$level -DNDEBUG -std=" "$out/ee-commands.txt"
    done
    diff -u <(sed 's/ -O1 -DNDEBUG -std=/ -O3 -DNDEBUG -std=/' "ee-O1-$part/ee-commands.txt") "ee-O3-$part/ee-commands.txt"
    for level in 1 3; do
        out=ee-O$level-$part
        ninja -C "$out" -j"${JOBS:-6}" ps2game > "$out-build.log" || { tail -30 "$out-build.log"; exit 1; }
        sha256sum "$out/libps2game.a"
    done
done
