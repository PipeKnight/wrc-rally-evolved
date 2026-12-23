"""Compile the pinned GS address tables, transfer, coalescer and worker against a local FIFO harness."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile


def fragment(src,a,b):
    p=src.index(a)
    return src[p:src.index(b,p)]


def generate(path):
    src=(path/"gs.cpp").read_text()
    header=(path/"gs.hpp").read_text()
    # Keep only simulator infrastructure outside the transfer. Execute queue
    # messages synchronously, or explicitly delay non-blocking discards.
    code=r"""
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <vector>
using namespace std;
namespace ps2::os { string env(const char* key){return getenv(key);} }
unsigned frames_run(){return 0;}
"""+fragment(header,"inline constexpr std::uint32_t kMemorySize","extern State")+r"""
State g_state{};
uint8_t g_memory[kMemorySize]{};
atomic<unsigned> g_downloads{};
"""+fragment(src,"struct Transfer {","void raise(std::uint32_t bit)") + fragment(
        src,"std::uint32_t bits_per_pixel(","void remember(")+fragment(
        src,"std::uint32_t read_pixel(","void write_pixel(")+r"""
uint8_t g_carry[4];
size_t g_carried=0;
void local_copy(){abort();}
bool cpu_raster(){return false;}
void exact_download(){}
void trxdir(uint64_t value){
    auto& s=g_state;
"""+fragment(src,"        s.trxdir = value;","        break;")+r"""
}
"""+fragment(src,"void note_transfer(","std::uint64_t read_privileged(")+r"""
namespace queue {
enum {kDownload=1};
struct Msg{unsigned arg0,arg1;};
unsigned discards=0;
bool delay=false;
vector<Msg> backlog;
void worker(Msg h,const void* payload){
    switch(kDownload){
"""+fragment(src,"        case queue::kDownload: {","        case queue::kDownloadTrip:")+r"""
    }
}
void drain(){
    uintptr_t zero=0;
    for(auto h:backlog) worker(h,&zero);
    backlog.clear();
}
void post(int type,unsigned q,unsigned action,const uintptr_t* ptr,size_t n){
    assert(type==kDownload && n==sizeof(uintptr_t) && action<=2);
    if(action==2){
        ++discards;
        assert(!*ptr);
        if(delay){backlog.push_back({q,action});return;}
    }
    drain();
    worker({q,action},ptr);
}
enum class Wait { Download };
void wait(atomic<unsigned>&,unsigned,Wait){abort();}
}
void host_read(uint8_t* data,uint32_t qwords) {
"""+fragment(src,"    DownloadKey key = g_shadow;","    if (!queue::active())")+r"""
    const size_t bytes=qwords*16;
    const uint32_t kind=(key.buf>>24)&63;
    assert(kind==PSMZ24);
"""+fragment(src,"    static const bool coalesce = ","    if (!depth) remember(key, data, bytes);")+r"""
}
void reset_host(){
"""+fragment(src,"    g_tail.size = 0;\n    g_shadow = DownloadKey{};","    {")+r"""
}
"""+(Path(__file__).parent/"check_sega_fifo.cpp").read_text()
    return code.replace("queue::notify(g_downloads);","assert(g_downloads.load());")


def check(path):
    code=generate(path/"runtime/src/gs")
    print(path,hashlib.sha256(code.encode()).hexdigest(),flush=True)
    with tempfile.TemporaryDirectory() as work:
        binary=Path(work)/"fifo"
        subprocess.run(["c++","-x","c++","-std=c++20","-O2","-fsanitize=undefined",
                        "-fno-sanitize-recover=all","-o",binary,"-"],input=code,text=True,check=True)
        for mode in ("0","1"):
            subprocess.run([binary,mode],check=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engines",type=Path,nargs="+")
    for engine in parser.parse_args().engines: check(engine)
