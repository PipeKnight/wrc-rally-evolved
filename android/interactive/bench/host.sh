#!/usr/bin/env bash
# Build the app's driver for Linux: same runtime, renderer, translations and bench plan, no phone. Needs lavapipe or a graphics card.
# usage: host.sh STAGE TRANSLATIONS OUT     (STAGE: a folder prepared by the game's prepare.py and interactive/prepare.py)
# GAME: folder of the game's Android sources, such as toca-race-driver-3/android or ../../games/txrz. Without it: WRC: Rally Evolved.
# The translated game code is the x86-64 one of the emulator: it only calls the runtime, so it links here as well.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
android=$(cd "$here/../.." && pwd)
stage=$(realpath -e "$1") translations=$(realpath -e "$2") out=$(realpath -m "$3")
wgpu=$(realpath -e "${WGPU:?folder of wgpu-native 29.0.1.1 for Linux}")
cxx=${CXX_HOST:-clang++-18}
game=$(realpath -e "${GAME:-$android/wrc}")
source "$game/game.env"
engine=$stage/engine ordered=$stage/ordered runtime=$stage/ordered/runtime build=$stage/host
flags=(-iquote "$ordered" -std=gnu++20 -O2 -g1 -mavx2 -ffp-contract=off -DNDEBUG -DPS2_GPU -DORDERED_RENDERER -DPERSONAL -DBENCH -DBENCH_HOST -DFRAME_DROP
    -I"$here/host" -I"$here/.." -I"$android" -I"$android/touch" -I"$android/touch/gt3" -I"$game" -I"$android/app" -I"$stage/libchdr/include"
    -I"$runtime/include" -I"$runtime/src" -I"$runtime/src/gs" -I"$runtime/src/gs/gpu" -I"$wgpu/include"
    "-DBOOT_FILE=\"$boot\"" "-DARCHIVE_NAME=\"$archive\"" "-DPAL_DISC=${pal:-0}" ${DEFINES:-})
mkdir -p "$build"
if [[ ! -s $build/build.ninja ]]; then
    cmake -G Ninja -S "$engine" -B "$build" -DCMAKE_CXX_COMPILER="$cxx" -DCMAKE_BUILD_TYPE=Release -DPS2_WGPU_DIR="$wgpu" \
        -DCMAKE_CXX_FLAGS="-g1 -mavx2 -ffp-contract=off" > "$build.log"
fi
ninja -C "$build" -j "${JOBS:-6}" ps2runtime >> "$build.log"
if [[ ! -s $build/chdr.o ]]; then clang-18 -O2 -DNDEBUG -w -I"$stage/libchdr/include" -c "$stage/libchdr/unity.c" -o "$build/chdr.o"; fi
# "mute 1" in the plan leaves out everything for the chip: the game itself then runs as fast as the processor allows.
sed -E 's/gpu::(image_data|image_begin|local_copy|load_clut)\(/frame_drop::mute ? (void)0 : gpu::\1(/' "$ordered/gs.cpp" > "$build/gs.cpp"
[[ $(grep -c 'frame_drop::mute' "$build/gs.cpp") == 4 ]]
objects=() waits=()
units=("$build/gs.cpp" "$ordered/gpu.cpp" "$runtime"/src/{gs/gpu/tiles,gs/queue,vu_micro}.cpp "$here/host/main.cpp")
if [[ $archive != RD2 ]]; then units+=("$runtime"/src/{vif,gs/gif}.cpp); fi      # as in ../build.sh
if [[ $game == */games/* ]]; then mapfile -t -O "${#units[@]}" units < <(python3 -B "$here/../units.py" "$engine/runtime" "$runtime" "${units[@]}" 2> "$build/units.log"); fi      # as there too
python3 -B "$here/../units.py" --check-changed "$engine/runtime" "$runtime" "${units[@]}" > /dev/null || { echo "A patched file of the engine would be linked unpatched"; exit 1; }
for unit in "${units[@]}"; do
    obj=$out.d/$(basename "$unit").o
    mkdir -p "$out.d"
    "$cxx" "${flags[@]}" -c "$unit" -o "$obj" & waits+=($!)
    objects+=("$obj")
done
for job in "${waits[@]}"; do wait "$job"; done
code=("$translations/libps2game.a")
for more in "$translations"/libps2game-*.a; do if [[ -s $more ]]; then code+=("$more"); fi; done      # further boot programs of the game
if [[ $archive == WRC ]]; then code+=("$translations/libps2overlay.a"); fi
"$cxx" "${objects[@]}" "$build/chdr.o" "$android"/touch/gt3/input/*.cpp "$android"/touch/gt3/base/*.cpp -std=gnu++20 -O2 -I"$android/touch/gt3" \
    "${VU:-$translations/libps2vu-host.a}" "${code[@]}" "$build/libps2runtime.a" "$wgpu/lib/libwgpu_native.a" -ldl -lpthread -lm -o "$out"
