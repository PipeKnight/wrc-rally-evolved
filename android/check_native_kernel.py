"""Run against the user's locally generated VU program using synthetic data."""
from pathlib import Path
import tempfile
import subprocess as sp
from native_kernel import KEY,wrapper,specialize

def run():
    src=Path(__file__).parent.resolve()
    recordings=src.parents[1]/"wrc-rally-evolved/local/android"
    with tempfile.TemporaryDirectory(dir=".") as vu:
        sp.run(["./vurecomp-engine-wrc",recordings/"recorded-vu1",vu,"--vu0-dir",recordings/"recorded-vu0"],check=True,stdout=sp.DEVNULL)
        generated=next(f.read_text() for f in Path(vu).glob("vu1_*.cpp") if KEY+"_b(" in f.read_text())
    cpp='#define CHECK_MESH 1\n#include "wrc_strip.hpp"\nnamespace native_strip {\n'
    cpp+=wrapper.split("static void entry(")[0].replace("@KERNEL@",specialize(generated))
    cpp+=r"""
}
namespace ps2::vu { std::uint32_t entry(){return 3728;} }
#include <random>
int main() {
    using namespace native_strip;
    std::mt19937 rand(7);
    for(unsigned t=0;t<4096;++t) {
        alignas(16) u32 words[4096];
        for(auto& x:words)x=static_cast<int16_t>(rand());
        Vu0Regs r{};
        for(auto& v:r.vf)for(auto& x:v.w) {
            float f=int16_t(rand())/4096.f;
            std::memcpy(&x,&f,4);
        }
        r.vf[0]={};r.vf[0].w[3]=0x3f800000u;
        r.status=0xc0;
        r.vi[2]=t&1?326:523;r.vi[15]=t&2?163:0;r.vi[7]=13;
        words[r.vi[15]*4]=0x8000+2+t%63;
        auto* mem=reinterpret_cast<u8*>(words);
        if(!check(r,mem))return 1;
        // Same input with different camera, lights and prefetched data.
        auto hits=stats.hits;
        std::swap(r.vf[2],r.vf[9]);
        words[(r.vi[15]+1+2*(2+t%63))*4+3]^=1;
        if(!check(r,mem)||stats.hits!=hits+1)return 2;
        // Attribute-only mutation, deliberately invisible to the slot selector.
        words[(r.vi[15]+1)*4+6]^=0x80;
        if(!check(r,mem)||stats.hits!=hits+1)return 3;
        auto before=stats.eligible;
        u32 hop=0;
        auto reject=[](unsigned){std::abort();};
        auto copy=r;
        copy.vi[2]=copy.vi[15];
        if(execute(copy,mem,hop,reject))return 4;
        copy=r;copy.status=0;
        if(execute(copy,mem,hop,reject))return 5;
        words[r.vi[15]*4]=0x8041;
        if(execute(r,mem,hop,reject)||before!=stats.eligible)return 6;
    }
    stats.print();
    return stats.failed || stats.eligible!=3*4096;
}
"""
    with tempfile.TemporaryDirectory(dir=".") as d:
        path=Path(d)/"test.cpp"
        path.write_text(cpp)
        exe=path.with_suffix("")
        sp.run(["clang++-18","-std=c++20","-ffp-contract=off","-U__SSE2__","-O2","-Iengine-wrc/runtime/include","-Iengine-wrc/runtime/src","-I"+str(src),path,"-o",exe],check=True)
        sp.run([exe],check=True)
if __name__=="__main__":run()
