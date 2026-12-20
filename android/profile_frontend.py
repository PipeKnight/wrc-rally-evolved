"""Instrument the VIF1 -> VU1 -> GIF boundary in disposable Android builds only."""
from pathlib import Path
import json
import sys

def once(source, before, after):
    if source.count(before)!=1:
        raise ValueError(f"review staged engine near {before!r}")
    return source.replace(before,after)

def generate(base, out, game):
    src=Path(__file__).parent
    route=json.loads((src/"pilot-routes.json").read_text())[game]
    first={"sega":10820,"wrc":14320,"toca3":6100,"toca2":6500,"rre":6310}[game]
    last=first+40
    if not route["start"]<first<last<route["limit"]: raise ValueError("outside timed race")
    header=f'#define PROBE_START {first}\n#define PROBE_END {last}\n#include "frontend_profile.hpp"\n'
    vu=(base/"vu_micro.cpp").read_text()
    # One logical entry includes the cached fast path, chained jumps and final deferred kick.
    # Read the cache key after lookup has populated it. No extra lookup on the hot path.
    a='    g_chaining = true;'
    vu=once(vu,a,a+'''
    const auto probe_pc = pc;
    pilot_frontend::Measure scope(frame_count());''')
    b='    g_chaining = false;'
    vu=once(vu,b, b+'''
    scope.identify(g_entries[(probe_pc & 16383u) >> 3].key, probe_pc);''')
    b='    g_kicks[g_kick_count++ & 7u]'
    vu=once(vu,b,'    pilot_frontend::kick(count);\n'+b)
    vif=(base/"vif.cpp").read_text()
    c='    if (!num) num = 256;\n    std::uint32_t addr = cmd & 0x3FFu;'
    vif=once(vif,c,c+'''
    if (unit == 1 && !dry)
        pilot_frontend::state().input(ps2::frame_count(), data, 4 * unpack_words(cmd,u,num));''')
    for file,content in [('vu_micro.cpp',vu),('vif.cpp',vif)]:
        (out/file).write_text(header+content)
    link=once((src/"link.sh").read_text(),'"$runtime/libps2runtime.a" "${libs[@]}"','"$tmp/runtime.a" "${libs[@]}"')
    link=once(link,'out=packages/', 'out=$tmp/packages/')
    (out/"link.sh").write_text(link)
    package=(src/"package.sh").read_text().replace('packages/$game', '$tmp/packages/$game')
    if 'packages/' in package.replace('$tmp/packages/',''):
        raise ValueError("review package directories")
    (out/"package.sh").write_text(package)

if __name__=="__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
