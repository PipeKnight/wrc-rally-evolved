"""Exercise the actual mobile read/queue fragments without a phone or game assets."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import depth_fifo
import early_submit

class MobileFifoTest(unittest.TestCase):
    def test_mobile_submission(self):
        for size in ('8192','4'):
            src='PS2_EARLY_FIFO\ng_pending.bytes == '+size+';'
            if size=='4':
                with self.assertRaises(ValueError): early_submit.integrate(src)
            else:
                fixed=early_submit.integrate(src)
                self.assertIn("8192u * 16u",fixed)
                self.assertEqual(early_submit.integrate(fixed),fixed)

    @unittest.skipUnless(shutil.which("c++"),"requires C++ compiler")
    def test_transfer(self):
        fixture="""
ShadowDownload g_shadow_download{};
    g_shadow = DownloadKey{};
    switch (reg) {
    case 0x50: g_shadow.buf
    s.tag("gs");
    const std::uint32_t seen = g_downloads.load();
    const std::uintptr_t target = reinterpret_cast<std::uintptr_t>(data);
    queue::post(queue::kDownload, qwords, 0, &target, sizeof target);
    while (g_downloads.load() == seen) {}
    remember(key, data, bytes);
            render_read_image(reinterpret_cast<std::uint8_t *>(target), h.arg0);
"""
        patched=depth_fifo.integrate(fixture)
        self.assertEqual(depth_fifo.integrate(patched),patched)
        state=patched[patched.index("struct MobileDepthTail"):patched.index("    g_tail.size = 0;")]
        producer=patched[patched.index("    static const bool coalesce"):patched.index("    if (!depth) remember")]
        consumer=patched[patched.index("            if (h.arg1 == 2)"):]
        program=r"""
#include <cstdint>
#include <cstring>
#include <cassert>
#include <atomic>
#include <algorithm>
#include <string>
namespace ps2::os { std::string env(const char*){return "1";} }
struct DownloadKey { uint64_t buf=5,pos=8,reg=1; uint32_t offset=0,qwords=0; };
struct { bool active=true; unsigned qwords=3; } g_shadow_download;
struct { unsigned x=0,y=0; bool active=true; } g_transfer;
struct { uint64_t bitbltbuf=5,trxpos=8,trxreg=1,trxdir=1; } g_state;
uint8_t g_carry[4]; unsigned g_carried=0;
std::atomic<unsigned> g_downloads{0};
constexpr unsigned PSMZ24=49;
""" + state + r"""
unsigned epoch=0;
void render_read_image(uint8_t *p, unsigned q) {
    for(unsigned i=0;i<16*q;i++) {
        if(!g_carried) {
            for(unsigned c=0;c<3;c++) g_carry[c]=epoch+3*g_transfer.x+c;
            g_carried=3;
            ++g_transfer.x;
        }
        p[i]=g_carry[3-g_carried--];
    }
}
namespace queue {
constexpr unsigned kDownload=1;
void post(unsigned, unsigned q, unsigned mode, const uintptr_t* ptr, unsigned) {
    const auto target=*ptr;
    struct {unsigned arg0,arg1;} h{q,mode};
    do {
""" + consumer + r"""
        ++g_downloads;
    } while(false);
}
}
void read(DownloadKey key,unsigned qwords,uint8_t* data,unsigned kind){
    size_t bytes=qwords*16;
""" + producer + r"""
}
int main() {
    for(unsigned count=2;count<=5;++count)
    for(unsigned step=1;step<count;++step)
    for(unsigned psm:{49u,48u})
    for(unsigned mismatch:{0u,1u}) {
        epoch+=7;
        g_shadow_download.qwords=count;
        g_transfer={}; g_carried=0;
        g_state.trxpos=8+mismatch;
        unsigned before=g_downloads, reads=0;
        for(unsigned offset=0;offset<count;offset+=step){
            unsigned q=std::min(step,count-offset);
            DownloadKey key;key.offset=offset*16;
            uint8_t bytes[96]{};
            read(key,q,bytes,psm); ++reads;
            for(unsigned j=0;j<q*16;j++)assert(bytes[j]==uint8_t(epoch+offset*16+j));
            assert(g_transfer.x*3-g_carried==16*(offset+q));
        }
        assert(g_downloads-before==((psm==49 && !mismatch && count<=4)?1:reads));
    }
}
"""
        with tempfile.TemporaryDirectory() as work:
            exe=Path(work)/'fifo'
            subprocess.run(['c++','-std=c++20','-x','c++','-','-o',str(exe)],input=program,text=True,check=True)
            subprocess.run([exe],check=True)
