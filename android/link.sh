set -eu
game=$1
abi=$2
case "$game" in
rre) id=SLUS_207.21; pal=0;;
toca2) id=SLES_526.38; pal=1;;
toca3) id=SLUS_211.82; pal=0;;
wrc) id=SCES_532.47; pal=1;;
sega) id=SLPM_662.12; pal=0;;
*) exit 2;;
esac
p=$abi-$game
runtime=$abi-rre
case "$abi" in
arm64-v8a) cc=aarch64-linux-android28-clang++; runtime=arm; if [ "$game" = rre ];then p=arm;fi;;
x86_64) cc=x86_64-linux-android28-clang++;;
*) exit 2;;
esac
if [ ! -f "$runtime/libps2runtime.a" ]; then runtime=$abi-sega; fi
engine=engine
if [ "$game" = wrc ] && [ -n "${WRC_ENGINE:-}" ]; then
    engine=$WRC_ENGINE
    p=$abi-pinned
    runtime=$p
fi
if [[ $abi == arm64-v8a && ${PILOT_OPT_EE:-0} == 1 ]]; then
    p=arm64-opt-$game
    test -s "$p/libps2game.a"
fi
out=packages/$game/lib/$abi
mkdir -p "$out"
extra=()
libs=()
if [[ $abi == arm64-v8a && -n ${PILOT_WGPU:-} ]];then
    runtime=gpu-$(basename "$engine")
    libs=(-DPS2_GPU "$PILOT_WGPU/lib/libwgpu_native.a")
fi
if [ "$game" = wrc ]; then
    test -n "${WRC_ENGINE:-}" || exit 2
    overlay="$WRC_OVERLAY_DIR/$abi-overlay/libps2game.a"
    test -s "$overlay"
    extra=(-DMOBILE_OVERLAY "$overlay")
fi
if [[ -f "$abi-$game-vu.a" ]];then
    extra+=(-DPILOT_EXTRA_VU "$abi-$game-vu.a")
fi
"$cc" -std=c++20 -O2 -fPIC -shared -static-libstdc++ -Wl,-z,max-page-size=16384,-z,defs,-s,-soname,libpilot.so "-I$engine/runtime/include" "-I$engine/runtime/src" -DPAL_DISC=$pal "-DDISC_ID=\"$id\"" -D$(echo "$game"|tr a-z A-Z) "$src/game.cpp" "$p/libps2game.a" "${extra[@]}" "$runtime/libps2runtime.a" "${libs[@]}" -laaudio -landroid -llog -ldl -o "$out/libpilot.so"
llvm-readelf -l "$out/libpilot.so"|grep ' LOAD'
ls -lh "$out/libpilot.so"
