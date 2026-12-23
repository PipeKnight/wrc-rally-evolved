"""Private Sega race controls and exact FIFO replay. Keep the two PGS1 streams separate."""
from pathlib import Path
import sys

import pilot_gs
import pilot_rig
from profile_frontend import once


HEADER='#include "sega_fifo.hpp"\n'


def clock(out,capture):
    # Pin the guest RTC before boot and log each actual CDVD clock response.
    # A second epoch is only for the independent seed-sensitivity control.
    p=out/"game.cpp"
    code=once(p.read_text(),"if(rig::dtm) o.rtc_epoch=1700000000;",r"""if(!probeEnv || !sega_epoch) return "Missing Sega clock";
    o.rtc_epoch=sega_epoch;
    std::fprintf(stderr,"[sega-clock] epoch=%u\n",sega_epoch);""")
    if capture:
        code=once(code,"gs_probe::configure(rig::folder,10800,10900);",'''if(sega_first==10800)
            gs_probe::configure(rig::folder+"/sega-fixed-10800",10800,10900);
        else if(sega_first==11020)
            gs_probe::configure(rig::folder+"/sega-fixed-11020",11020,11028);
        else return "Missing Sega window";''')
    p.write_text("static unsigned sega_epoch, sega_first;\n"+code+r"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_segaClock(
        JNIEnv*,jobject,jint epoch,jint first){
    sega_epoch=epoch;
    sega_first=first;
}
extern "C" std::uint64_t __real__ZN3ps211rtc_secondsEv();
extern "C" std::uint64_t __wrap__ZN3ps211rtc_secondsEv(){
    auto v=__real__ZN3ps211rtc_secondsEv();
    std::fprintf(stderr,"[sega-rtc] field=%u cycles=%llu returned=%llu\n",unsigned(ps2::frames_run()),
                 (unsigned long long)ps2::now(),(unsigned long long)v);
    return v;
}
""")
    link=out/"link.sh"
    link.write_text(once(link.read_text(),"-shared ","-shared -Wl,--wrap=_ZN3ps211rtc_secondsEv "))
    p=out/"Probe.java"
    a="    private native void placement(int core);"
    java=once(p.read_text(),a,a+"\n    private native void segaClock(int epoch,int first);")
    a='                int window=Integer.parseInt(args.getString("timeline","0"));'
    p.write_text(once(java,a,'''                int epoch=Integer.parseInt(args.getString("segaEpoch","0"));
                if(epoch!=1700000000 && epoch!=1700000041) throw new IllegalArgumentException("bad Sega epoch");
                segaClock(epoch,Integer.parseInt(args.getString("gsFirst","0")));
'''+a))


def gs(code):
    a="        if(h.type==queue::kVblank) rig_vblank(h.arg0);"
    code=once(code,a,a+"""
        if(h.type==queue::kVblank)
            sega_fifo::render=h.arg0>=10000 && h.arg0<11200?&sega_fifo::fields[h.arg0-10000]:nullptr;""")
    a="    ++g_transfer_serial;"
    code=once(code,a,a+"""
    if(auto* f=sega_fifo::render){
        ++f->requests;
        auto& t=f->transfer;
        t.begin=sega_fifo::now();
        t.offset=first; t.bytes=end-first; t.serial=g_transfer_serial;
    }""")
    a="void read_image(std::uint8_t *data, std::uint32_t qwords) {"
    code=once(code,a,"static void fifo_read(std::uint8_t *data, std::uint32_t qwords,sega_fifo::Client* client) {")
    for action,prefix in (("2","            "),("prime ? 1 : 0","    ")):
        target="dummy" if action=="2" else "target"
        a=prefix+f"queue::post(queue::kDownload, qwords, {action}, &{target}, sizeof {target});"
        code=once(code,a,prefix+"if(client){ client->action="+action+"; client->post=sega_fifo::now(); }\n"+
                  a+"\n"+prefix+"if(client) client->posted=sega_fifo::now();")
    a="void note_transfer(std::uint32_t reg, std::uint64_t value) {"
    code=once(code,a,"""void read_image(std::uint8_t *data, std::uint32_t qwords) {
    auto* c=sega_fifo::client(frames_run(),ps2::now(),g_shadow.offset,qwords,g_shadow.buf,g_shadow.pos,g_shadow.reg);
    fifo_read(data,qwords,c);
    if(c){
        c->returned=sega_fifo::now();
        std::memcpy(c->data,data,16);
    }
}

"""+a)
    a="        case queue::kDownload: {"
    code=once(code,a,a+"\n            auto* worker=sega_fifo::take(h.arg0,h.arg1);")
    a="                render_read_image(discard, h.arg0);"
    code=once(code,a,a+"""
                sega_fifo::done(worker,discard,g_transfer.x,g_transfer.y,g_transfer.active,g_carried,g_carry);""")
    a="            g_downloads.fetch_add(1);\n            queue::notify(g_downloads);"
    return HEADER+once(code,a,"""            sega_fifo::done(worker,reinterpret_cast<const std::uint8_t*>(target),
                g_transfer.x,g_transfer.y,g_transfer.active,g_carried,g_carry);
"""+a)


def gpu(code):
    a="        if (start_early) {"
    code=once(code,a,a+"\n            if(auto* f=sega_fifo::render) f->transfer.early=sega_fifo::now();")
    a="    wgpuCommandEncoderCopyBufferToBuffer(enc, g_scale == 1 ? g_vram : g_scratch, offset, g_pending.buffer, 0, bytes);"
    code=once(code,a,"""    sega_fifo::pending=sega_fifo::render?&sega_fifo::render->transfer:nullptr;
    if(auto* t=sega_fifo::pending) t->copy=sega_fifo::now();
"""+a)
    a="    g_pending.memory = memory;"
    code=once(code,a,"    if(auto* t=sega_fifo::pending) t->submitted=sega_fifo::now();\n"+a)
    a="        if (status == WGPUMapAsyncStatus_Success) g_pending.ready = true;"
    code=once(code,a,"        if(auto* t=sega_fifo::pending) t->map=sega_fifo::now();\n"+a)
    a="    while (g_pending.busy && !g_pending.ready) pump();"
    code=once(code,a,"    if(auto* t=sega_fifo::pending) t->wait=sega_fifo::now();\n"+a+
              "\n    if(auto* t=sega_fifo::pending) t->ready=sega_fifo::now();")
    a="    collect_download();\n    return done;"
    return HEADER+once(code,a,"""    collect_download();
    if(auto* t=sega_fifo::pending){
        t->collected=sega_fifo::now();
        t->armed=g_fifo_window;
    }
    sega_fifo::pending=nullptr;
    return done;""")


def host(code):
    code=once(code,'    setenv("PS2_EARLY_FIFO","1",1);','''    if(!probeEnv || sega_fifo::mode>=4) return "Invalid Sega controls";
    setenv("PS2_EXACT_GS_READS","1",1);
    setenv("PS2_ANDROID_FIFO",sega_fifo::mode&1?"1":"0",1);
    setenv("PS2_EARLY_FIFO",sega_fifo::mode&2?"1":"0",1);''')
    a='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    return HEADER+once(code,a,a+'''
    if(!sega_fifo::finish(rig::folder)) return "Invalid Sega FIFO journal";''')+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_segaFifo(JNIEnv*,jobject,jint mode){
    sega_fifo::mode=mode;
}
"""


def stream(code):
    a="                    fifo.resize(h.arg0*16);"
    code=once(code,a,"""                    if(validate && !e.value) check_splits();
"""+a)
    a='            check_state("/gs-end.bin");'
    code=once(code,a,a+"""
            check(split_count==pictures && downloads==pictures*3,"unmatched Z24 transfers");
            std::fprintf(stderr,"[sega-splits] transfers=%u splits=%u bytes=%u next=%u invalid=0\\n",
                         split_count,4*split_count,192*split_count,4*split_count);""")
    a="bool replay(const std::string& path,bool validate,int stop){"
    return once(code,a,r"""static I split_count=0;
static void check_splits(){
    // The device copy is complete. Exercise the real read_image / packing loop
    // without advancing the guest's first FIFO read or touching the source.
    check(gs::g_transfer.active && !gs::g_transfer.x && !gs::g_transfer.y && !gs::g_carried &&
          gs::g_state.bitbltbuf==0x31081800 && !gs::g_state.trxpos && gs::g_state.trxreg==0x400000004ull &&
          gs::download_left()==3,"unexpected tile");
    const auto cursor=gs::g_transfer;
    const auto shadow=gs::g_shadow;
    const auto download=gs::g_shadow_download;
    Byte carry[sizeof gs::g_carry];
    std::memcpy(carry,gs::g_carry,sizeof carry);
    const I order[]={0,1,4,5,2,3,6,7,16,17,20,21,18,19,22,23};
    Byte truth[48];
    for(I i=0;i<16;++i) std::memcpy(truth+i*3,gs::g_memory+0x181800+4*order[i],3);
    for(auto pattern:{111,12,21,3}){
        Byte data[64]{};
        I n=0;
        while(pattern){
            I q=pattern%10;
            pattern/=10;
            gs::read_image(data+n,q);
            n+=16*q;
            I pixel=(n+2)/3;
            check(gs::g_transfer.x==pixel%4 && gs::g_transfer.y==pixel/4 &&
                  gs::g_transfer.active==(pixel<16) && gs::g_carried==pixel*3-n &&
                  gs::g_shadow.offset==n && gs::download_left()==int(3-n/16),"split cursor");
            compare(truth,data,n,"split FIFO");
            compare(truth+3*(pixel-1),gs::g_carry,3,"split carry");
        }
        std::memset(data+48,0xa5,16);
        gs::read_image(data+48,1);
        Byte zeros[16]{};
        compare(zeros,data+48,16,"exhausted FIFO");
        check(gs::g_shadow.offset==64 && !gs::download_left() && !gs::g_transfer.active &&
              !gs::g_transfer.x && gs::g_transfer.y==4 && !gs::g_carried,"exhausted cursor");
        gs::g_transfer=cursor;
        gs::g_shadow=shadow;
        gs::g_shadow_download=download;
        gs::g_carried=0;
        std::memcpy(gs::g_carry,carry,sizeof carry);
    }
    ++split_count;
}
"""+a)


def generate(base,out,variant):
    src=Path(__file__).parent
    if variant=="fifo":
        pilot_rig.generate(base,out)
        for name,edit in (("gs.cpp",gs),("gpu.cpp",gpu),("game.cpp",host)):
            p=out/name
            p.write_text(edit(p.read_text()))
        java=(src/"Probe.java").read_text()
        a="    private native void placement(int core);"
        java=once(java,a,a+"\n    private native void segaFifo(int mode);")
        a='                int window=Integer.parseInt(args.getString("timeline","0"));'
        (out/"Probe.java").write_text(once(java,a,'''                int mode=Integer.parseInt(args.getString("segaFifo","-1"));
                if(mode<0 || mode>3 || !testing || limit!=11200) throw new IllegalArgumentException("bad Sega controls");
                segaFifo(mode);
'''+a))
        p=out/"package.sh"
        p.write_text(once(p.read_text(),'"$src/Probe.java"','"$tmp/Probe.java"'))
        clock(out,False)
        return
    pilot_gs.generate(base,out,"sega")
    p=out/"Probe.java"
    a='                boolean ok=gsReplay(dir.getPath(),'
    p.write_text(once(p.read_text(),a,'''                String start=args.getString("gsFirst","");
                if("1700000000".equals(args.getString("segaEpoch"))) {
                    if(!"10800".equals(start) && !"11020".equals(start)) throw new IllegalArgumentException("bad Sega window");
                    dir=new File(dir,"sega-fixed-"+start);
                } else if("11020".equals(start)) dir=new File(dir,"sega-11020");
'''+a))
    clock(out,True)
    (out/"gs_stream.hpp").write_text(stream((src/"gs_stream.hpp").read_text()))
    if variant in ("fifo-writes","fifo-cost"):
        import sega_writes
        sega_writes.instrument(base,out,profile=variant=="fifo-cost")


if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[4])
