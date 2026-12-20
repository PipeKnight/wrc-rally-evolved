"""Private Android diagnostics. No modifications in the pinned engines."""
from pathlib import Path
import sys
from profile_frontend import once

def generate(base, out, game):
    src=Path(__file__).parent
    app=(src/"game.cpp").read_text()
    first={"wrc":14300,"sega":10800,"toca2":6500,"toca3":6000,"rre":6300}[game]
    app=once(app,'const unsigned f=ps2::gs::present_frame();',f'''const unsigned f=ps2::gs::present_frame();
        if (probeEnv && f=={first}) mobile_clock::start(1);
        if (probeEnv && f=={first+200}) mobile_clock::finish(1);''')
    app=once(app,'o.on_vblank=[&]{',f'''o.on_vblank=[&]{{
        if (probeEnv && ps2::frames_run()=={first}) mobile_clock::start(0);
        if (probeEnv && ps2::frames_run()=={first+200}) mobile_clock::finish(0);''')
    (out/"game.cpp").write_text('#include "cpu_probe.hpp"\n'+app)
    link=(src/"link.sh").read_text()
    link=once(link,',-s,-soname',',-soname')
    link+='\nllvm-nm -n -S --defined-only "$out/libpilot.so" > "$tmp/native.nm"\nllvm-strip --strip-all "$out/libpilot.so"\n'
    link=once(link,'"$src/game.cpp"','-I"$src" "$tmp/game.cpp"')
    link=once(link,'out=packages/', 'out=$tmp/packages/')
    (out/"link.sh").write_text(link)
    package=(src/"package.sh").read_text().replace('packages/$game', '$tmp/packages/$game')
    if 'packages/' in package.replace('$tmp/packages/',''):
        raise ValueError("review package directories")
    (out/"package.sh").write_text(package)

if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
