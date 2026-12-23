# Sourced by the TOCA Android build after the standard runtime has been compiled.
# Keep the replacement objects before the archive so the linker uses one GS.
ordered=$work/ordered
runtime=$ordered/runtime
inputs=()
if [[ -n $translations ]]; then inputs=(--translations "$translations"); fi
python3 -B "$renderer/interactive/prepare.py" "$work" "$archive" "${inputs[@]}"
units=("$ordered/gs.cpp" "$ordered/gpu.cpp" "$runtime/src/gs/gpu/tiles.cpp" "$runtime/src/gs/queue.cpp")
if [[ -n $translations ]]; then
    units+=("$runtime/src/vu_micro.cpp")
    libs=("$ordered/libps2game.a")
    if [[ $archive == RD2 ]]; then
        libs+=("$ordered/leaf.o" "$ordered/arm64-v8a-toca2-vu.a")
    else
        libs+=("$ordered/arm64-v8a-toca3-vu-joint.a")
    fi
    defines+=(-DPERSONAL -DOFFLINE_VU)
fi
defines+=(-DORDERED_RENDERER -O3 -DNDEBUG -ffp-contract=off -I"$renderer/interactive" -I"$renderer"
          -I"$runtime/include" -I"$runtime/src" -I"$runtime/src/gs" -I"$runtime/src/gs/gpu" -I"$work/wgpu/include")
objects=()
for unit in "${units[@]}"; do
    obj=$ordered/$(basename "$unit").o
    "$target-linux-android28-clang++" -std=c++20 -fPIC -DPS2_GPU "${defines[@]}" -c "$unit" -o "$obj"
    objects+=("$obj")
done
libs=("${objects[@]}" "${libs[@]}")
