#!/usr/bin/env bash
# Private offline pilot only. Never edit either pinned engine or replace the normal APK.
set -euo pipefail
umask 077
export src=$(cd "$(dirname "$0")" && pwd)
export PILOT_WGPU=$PWD/wg WRC_ENGINE=$PWD/engine-wrc WRC_OVERLAY_DIR=$PWD
export PATH="$PWD/android-15:$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
export PILOT_RASTER=native32 PILOT_OVERLAY_RASTER=native32
game=$1
backend=engine
export PILOT_OPT_EE=0
case $game in
 wrc) repo=wrc-rally-evolved; backend=engine-wrc;;
 sega) repo=sega-rally-2006; export PILOT_OPT_EE=1;;
 toca2) repo=toca-race-driver-2;;
 toca3) repo=toca-race-driver-3;;
 rre) repo=r-racing-evolution;;
 txrz|txrd2|txrd|txr3)
    test "$2" = tokyo
    case "$game" in txrz) repo=tokyo-xtreme-racer-zero;; txrd2) repo=tokyo-xtreme-racer-drift-2;;
      txrd) repo=tokyo-xtreme-racer-drift;; txr3) repo=tokyo-xtreme-racer-3;; esac;;
 *) exit 2;;
esac
test -s private.p12 && test -s private.pass || exit 3
base="$PWD/$backend/runtime/src"
grep -q PS2_PILOT_NATIVE32 "$base/gs/gpu/gpu.cpp"
tmp=$(mktemp -d "$PWD/architecture.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
variant=$2
mode=${3:-audit}
units=(gs gpu dispatch)
case "$variant" in
  tokyo) [[ $game =~ ^(txrz|txrd2|txrd|txr3)$ ]]; units=(sio2 gs gpu interp vu_micro); script=tokyo_android;;
  rig) [[ $game == toca2 || $game == toca3 ]]; units=(sio2 gs gpu); script=pilot_rig;;
  dtm-turn) test "$game" = toca2; units=(sio2 gif gs gpu); script=pilot_gs; mode=$variant;;
  motegi) test "$game" = rre; units=(sio2 gs gpu); script=motegi;;
  toca-binding-check)
    [[ ($game == toca2 && -z ${4:-}) || ($game == toca3 && ${4:-} == joint) ]]
    test "${3:-}" = audit
    units=(sio2 gif gs gpu)
    variant=ordered
    mode=split
    script=toca_sound;;
  toca-sound|toca-minute|toca-clock|toca-split|toca-endurance|toca-place|toca-place-v2|toca-unpack|toca-stream|toca-burst|toca-leaf|toca-matrix|toca-clip|toca-box|toca-esum|toca-samples|toca-origins|toca-path1|toca-group|toca-hint|toca-role|toca-ram|toca-recip|toca-normal|toca-position|toca-bundle|toca-fixed)
    [[ $game == toca2 || $game == toca3 ]]
    test "${3:-}" = archive
    if [[ $variant == toca-minute ]]; then mode=minute; fi
    if [[ $variant == toca-clock ]]; then mode=clock; fi
    if [[ $variant == toca-split ]]; then mode=split; fi
    if [[ $variant == toca-box || $variant == toca-esum ]]; then
        [[ $game == toca3 && ${4:-} == joint ]]
        mode=split
    fi
    if [[ $variant =~ ^toca-(leaf|matrix|clip|samples|origins|path1|group|hint|role|ram|recip|normal|position|bundle|fixed)$ ]]; then
        [[ ($game == toca3 && ${4:-} == joint) || ($game == toca2 && -z ${4:-}) ]]
        mode=split
    fi
    if [[ $variant == toca-endurance ]]; then mode=endurance; fi
    if [[ $variant == toca-place ]]; then mode=place; fi
    if [[ $variant == toca-place-v2 ]]; then
        [[ $game == toca2 && -z ${4:-} ]]
        mode=place
    fi
    units=(sio2 gif gs gpu)
    if [[ $variant == toca-burst ]]; then
        [[ ($game == toca3 && ${4:-} == joint) || ($game == toca2 && -z ${4:-}) ]]
    fi
    if [[ $variant == toca-unpack || $variant == toca-stream || $variant == toca-burst ]]; then mode=${variant#toca-}; units+=(vif); fi
    if [[ $variant == toca-group ]]; then units+=(queue); fi
    if [[ $variant == toca-role ]]; then units+=(queue vif); fi
    if [[ $variant == toca-bundle ]]; then units+=(vif); fi
    variant=ordered
    script=toca_sound;;
  vu-probe) units=(sio2 gs gpu vu_micro); script=pilot_vu;;
  vu-shadow) [[ $game == toca3 && ${4:-} == joint ]]; units=(sio2 gs gpu vu_micro); script=vu_shadow;;
  vu-clock) test "$game" = toca3; units=(sio2 gs gpu vu_micro); script=pilot_clock;;
  ordered)
    [[ $game == toca2 || $game == toca3 ]]
    units=(sio2 gif gs gpu)
    script=pilot_ordered
    if [[ ${3:-} == timeline ]]; then units+=(queue); variant=ordered-trace; fi
    ;;
 timeline) [[ $game == toca2 || $game == rre ]]; units=(sio2 queue gs gpu); script=pilot_timeline;;
  fifo|fifo-window|fifo-writes|fifo-cost)
    test "$game" = sega
    script=sega_fifo
    mode=$variant
    units=(sio2 gs gpu)
    if [[ $variant != fifo ]]; then units+=(gif); fi
    if [[ $variant == fifo-writes ]]; then units+=(gs_wgsl); fi
    ;;
  floor|placement|gs-stream|wrc-matrix|wrc-trace|wrc-marks|wrc-window|wrc-cost|wrc-stage|wrc-views|wrc-view-marks|wrc-pass|wrc-wire|wrc-upload)
    script=pilot_floor
    units=(sio2 queue gif gs gpu interp vif)
    if [[ $variant == gs-stream || $variant == wrc-* ]]; then
        script=pilot_gs
        units=(sio2 gif gs gpu)
        if [[ $variant == wrc-* ]]; then
            test "$game" = wrc
            script=wrc_matrix
            mode=$variant
            if [[ $variant == wrc-upload ]]; then
                test "${3:-}" = archive
                variant=wrc-wire
            fi
            if [[ $variant == wrc-window ]]; then script=pilot_gs; fi
            if [[ $variant =~ ^wrc-(matrix|pass|wire|stage|trace|views)$ ]]; then units+=(system); fi
            if [[ $variant == wrc-wire ]]; then
                units+=(vif vu_micro)
            fi
            if [[ $variant == wrc-trace || $variant == wrc-views ]]; then units+=(vif vu_micro); fi
            if [[ $variant == wrc-marks || $variant == wrc-view-marks ]]; then units+=(gs_wgsl); fi
        fi
    fi
    if [[ $game == wrc ]]; then
        units+=(dispatch)
        mkdir "$tmp/vu"
        "$PWD/vurecomp-$backend" "$src/../../$repo/local/android/recorded-vu1" "$tmp/vu"
    fi
    ;;
 cpu) units=(); script=profile_cpu;;
 mesh) units=(vu_micro); script=profile_mesh;;
 strip) units=(gs); script=profile_strip;;
 batch|replay) script=mobile_batch;;
 source) units+=(vif vu_micro); script=mobile_source;;
 kernel)
    test "$game" = wrc
    script=native_kernel
    if [[ ${3:-audit} == pixels || ${3:-audit} == wave ]]; then units+=(gs_wgsl); fi
    mkdir "$tmp/vu"
    "$PWD/vurecomp-$backend" "$src/../../$repo/local/android/recorded-vu1" "$tmp/vu"
    ;;
 depth|segments)
    units+=(hwdraw hw_wgsl hw_sync_wgsl)
    script=mobile_$variant;;
 *) echo "Unknown pilot variant: $variant" >&2; exit 2;;
esac
python3 -B "$src/$script.py" "$base" "$tmp" "$game" "$mode"
output="$src/../../$repo/local/android"
if [[ ${4:-} == vu-pair ]]; then
    [[ $variant == ordered && $mode == archive ]]
    python3 -B "$src/vu_branch.py" "$tmp" "$game"
elif [[ ${4:-} == joint ]]; then
    [[ $game == toca3 && $variant =~ ^(rig|vu-probe|vu-shadow|ordered|ordered-trace|gs-stream)$ ]]
    python3 -B "$src/vu_joint.py" --link "$tmp"
    output="$output/private-controls/joint"
    mkdir -p "$output"
elif [[ ${4:-} == pixel-trace || ${4:-} == pixel-folded ]]; then
    [[ ( $game == txrd2 || ( $game == txrz && $4 == pixel-trace ) ) && $variant == tokyo && $mode == archive ]]
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,tokyo_trace; tokyo_trace.android(Path(sys.argv[1]),*sys.argv[2:])' "$tmp" "$4" "$game"
    units+=(gs_wgsl)
elif [[ ${4:-} == joined ]]; then
    [[ $variant == tokyo && $mode == archive ]]
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,wrc_matrix,wrc_wire; base,out=map(Path,sys.argv[1:]); wrc_matrix.joined_stats(base,out,tag="tokyo"); wrc_wire.reader(out,tokyo=True)' "$base" "$tmp"
    units+=(system)
elif [[ -n ${4:-} ]]; then
    exit 2
fi
if [[ $2 =~ ^toca-(leaf|matrix|clip|esum)$ ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_leaf_device; toca_leaf_device.link(Path(sys.argv[1]),sys.argv[2],matrix=sys.argv[3]=="toca-matrix",clip=sys.argv[3]=="toca-clip",esum=sys.argv[3]=="toca-esum")' "$tmp" "$game" "$2"
fi
if [[ $2 == toca-box ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_box_device; toca_box_device.link(Path(sys.argv[1]))' "$tmp"
fi
if [[ $2 == toca-recip ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_recip_device; toca_recip_device.link(Path(sys.argv[1]),sys.argv[2])' "$tmp" "$game"
fi
if [[ $2 == toca-normal ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_normal_device; toca_normal_device.link(Path(sys.argv[1]),sys.argv[2])' "$tmp" "$game"
fi
if [[ $2 == toca-position ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_position_device; toca_position_device.link(Path(sys.argv[1]),sys.argv[2])' "$tmp" "$game"
fi
if [[ $2 == toca-fixed ]]; then
    PYTHONPATH="$src" python3 -B -c 'from pathlib import Path; import sys,toca_fixed_device; toca_fixed_device.link(Path(sys.argv[1]),sys.argv[2])' "$tmp" "$game"
fi
if [[ $2 == toca-samples || $2 == toca-binding-check ]]; then
    python3 -B "$src/toca_samples.py" --instrument "$tmp"
fi
if [[ $2 == toca-origins ]]; then
    python3 -B "$src/toca_origins.py" --instrument "$tmp"
fi
if [[ $2 == toca-path1 ]]; then
    python3 -B "$src/toca_scan.py" "$tmp" "$game"
fi
if [[ $2 == toca-group ]]; then
    python3 -B "$src/toca_group_device.py" "$tmp" "$game"
fi
if [[ $2 == toca-hint ]]; then
    python3 -B "$src/toca_hint.py" "$tmp"
fi
if [[ $2 == toca-place-v2 ]]; then
    python3 -B "$src/toca_affinity.py" "$tmp"
fi
if [[ $2 == toca-role ]]; then
    python3 -B "$src/toca_role_device.py" "$tmp" "$game"
fi
if [[ $2 == toca-bundle ]]; then
    python3 -B "$src/toca_bundle_device.py" "$tmp" "$game"
fi
if [[ $2 == toca-ram ]]; then
    python3 -B "$src/toca_ram_device.py" "$tmp" "$game"
fi
if [[ $variant == replay ]]; then
    python3 -B "$src/mobile_checkpoint.py" "$game" "$tmp"
fi
if [[ $variant == kernel || ( $game == wrc && ( $variant == floor || $variant == placement || $variant == gs-stream || $variant == wrc-* ) ) ]]; then
    aarch64-linux-android28-clang++ -std=gnu++20 -O3 -DNDEBUG -ffp-contract=off -fstack-protector-strong -fPIC -I"$base" -I"$base/../include" -I"$src" -c "$tmp/kernel.cpp" -o "$tmp/kernel.o"
fi
cp "gpu-$backend/libps2runtime.a" "$tmp/runtime.a"
for unit in "${units[@]}"; do
 includes=()
 if [[ $unit == sio2 ]]; then includes+=("-I$base/iop"); fi
  aarch64-linux-android28-clang++ -std=gnu++20 -DPS2_GPU -DANDROID -D__BIONIC_NO_PAGE_SIZE_MACRO -O3 -DNDEBUG -ffunction-sections -fdata-sections -fstack-protector-strong -funwind-tables -fPIC "${includes[@]}" -I"$base/gs" -I"$base/gs/gpu" -I"$base" -I"$base/../include" -I"$backend/recomp" -I"$PWD/wg/include" -I"$src" -c "$tmp/$unit.cpp" -o "$tmp/$unit.cpp.o"
  if [[ $2 == toca-burst && $unit == vif ]]; then
      echo "1bc5600c63f2845055518bae767e5e80811b1e55c9bb04a0ca1bde0508e5b879  $tmp/vif.cpp.o" | sha256sum -c -
  fi
  if [[ $2 == toca-group && $unit == queue ]]; then
      cmp "$tmp/queue.cpp.o" "$PWD/ordered-host/arm-group-v1.o"
  fi
  if [[ $2 == toca-role && $unit =~ ^(vif|queue)$ ]]; then
      cmp "$tmp/$unit.cpp.o" "$PWD/ordered-host/arm-role-v2-$unit.cpp.o"
  fi
  if [[ $2 == toca-bundle && $unit == vif ]]; then
      cmp "$tmp/vif.cpp.o" "$PWD/ordered-host/arm-bundle-v2-vif.cpp.o"
  fi
 [[ $(llvm-ar t "$tmp/runtime.a" | grep -Fxc "$unit.cpp.o") == 1 ]]
 llvm-ar rcs "$tmp/runtime.a" "$tmp/$unit.cpp.o"
done
# Place only staged outputs in the private build subdirectory.
export tmp
bash "$tmp/link.sh" "$game" arm64-v8a
if [[ $2 == toca-binding-check ]]; then
    # Link the same protected controller twice. Neither library goes to a device.
    python3 -B "$src/toca_binding.py" "$game" "$tmp"
    exit 0
fi
if [[ $variant == cpu ]]; then
    cp "$tmp/native.nm" "$src/../../$repo/local/android/$game-cpu.nm"
fi
bash "$tmp/package.sh" "$game"
if [[ $variant == kernel && ${3:-audit} == interactive ]]; then variant=mesh-play; fi
if [[ $variant == wrc-* ]]; then variant=${variant#wrc-}; fi
if [[ $variant == floor || $variant == placement ]]; then
    variant=$variant-$3
    cp "$tmp/native.nm" "$src/../../$repo/local/android/$game-$variant.nm"
fi
if [[ $variant == ordered || $variant == ordered-trace || $variant == tokyo || $variant == wire || $variant == motegi ]]; then
    apk="$tmp/packages/$game/$game.apk"
    digest=$(sha256sum "$apk" | cut -d' ' -f1)
    dest="$src/../../$repo/local/android/private-controls/${digest:0:12}"
    mkdir -p "$dest"
    if [[ ! -e "$dest/$game-$variant.apk" ]]; then cp "$apk" "$dest/$game-$variant.apk"; fi
    cmp "$apk" "$dest/$game-$variant.apk"
    if [[ $2 == toca-samples || $2 == toca-origins ]]; then
        for proof in module.json symbols.nm.gz; do
            if [[ ! -e "$dest/$proof" ]]; then cp "$tmp/$proof" "$dest/$proof"; fi
            cmp "$tmp/$proof" "$dest/$proof"
            sha256sum "$dest/$proof"
        done
    fi
    echo "Archived $game-$variant.apk $digest"
    if [[ ${3:-} == archive ]]; then exit 0; fi
fi
# A local shortcut may be a hard link to an immutable measured APK.
# Replace the directory entry, never truncate a previous build in place.
target="$output/$game-$variant.apk"
publish=$(mktemp -d "$output/.publish.XXXXXXXX")
trap 'rm -rf -- "$tmp" "$publish"' EXIT
if [[ $variant == ordered || $variant == ordered-trace || $variant == tokyo || $variant == wire || $variant == motegi ]]; then
    ln "$dest/$game-$variant.apk" "$publish/package.apk" ||
        cp "$tmp/packages/$game/$game.apk" "$publish/package.apk"
else
    cp "$tmp/packages/$game/$game.apk" "$publish/package.apk"
fi
cmp "$tmp/packages/$game/$game.apk" "$publish/package.apk"
if [[ ! "$publish/package.apk" -ef "$target" ]]; then mv -f "$publish/package.apk" "$target"; fi
