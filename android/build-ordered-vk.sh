#!/usr/bin/env bash
# Two ordered subpasses on the private Android device, without ROAA.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
ndk="$PWD/android-ndk-r29"
tmp=$(mktemp -d "$PWD/subpass.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
shader(){
    local name=$1
    shift
    "$ndk/shader-tools/linux-x86_64/glslc" -O --target-env=vulkan1.1 -mfmt=c "$@" -o "$tmp/$name.inc"
}
shader vertex "$src/ordered.vert"
shader produce "$src/ordered.frag"
shader consume -DCONSUMER "$src/ordered.frag"
"$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android28-clang++" -std=c++20 -O2 -Wall \
    -static-libstdc++ -I"$tmp" "$src/ordered_vk.cpp" -lvulkan -o gs-subpass
sha256sum gs-subpass
