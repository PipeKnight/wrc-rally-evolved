#!/usr/bin/env bash
# Local use only. The first path is the prepared WRC backend. The remaining
# paths are retained work-*/src folders from the same disc, in load order.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
if [[ $# != 9 ]]; then
 echo "Usage: bash prepare-wrc.sh PREPARED_WRC_ENGINE BOOT_SRC NEXT_SRC ... LAST_SRC (8 code windows)" >&2
 exit 2
fi
test -f wrc/table.cpp
test ! -e engine-wrc && test ! -e wrc-offline || { echo "Use a fresh staging directory." >&2; exit 2; }
for header in generated.hpp ee_live.hpp cpu.hpp; do
 cmp "engine/runtime/include/ps2/$header" "$1/runtime/include/ps2/$header"
done
test -f "$1/runtime/src/system.cpp"
python3 -B - "$src/../scripts" "$1" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ps2nr_sdk import GAME, REV
if (Path(sys.argv[2]) / "PIPEKNIGHT").read_text().splitlines() != [GAME, REV]:
    raise SystemExit("Use the pinned WRC: Rally Evolved ps2nr SDK.")
PY
mkdir engine-wrc
cp -R "$1"/{cmake,host,runtime,recomp,CMakeLists.txt,tests} engine-wrc/
sed -i '/#include "gs\/gpu\/hwdraw.hpp"/d;/gs::gpu::hw::read_switches()/d' engine-wrc/runtime/src/system.cpp
sed -i -E 's/std::atomic_ref<std::uint32_t>\(([^)]+)\).load\(std::memory_order_relaxed\)/__atomic_load_n(\&\1, __ATOMIC_RELAXED)/g' engine-wrc/runtime/src/kernel.cpp
if grep -q 'std::atomic_ref' engine-wrc/runtime/src/kernel.cpp; then echo 'Review Android atomic loads for this backend' >&2; exit 1; fi
shift
first=$1
shift
python3 -B "$src/static_ee.py" "$first" wrc-offline "$@"
