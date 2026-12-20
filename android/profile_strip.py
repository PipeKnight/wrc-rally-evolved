"""Private Android diagnostics. No modifications in the pinned engines."""
from pathlib import Path
import sys
from profile_frontend import once

def generate(base, out, game):
    src=Path(__file__).parent
    gs=(base/"gs/gs.cpp").read_text()
    anchor="void write_packed_run(const std::uint8_t *data, std::uint32_t count, std::uint64_t regs, std::uint32_t nreg, std::uint32_t reg) {"
    gs=once(gs,anchor,anchor+'''
#ifdef PS2_GPU
    if (mobile_strip::accepts(count,regs,nreg,reg,g_state.prim,g_state.count)
            && !gsseq() && !trace::any() && !cpu_raster() && gpu::scale()==1) {
        const auto batch=mobile_strip::execute<Vertex>(g_state,data,count/3,[](const Vertex* vertices){
            gpu::draw(g_state,vertices,3);
        });
        g_primitives+=batch.shapes;
        g_writes[5]+=batch.vertices-batch.adc;
        g_writes[13]+=batch.adc;
        static std::uint64_t batches,vertices,draws,rejects;
        ++batches;vertices+=batch.vertices;draws+=batch.shapes;rejects+=batch.rejected;
        if ((batches & 262143u)==1)
            std::fprintf(stderr,"[strip-batch] runs=%llu vertices=%llu shapes=%llu rejected=%llu\\n",
                (unsigned long long)batches,(unsigned long long)vertices,(unsigned long long)draws,(unsigned long long)rejects);
        return;
    }
#endif''')
    (out/"gs.cpp").write_text('#include "strip_span.hpp"\n'+gs)
    link=once((src/"link.sh").read_text(),'"$runtime/libps2runtime.a" "${libs[@]}"','"$tmp/runtime.a" "${libs[@]}"')
    link=once(link,'out=packages/', 'out=$tmp/packages/')
    (out/"link.sh").write_text(link)
    package=(src/"package.sh").read_text().replace('packages/$game', '$tmp/packages/$game')
    if 'packages/' in package.replace('$tmp/packages/',''):
        raise ValueError("review package directories")
    (out/"package.sh").write_text(package)

if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
