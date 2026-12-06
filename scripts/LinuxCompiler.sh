#!/usr/bin/env bash
set -euo pipefail

sdk=${WRC_SDK:?The portable Linux tools are not configured.}
name=${0##*/}
if [[ $name == pkg-config ]]; then
    export PKG_CONFIG_LIBDIR="$sdk/lib/pkgconfig:$sdk/share/pkgconfig"
    exec "$sdk/bin/pkg-config.bin" --define-prefix "$@"
fi
# Pass each SDK path as one argument so spaces in the player's data path stay intact.
exec "$sdk/bin/$name" --no-default-config -Qunused-arguments --target=x86_64-conda-linux-gnu \
    --sysroot="$sdk/x86_64-conda-linux-gnu/sysroot" --gcc-toolchain="$sdk" \
    --ld-path="$sdk/bin/ld.lld" -isystem "$sdk/include" "-L$sdk/lib" "-Wl,-rpath,$sdk/lib" "$@"
