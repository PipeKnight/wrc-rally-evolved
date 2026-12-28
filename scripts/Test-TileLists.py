"""Compare two prepared backends' CPU tile lists on the same synthetic batches."""
from pathlib import Path
import argparse
import os
import subprocess
import tempfile


def builder(folder):
    source = (folder / "runtime/src/gs/gpu/tiles.cpp").read_text(encoding="utf-8")
    start = source.index("float u2f(")
    end = source.index("// ---- PS2_TILE_LOG",start)
    config = source.index("void configure(int scale")
    body = source[start:end] + source[config:source.index("Lists build_now(", config)]
    # Some backends also expose an optional native triangle bounds path.
    args = ", sample" if "bool native_bounds" in source[config:source.index("{", config)] else ""
    return body + """
void settings(int scale, int tile, bool sample, double ratio) {
    configure(scale, tile, ratio >= 0, ratio""" + args + """);
    enable_sample_spans(sample);
}
"""


TEST = r"""
#include "tiles.hpp"
#include <cassert>
#include <chrono>
#include <algorithm>
#include <cstring>
#include <cmath>
#include <cstdio>
#include <random>
#include <vector>
using namespace ps2::gs::gpu::tiles;
namespace old_path {
@old@
}
namespace new_path {
@new@
}
using Buffer = std::vector<std::uint32_t>;
std::uint32_t *grow(void *context, std::size_t n) {
    auto& words = *static_cast<Buffer*>(context);
    words.resize(n);
    return words.data();
}
Buffer make_batch(unsigned n, unsigned seed) {
    std::mt19937 rand(seed);
    Buffer batch(n*kPrimWords);
    for (unsigned i=0; i<n; ++i) {
        auto *r=batch.data()+i*kPrimWords;
        const unsigned x=rand()%496, y=rand()%464;
        const unsigned w=rand()%16, h=rand()%16;
        r[1]=i%8<5 ? 0 : (1+i%3);
        r[2]=x|(y<<16); r[3]=(x+w)|((y+h)<<16);
        float tri[]={float(x),float(y),float(x+w),float(y),float(x),float(y+h),
                     w*h ? 1.f/float(w*h) : 0.f};
        if (i%2) {
            std::swap(tri[2],tri[4]); std::swap(tri[3],tri[5]);
            tri[6]=-tri[6];
        }
        std::memcpy(r+4,tri,sizeof tri);
        r[27]=rand()%8;
    }
    return batch;
}
template<class B> Lists run(B& b,const Buffer& batch, Buffer& out, bool split) {
    const unsigned n=batch.size()/kPrimWords;
    if (!split) return b.build(batch.data(),n,grow,&out);
    b.begin();
    b.add(batch.data(),0,n/3);
    b.abandon();
    b.begin();
    b.add(batch.data(),0,n/2);
    b.add(batch.data(),n/2,n);
    return b.finish(grow,&out);
}
void setup(int scale,int tile,bool sample,double ratio) {
    old_path::settings(scale,tile,sample,ratio);
    new_path::settings(scale,tile,sample,ratio);
}
template<class B> double bench(B& b,const Buffer& batch, Buffer& out) {
    const auto t=std::chrono::steady_clock::now();
    for (unsigned i=0;i<80;i++) run(b,batch,out,false);
    return std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t).count()/80;
}
int main(int argc,char**) {
    Buffer a,b;
    unsigned tests=0, stripped=0;
    for (int tile:{4,8,16,12}) for (int scale:{1,2,3,4,6,8}) {
        if (tile==4 && scale>4) continue;  // bound scratch use
        for (double ratio:{-1.,0.,1.5,4.}) for(bool sample:{false,true}) {
            setup(scale,tile,sample,ratio);
            for(unsigned n:{0,1,7,128,1000,3,39,0}) {
                auto input=make_batch(n,++tests);
                Lists x=run(old_path::g_own,input,a,false);
                Lists y=run(new_path::g_own,input,b,tests%2==0);
                stripped += x.strips != 0 && x.total != 0;
                assert(x.tiles==y.tiles && x.total==y.total && x.words==y.words);
                assert(x.table==y.table && x.strips==y.strips && a==b);
            }
        }
    }
    assert(stripped && stripped < tests);
    std::printf("PASS %u identical batches\n",tests);
    if (argc>1) {
        auto input=make_batch(8192,127);
        for (double ratio:{-1.,4.}) {
            setup(1,8,true,ratio);
            for (int i=0; i<10; i++) {
                double x,y;
                if (i%2) {y=bench(new_path::g_own,input,b);x=bench(old_path::g_own,input,a);}
                else {x=bench(old_path::g_own,input,a);y=bench(new_path::g_own,input,b);}
                assert(a==b);
                std::printf("us %.1f %.3f %.3f\n",ratio,x,y);
            }
        }
    }
}
"""

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline",type=Path)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("--compiler",default="clang++")
    parser.add_argument("--bench",action="store_true")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        cpp=Path(temp)/"tile-test.cpp"
        cpp.write_text(TEST.replace("@old@",builder(args.baseline)).replace("@new@",builder(args.candidate)),encoding="utf-8")
        exe=cpp.with_suffix(".exe" if os.name=="nt" else ".out")
        includes=args.candidate/"runtime/src/gs/gpu"
        subprocess.run([args.compiler,"-std=c++20","-O3","-ffp-contract=off","-I",str(includes),
                        *(["-static"] if os.name=="nt" else []),str(cpp),"-o",str(exe)],check=True)
        subprocess.run([exe,*(["bench"] if args.bench else [])],check=True,timeout=120)

if __name__=="__main__":
    main()
