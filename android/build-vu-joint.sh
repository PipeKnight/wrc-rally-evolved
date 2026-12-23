#!/usr/bin/env bash
# Only replace units with audited P/Q changes, keeping the control archive intact.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
export PATH="$PWD/android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin:$PATH"
tmp=$(mktemp -d "$PWD/vu-joint.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
python3 -B "$src/vu_joint.py" "$tmp"
control=arm64-v8a-toca3-vu.a
cp "$control" "$tmp/joint.a"
for unit in "$tmp"/toca3/before/vu1_*.cpp; do
    name=$(basename "$unit" .cpp)
    cmp -s "$unit" "$tmp/toca3/after/$name.cpp" && continue
    for arm in before after; do
        aarch64-linux-android28-clang++ -std=c++20 -fPIC -O3 -DNDEBUG -ffp-contract=off \
            -Iengine/runtime/include -Iengine/runtime/src -Dgen=mobile_gen -Dregister_generated_vu=register_mobile_vu \
            -c "$tmp/toca3/$arm/$name.cpp" -o "$tmp/toca3/$arm/$name.o"
    done
    cmp "$tmp/toca3/before/$name.o" <(llvm-ar p "$control" "$name.o")
    llvm-ar rcs "$tmp/joint.a" "$tmp/toca3/after/$name.o"
    echo "Reconstructed $name.o from the control and replaced it in the candidate"
done
cmp <(llvm-ar p "$control" vu1_table.o) <(llvm-ar p "$tmp/joint.a" vu1_table.o)
cmp <(llvm-nm -g --defined-only "$control" | awk '$2=="T" {print $3}' | sort) \
    <(llvm-nm -g --defined-only "$tmp/joint.a" | awk '$2=="T" {print $3}' | sort)
if cmp -s "$tmp/joint.a" "$control"; then exit 1; fi
mv "$tmp/joint.a" arm64-v8a-toca3-vu-joint.a
mv "$tmp/vurecomp-joint" vurecomp-joint
sha256sum vurecomp-joint "$control" arm64-v8a-toca3-vu-joint.a
