#!/usr/bin/env bash
# Run in a new private work directory. All inputs are local, trusted build trees.
set -euo pipefail
umask 077
if [[ $# != 4 && $# != 6 ]]; then echo "Usage: bash prepare.sh ENGINE GENERATED_RRE GENERATED_TOCA2 GENERATED_TOCA3 [GENERATED_SEGA GENERATED_WRC]" >&2; exit 2; fi
for dir in engine rre toca2 toca3 sega wrc; do
  [[ ! -e $dir ]] || { echo "Use a fresh staging directory ($dir exists)." >&2; exit 1; }
done
for input in "${@:2}"; do test -f "$input/table.cpp"; done
test -f "$1/runtime/src/system.cpp"
mkdir engine rre toca2 toca3
cp -R "$1"/{cmake,host,runtime,recomp,CMakeLists.txt,tests} engine/
cp -R "$2/." rre/
cp -R "$3/." toca2/
cp -R "$4/." toca3/
if [[ $# == 6 ]]; then
  mkdir sega wrc
  cp -R "$5/." sega/
  cp -R "$6/." wrc/
  python3 -B - "$(dirname "$0")" <<'PY'
import sys, pathlib
sys.path.insert(0,sys.argv[1])
from relink_ee import instrument
p=pathlib.Path("engine/runtime/src/dispatch.cpp")
p.write_text(instrument(p.read_text()))
PY
fi
# The pilot links the software renderer. NDK r27c libc++ lacks atomic_ref.
sed -i '/#include "gs\/gpu\/hwdraw.hpp"/d;/gs::gpu::hw::read_switches()/d' engine/runtime/src/system.cpp
sed -i -E 's/std::atomic_ref<std::uint32_t>\(([^)]+)\).load\(std::memory_order_relaxed\)/__atomic_load_n(\&\1, __ATOMIC_RELAXED)/g' engine/runtime/src/kernel.cpp
if grep -q 'std::atomic_ref' engine/runtime/src/kernel.cpp; then echo 'Review Android atomic loads for this backend' >&2; exit 1; fi
