"""Private Android diagnostics. No modifications in the pinned engines."""
from pathlib import Path
import sys
from profile_frontend import once

def generate(base, out, game):
    src=Path(__file__).parent
    if game!="wrc": raise ValueError("This exclusion test requires a WRC probe route")
    vu=(base/"vu_micro.cpp").read_text()
    a='    g_chaining = true;'
    vu=once(vu,a,'''    static const bool exclusion = std::getenv("PILOT_EXCLUSION") != nullptr;
    if (exclusion) {
        mobile_probe::begin(frame_count(),pc);
        if(mobile_probe::mode==3) return;
    }
'''+a)
    b='        q += body;\n        count += body;\n        done = eop;'
    vu=once(vu,b,'''        if (mobile_probe::collect)
            mobile_probe::packet(tag, qword(u,q-1), body, g_trace_vu1_pc);
'''+b)
    b='    g_kicks[g_kick_count++ & 7u]'
    vu=once(vu,b,'''    if (mobile_probe::mode==2 || (mobile_probe::mode==1 && mobile_probe::pc==0x1810)) return;
'''+b)
    (out/"vu_micro.cpp").write_text('#include "mesh_probe.hpp"\n'+vu)
    app=(src/"game.cpp").read_text()
    app=once(app,'if(submit && worker)', 'if(worker) setenv("PILOT_EXCLUSION","1",1);\n    if(submit && worker)')
    app=once(app,'if(env && (f%500==0', 'if(env && (f==14240 || f==14290 || f%500==0')
    (out/"game.cpp").write_text(app)
    link=once((src/"link.sh").read_text(),'"$runtime/libps2runtime.a" "${libs[@]}"','"$tmp/runtime.a" "${libs[@]}"')
    link=once(link,'"$src/game.cpp"','-I"$src" "$tmp/game.cpp"')
    link=once(link,'out=packages/', 'out=$tmp/packages/')
    (out/"link.sh").write_text(link)
    package=(src/"package.sh").read_text().replace('packages/$game', '$tmp/packages/$game')
    if 'packages/' in package.replace('$tmp/packages/',''):
        raise ValueError("review package directories")
    (out/"package.sh").write_text(package)

if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
