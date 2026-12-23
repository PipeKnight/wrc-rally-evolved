"""Private SS1 compact transport. Feed the original strip loop from the queue when PATH1 is idle."""
from pathlib import Path
from profile_frontend import once


HEADER='#include "wrc_wire.hpp"\n'


def system(code):
    a="        while (in.peek(h, payload)) {\n            switch (h.type) {"
    code=once(code,a,"""        while (in.peek(h, payload)) {
            if(h.type==gs::queue::kVblank) wrc_wire::tx.field=h.arg0;
            if(h.type==gs::queue::kVuReset || h.type==gs::queue::kReset || h.type==gs::queue::kSoftReset ||
               h.type==gs::queue::kGifReset) wrc_wire::reset();
            if(h.type==gs::queue::kState){
                // The caller waits for serve_state. A diagnostic save does not reload VU memory.
                const auto target=wrc_wire::get<std::uintptr_t>(payload);
                if(reinterpret_cast<ps2::state::Stream*>(target)->loading()) wrc_wire::reset();
            }
            const auto before=wrc_wire::profile() && wrc_wire::window(wrc_wire::tx.field) &&
                (h.type==gs::queue::kVif1 || h.type==gs::queue::kVif1Write) ? wrc_wire::cpu():0;
            switch (h.type) {""")
    a="            in.pop(h);"
    return once(code,a,"""            if(before){
                const auto elapsed=wrc_wire::cpu()-before;
                wrc_wire::prep[wrc_wire::index(wrc_wire::tx.field)].add(elapsed);
                wrc_wire::tx.prep_ns+=elapsed;
                ++wrc_wire::tx.prep_calls;
            }
"""+a)


def vu_micro(code):
    # Decide from the first actually dispatched program, including a cold
    # lookup. Never carry the previous chain's decision into a new MSCAL.
    code=once(code,"    g_chaining = true;","""    g_chaining = true;
    wrc_wire::tx.chain=false;
    wire_first_entry=true;""")
    a="                e.function(g_vu1, g_vu1_mem);"
    code=once(code,a,"""                if(wire_first_entry){
                    wrc_wire::tx.chain=g_vu1_entry==0x1810 && e.key==0x5C820F12789286BCull;
                }
"""+a)
    a="        const ProgramFn fn = lookup(pc);"
    code=once(code,a,a+"""
        if(g_chaining && wire_first_entry){
            wrc_wire::tx.chain=(pc&16383u)==0x1810 && fn && g_entries[0x1810>>3].key==0x5C820F12789286BCull;
        }""")
    code=once(code,"std::int64_t g_chained = -1;","std::int64_t g_chained = -1;\nstatic bool wire_first_entry=false;")
    return once(code,"        if (g_chained < 0) break;","""        wire_first_entry=false;
        if (g_chained < 0) break;""")


def gif(code):
    a="    gs::queue::post(gs::queue::kGif, static_cast<std::uint32_t>(path), qwc, data, qwc * 16);"
    code=once(code,a,"""    // scan_here already handed off signals once, using the original data.
    if(path==1 && wrc_wire::tx.pending && wrc_wire::deliver(data,qwc,[&](const void* run,unsigned size){
        gs::queue::post(gs::queue::kGif,wrc_wire::kMeshRun,qwc,run,size);
    }))return;
"""+a)
    return code+"""
namespace ps2::gs {
bool wire_ready();
void draw_wire(const wrc_wire::View&);
}
namespace ps2::gif {
bool render_wire(const wrc_wire::View& view){
    auto& p=g_paths[1];
    const auto n=view.object->count;
    if(p.active || n<3 || !gs::wire_ready())return false;
    // Both tags and all three address/data writes go through the ordinary
    // parser. PRE=1 selects PRIM 0x5c, clearing the previous strip.
    render(1,view.prefix,5);
    if(!p.active || p.flg || p.loop || p.reg || p.nloop!=n || p.nreg!=3 ||
       p.regs!=0x30000512 || !p.eop)std::abort();
    gs::draw_wire(view);
    p.loop=n;
    p.active=false;
    return true;
}
}
"""


def gs(code):
    # Keep the existing write counters, culling and draw callback in one
    # function. Only change the vertex source after the complete tag guard.
    start=code.index("        g_primitives+=batch.shapes;")
    end=code.index("        return;",start)
    shared=code[start:end]
    code=code[:start]+"        finish_strip(batch);\n"+code[end:]
    a="void write_packed_run(const std::uint8_t *data,"
    code=once(code,a,"""static inline void finish_strip(const mobile_strip::Stats& batch){
"""+shared+"""}
bool wire_ready(){
    return !gsseq() && !trace::any() && !cpu_raster() && gpu::scale()==1;
}
void draw_wire(const wrc_wire::View& view){
    const auto n=view.object->count;
    if(!mobile_strip::accepts(3*n,0x30000512,3,0,g_state.prim,g_state.count))std::abort();
    unsigned j=0;
    finish_strip(mobile_strip::execute_from<Vertex>(g_state,n,[&](auto& st,auto& rgba,auto& xyz){
        view.vertex(j++,st,rgba,xyz);
    },[](const Vertex* vertices){ gpu::draw(g_state,vertices,3); }));
}
"""+a)
    a="""        gs_probe::packet(h,payload);
        switch (h.type) {
        case queue::kGif: gif::render(static_cast<int>(h.arg0), payload, h.arg1); break;"""
    return '#include "wrc_pass.hpp"\nnamespace ps2::gif { bool render_wire(const wrc_wire::View&); }\n'+once(code,a,"""        if(h.type==queue::kVblank) wrc_pass::field=wrc_wire::rx.field=h.arg0;
        if(h.type!=queue::kGif) gs_probe::packet(h,payload);
        switch (h.type) {
        case queue::kGif: {
            const auto before=wrc_wire::profile() && wrc_wire::window(wrc_wire::rx.field) && (h.arg0&3)==1 ?
                              wrc_wire::cpu():0;
            alignas(16) static thread_local std::uint8_t original[80+64*48];
            if(h.arg0==wrc_wire::kMeshRun){
                wrc_wire::View view{};
                if(!wrc_wire::accept(payload,h.bytes,h.arg1,view)) std::abort();
                const bool verify=gs_probe::recording;
                if(verify){
                    auto actual=h;
                    actual.arg0=1;
                    actual.bytes=h.arg1*16;
                    if(!wrc_wire::expand(payload,h.bytes,view,original))std::abort();
                    gs_probe::packet(actual,original);
                    ++wrc_wire::rx.oracle;
                }
                if(gif::render_wire(view))++wrc_wire::rx.direct;
                else {
                    if(!verify && !wrc_wire::expand(payload,h.bytes,view,original))std::abort();
                    gif::render(1,original,h.arg1);
                    ++wrc_wire::rx.expanded;
                }
            }else{
                gs_probe::packet(h,payload);
                gif::render(static_cast<int>(h.arg0),payload,h.arg1);
            }
            if(before){
                const auto elapsed=wrc_wire::cpu()-before;
                wrc_wire::render[wrc_wire::index(wrc_wire::rx.field)].add(elapsed);
                wrc_wire::rx.render_ns+=elapsed;
                ++wrc_wire::rx.render_calls;
            }
            break;
        }""")


def cached_mesh(code):
    code=once(code,"struct Slot {","struct Slot {\n    const wrc_wire::Object* wire=nullptr;")
    code=once(code,"    Slot slots[256];","    Slot slots[256];\n    Slot* current=nullptr;")
    a="        Slot& slot=slots[hash>>24];"
    code=once(code,a,a+"\n        current=&slot;")
    a="        std::memcpy(slot.raw,p,n*32);"
    return HEADER+once(code,a,"        slot.wire=nullptr;\n"+a)


def reader(out,*,tokyo=False):
    p=out/"Probe.java"
    code=p.read_text()
    start=code.index('                HandlerThread thread=new HandlerThread("TestSurface");')
    end=code.index('\n            }\n            status="frame limit reached"',start)
    args='limit' if tokyo else 'args.getString("wireReader",""),limit'
    p.write_text(code[:start]+f'''                if(!testing || !direct) throw new IllegalArgumentException("Expected a test surface");
                WireReader reader=new WireReader({args});
                reader.run(dir,file.getFd(),card.getPath(),limit,result);'''+code[end:])
    p=out/"package.sh"
    p.write_text(once(p.read_text(),'"$tmp/Probe.java"','"$tmp/Probe.java" "$src/WireReader.java"'))
    surface(out,30000 if tokyo else 1024)


def surface(out,capacity,*,sound=False):
    """Single render worker; export actual Vulkan surface results after both joins."""
    p=out/"gpu.cpp"
    code=p.read_text()
    call="wgpuSurfacePresent(g_surface);"
    if code.count(call)!=3: raise ValueError("review surface presentation")
    code=code.replace(call,"ss1_surface::record(rig_surface_ns,wgpuSurfacePresent(g_surface));")
    p.write_text(r"""#include <chrono>
#include <fstream>
namespace ss1_surface {
struct Entry {long long begin,end; unsigned status;};
static constexpr unsigned capacity=READER_CAPACITY;
static Entry rows[capacity];
static unsigned used=0;
static void record(long long begin,unsigned status){
    if(used<capacity) rows[used]={begin,std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count(),status};
    ++used;
}
bool finish(const std::string& path){
    if(!used || used>capacity) return false;
    std::ofstream out(path+"/rig-surface.txt");
    for(unsigned i=0;i<used;++i){
        const auto& r=rows[i];
        out<<r.begin<<' '<<r.end<<' '<<r.status<<'\n';
    }
    out.close();
    return bool(out);
}
}
""".replace("READER_CAPACITY",str(capacity))+code)
    p=out/"game.cpp"
    a='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    guard="probeEnv && toca_sound::mode" if sound else "probeEnv"
    label="TOCA" if sound else "SS1"
    p.write_text('#include <string>\nnamespace ss1_surface {bool finish(const std::string&);}\n'+
                 once(p.read_text(),a,a+f'''
    if({guard} && !ss1_surface::finish(rig::folder)) return "Invalid {label} surface journal";'''))


def instrument(base,out):
    import wrc_trace
    # A and C still execute the untouched entry. For B and D reserve before
    # the loop but publish only at the deferred transfer in gif::out.
    for edit in (system,vu_micro,gif,gs):
        p=out/(edit.__name__+".cpp")
        src=p if p.exists() else base/p.name
        p.write_text(HEADER+edit(src.read_text()))
    p=out/"kernel.cpp"
    code=once(p.read_text(),"if(execute(r,mem,hop,","if(execute<Fire>(r,mem,hop,")
    p.write_text(HEADER+wrc_trace.kernel(code,wire=True))
    header=(Path(__file__).parent/"wrc_strip.hpp").read_text()
    (out/"native_strip.hpp").write_text(cached_mesh((Path(__file__).parent/"native_strip.hpp").read_text()))
    header=once(header,"template<class Kick>","template<bool Emit,class Kick>")
    a="    const auto* mesh=local->get(mem+(base+1)*16,n);"
    header=once(header,a,a+"""
    const bool pack=Emit && wrc_wire::enabled() && wrc_wire::tx.chain;
    const auto* object=pack?wrc_wire::associate(local->current->wire,mem+base*16,n):nullptr;""")
    a="    else kick(dest);"
    (out/"wrc_strip.hpp").write_text(once(header,a,a+"""
    if(pack)wrc_wire::issue(object,mem+dest*16);"""))
    p=out/"Probe.java"
    java=once(p.read_text(),"    private native void placement(int core);",
              "    private native void placement(int core);\n    private native void wrcWire(int mode,int oracle,int first);")
    java=once(java," || verify || (clock &&"," || (clock &&")
    a="            wrcPass(arm,clock);"
    p.write_text(once(java,a,a+"""
            int wire=Integer.parseInt(args.getString("wrcWire","0"));
            int oracle=Integer.parseInt(args.getString("wireOracle","0"));
            if(wire<0 || wire>5 || (wire!=0 && (matrix!=7 || args.containsKey("gsReplay"))) ||
               (verify!=(oracle!=0)) || (verify && (wire>3 || (oracle!=14300 && oracle!=14460 &&
               oracle!=14800 && oracle!=14801)))) throw new IllegalArgumentException("bad SS1 wire mode");
            int first=Integer.parseInt(args.getString("wireClock","0"));
            if(first!=0 && (verify || args.containsKey("gsReplay") || (wire!=0 && wire!=2) ||
               (first!=14320 && first!=14460 && first!=14800))) throw new IllegalArgumentException("bad live GPU span");
            wrcWire(wire,oracle,first);"""))
    p=out/"game.cpp"
    code=once(p.read_text(),"!wrc_pass::report())","""!wrc_pass::report() || !wrc_wire::report() ||
        (wrc_pass::clocked && !wrc_pass::finish(rig::folder)))""")
    a="if(wrc_matrix::check_stream) gs_probe::configure(rig::folder,14300,14400);"
    code=once(code,a,"""if(wrc_matrix::check_stream){
            const auto o=wrc_wire::oracle;
            if(o==14300) gs_probe::configure(rig::folder,14300,14400);
            else if(o==14460) gs_probe::configure(rig::folder+"/wrc-14460",14460,14468);
            else gs_probe::configure(rig::folder+"/wrc-ss1-14800-"+std::to_string(o-14800),14800,14808);
        }""")
    p.write_text(HEADER+code+"""
extern "C" JNIEXPORT void JNICALL Java_org_pipeknight_mobile_Probe_wrcWire(JNIEnv*,jobject,jint mode,jint oracle,jint first){
    wrc_wire::mode=mode;
    wrc_wire::oracle=oracle;
    if(first){
        wrc_pass::clocked=true;
        wrc_pass::first=first;
    }
}
""")
    reader(out)


def receipt(log,mode,limit):
    line,=[v for v in log.splitlines() if v.startswith("[ss1-wire] ")]
    d={k:int(v) for k,v in (s.split("=") for s in line.split()[1:])}
    if (mode not in range(6) or d["mode"]!=mode or d["invalid"] or min(d.values())<0 or
            d["issued"]!=d["delivered"] or d["issued"]<d["candidates"] or d["posted"]!=d["decoded"] or
            d["wire"]>d["original"] or d["received"]>d["wire"] or d["slots"]>2048 or
            bool(d["candidates"])!=(mode not in (0,4)) or bool(d["checked"])!=(mode in (1,3)) or
            bool(d["posted"])!=(mode in (2,3,5)) or bool(d["injected"])!=(mode==3) or
            mode in (2,3,5) and (d["wire"]>=d["original"] or not d["received"]) or
            mode in (1,3) and d["checked"]+(d["incompatible"]+d["full"])<d["candidates"] or
            mode==3 and d["checked"]!=d["posted"]+d["injected"] or
            any(bool(d[k])!=(mode>=4) for k in ("prep_ns","prep_calls","render_ns","render_calls"))):
        raise ValueError("unverified SS1 compact transport: "+line)
    windows={}
    for line in log.splitlines():
        if not line.startswith("[ss1-span] "): continue
        s={k:int(v) for k,v in (p.split("=") for p in line.split()[1:])}
        first=s.pop("first")
        if (min(s.values())<0 or first in windows or not 0<s["candidates"]<=s["requested"] or
                s["dual"]!=(s["requested"] if mode==1 else 0) or
                s["posted"]>s["candidates"] or s["checked"]>s["candidates"] or
                s["original"]<s["wire"] or not s["wire"] or
                bool(s["posted"])!=(s["wire"]<s["original"]) or
                bool(s["posted"])!=(mode in (2,3,5)) or bool(s["checked"])!=(mode in (1,3))):
            raise ValueError("unverified SS1 wire window: "+line)
        windows[first]=s
    expected=[14320,14460]+([14800] if limit==14900 else [])
    if (limit not in (14600,14900) or list(windows)!=(expected if mode not in (0,4) else []) or
            any(sum(v[k] for v in windows.values())>d[k] for k in ("candidates","original","wire","posted","checked"))):
        raise ValueError("missing worker-side SS1 wire span")
    profiles={}
    keys=("prep_ns","prep_calls","render_ns","render_calls")
    for line in log.splitlines():
        if not line.startswith("[ss1-cpu] "): continue
        s={k:int(v) for k,v in (p.split("=") for p in line.split()[1:])}
        first=s.pop("first")
        if tuple(s)!=keys or min(s.values())<=0 or first in profiles:
            raise ValueError("invalid SS1 CPU window")
        profiles[first]=s
    if (list(profiles)!=(expected if mode>=4 else []) or
            any(sum(v[k] for v in profiles.values())!=d[k] for k in keys)):
        raise ValueError("missing or inconsistent SS1 CPU windows")
    d["cpu"]={str(k):v for k,v in profiles.items()}
    d["spans"]={str(k):v for k,v in windows.items()}
    if "[ss1-direct]" in log:
        line,=[v for v in log.splitlines() if v.startswith("[ss1-direct] ")]
        counts={k:int(v) for k,v in (s.split("=") for s in line.split()[1:])}
        if (set(counts)!={"memo","direct","expanded","oracle"} or min(counts.values())<0 or
                counts["memo"]>d["issued"] or bool(counts["memo"])!=(mode not in (0,4)) or
                counts["direct"]+counts["expanded"]!=d["decoded"] or bool(counts["direct"])!=bool(d["decoded"]) or
                counts["oracle"]>d["decoded"]):
            raise ValueError("unverified direct SS1 strip path")
        d["consumer"]=counts
    return d
