# Sourced by the Android builds of TOCA 2, TOCA 3, WRC: Rally Evolved and ../app after the standard runtime has been compiled.
# Keep the replacement objects before the archive so the linker uses one GS.
ordered=$work/ordered
runtime=$ordered/runtime
inputs=()
if [[ -n $translations ]]; then inputs=(--translations "$translations"); fi
if [[ -n ${game:-} ]]; then inputs+=(--game "$game"); fi       # ../app
python3 -B "$renderer/interactive/prepare.py" "$work" "$archive" "${inputs[@]}"
if [[ -n ${LOOK:-} ]]; then python3 "$LOOK" "$ordered/gpu.cpp"; fi      # a script that changes the prepared renderer, only to look inside a test build
units=("$ordered/gs.cpp" "$ordered/gpu.cpp" "$runtime/src/gs/gpu/tiles.cpp" "$runtime/src/gs/queue.cpp")
if [[ $archive != RD2 ]]; then units+=("$runtime/src/vif.cpp" "$runtime/src/gs/gif.cpp"); fi      # picture_skip.hpp, vector-thread.patch
if [[ -n $translations ]]; then
    units+=("$runtime/src/vu_micro.cpp")
    libs=("$ordered/libps2game.a")
    if [[ $archive == WRC ]]; then
        libs+=("$ordered/libps2overlay.a" "$ordered/libps2vu.a")
    elif [[ $archive == RD2 ]]; then
        libs+=("$ordered/leaf.o" "$ordered/arm64-v8a-toca2-vu.a")
    elif [[ $archive == RDH ]]; then
        libs+=("$ordered/arm64-v8a-toca3-vu-joint.a")
    else
        libs+=("$ordered/libps2vu.a")
    fi
    for more in "$ordered"/libps2game-*.a; do if [[ -s $more ]]; then libs+=("$more"); fi; done      # further boot programs of the game
    defines+=(-DPERSONAL -DOFFLINE_VU)
fi
# A file that a patch changed must not come from the standard runtime. Rumble Racing's late depth values (system.cpp, with new messages for the queue
# between the threads) never took effect on a phone that way. ../app compiles whatever else a patch changed or reaches through a header; every build
# stops if such a changed file is left.
if [[ -n ${game:-} ]]; then mapfile -t -O "${#units[@]}" units < <(python3 -B "$renderer/interactive/units.py" "$engine/runtime" "$runtime" "${units[@]}" 2> "$work/units.log"); fi
python3 -B "$renderer/interactive/units.py" "--check$([[ -n ${game:-} ]] || echo -changed)" "$engine/runtime" "$runtime" "${units[@]}" > /dev/null || { echo "A patched file of the engine would be linked unpatched"; exit 1; }
echo "from the patched engine: $(for unit in "${units[@]}"; do basename "$unit"; done | sort | xargs)"
defines+=(-DORDERED_RENDERER -O3 -DNDEBUG -ffp-contract=off ${PROFILE:+"-fprofile-instr-use=$PROFILE"} -I"$renderer/interactive" -I"$renderer"
          -I"$runtime/include" -I"$runtime/src" -I"$runtime/src/gs" -I"$runtime/src/gs/gpu" -I"$work/wgpu/include")
objects=()
waits=()
for unit in "${units[@]}"; do
    obj=$ordered/$(basename "$unit").o
    "$target-linux-android28-clang++" -std=c++20 -fPIC -DPS2_GPU "${defines[@]}" -c "$unit" -o "$obj" & waits+=($!)
    objects+=("$obj")
done
for job in "${waits[@]}"; do wait "$job"; done
libs=("${objects[@]}" "${libs[@]}")
