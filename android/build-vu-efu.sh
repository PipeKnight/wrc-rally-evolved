#!/usr/bin/env bash
# Offline differential replay for the private SLUS-21182 corpus.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
export PATH="$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
tmp=$(mktemp -d "$PWD/vu-efu.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
python3 -B "$src/vu_efu_stage.py" "$tmp" "$src/../../toca-race-driver-3/local/android/recorded-vu1"
cc=aarch64-linux-android28-clang++
opts=(-std=gnu++20 -O3 -DNDEBUG -ffp-contract=off -ffunction-sections -fdata-sections
      -I"$tmp" -Iengine/runtime/src -Iengine/runtime/include -Iengine/recomp)
for name in traced joint; do
    "$cc" "${opts[@]}" -Dgen="${name}_gen" -Dregister_generated_vu="register_${name}_vu" \
        -c "$tmp/$name.cpp" -o "$tmp/$name.o"
done
exe=vu-efu
extra=()
if [[ ${1:-} == joint ]]; then
    exe=vu-efu-joint
    lib=arm64-v8a-toca3-vu-joint.a
    llvm-nm -g --defined-only "$lib" | awk '$2=="T" {n=$3;sub(/10mobile_gen/,"10fixed_genx",n);sub(/18register_mobile_vu/,"17register_fixed_vu",n);if(n==$3)exit 1;print $3,n}' > "$tmp/names"
    llvm-objcopy --redefine-syms="$tmp/names" "$lib" "$tmp/fixed.a"
    llvm-ranlib "$tmp/fixed.a"
    extra=(-DCHECK_JOINT_ARCHIVE "$tmp/fixed.a")
    sha256sum "$lib"
fi
"$cc" "${opts[@]}" -static-libstdc++ -Wl,--gc-sections "$src/vu_efu.cpp" \
    "$tmp/traced.o" "$tmp/joint.o" arm64-v8a-toca3-vu.a "${extra[@]}" -o "$tmp/$exe"
mv "$tmp/$exe" "$exe"
sha256sum "$exe" arm64-v8a-toca3-vu.a
