"""Install a complete native leaf with a private translated fallback and state oracle."""
from pathlib import Path
import sys
import mobile_batch, mobile_checkpoint
from profile_frontend import once

KEY="1235F1D42799E4F2" # VU program ID from the local translator, independent of the ISO
def specialize(text):
    name="vu1_"+KEY
    start=text.index("PS2_VU_BODY void "+name+"_b(")
    end=text.index("\n}",start)+2
    body=text[start:end]
    if body.count("vkick_last(")!=1 or body.count("++fl.t;")!=65 or "goto L_0FF8;" not in body:
        raise ValueError("unrecognized pipeline")
    body=once(body,name+"_b(","kernel(")
    body=once(body,"    (void)daz;", """    (void)daz;
    if constexpr(UseMesh && !kSticky) {
        if(execute(r,mem,hop,[&](unsigned dest,u32 q,u32 i11,u32 i13,u32 i14,u32 i15){
            if constexpr(Fire)vkick_last(daz,1,dest);
            else snap->request(r,mem,dest,1,0,i11,i13,i14,i15,q,r.q);
        }))return;
    }""")
    return once(body,"vkick_last(daz, 1, i2);","""if constexpr (Fire) vkick_last(daz,1,i2);
        else {
            if(!fl.q_pending || fl.q_ready!=fl.t+6)std::abort();
            snap->request(r,mem,i2,i3,i4,i11,i13,i14,i15,r.q,fl.q_value);
        }""").replace(
        "std::uint32_t &hop)", "std::uint32_t &hop,Snapshot* snap)")

wrapper=r"""
struct Snapshot {
    alignas(16) u8 scratch[16384],atKick[16384];
    Vu0Regs reg,requested;
    u32 kick,hop,pendingQ;
    void request(const Vu0Regs& r,const u8* mem,u16 addr,u16 i3,u16 i4,u16 i11,u16 i13,u16 i14,u16 i15,u32 q,u32 pending){
        kick=addr;
        pendingQ=pending;
        std::memcpy(atKick,mem,16384);
        std::memcpy(&requested,&r,sizeof r);
        requested.q=q;
        requested.vi[2]=addr;requested.vi[3]=i3;requested.vi[4]=i4;
        requested.vi[11]=i11;requested.vi[13]=i13;requested.vi[14]=i14;requested.vi[15]=i15;
    }
};
template<bool kSticky, bool UseMesh, bool Fire>
@KERNEL@
#if CHECK_MESH
static bool check(const Vu0Regs& r,const u8* mem) {
    Snapshot x{},y{};
    std::memcpy(&x.reg,&r,sizeof r);std::memcpy(&y.reg,&r,sizeof r);
    std::memcpy(x.scratch,mem,16384);std::memcpy(y.scratch,mem,16384);
    x.hop=y.hop=kNoHop;
    {VuDaz d;kernel<false,false,false>(x.reg,x.scratch,d,x.hop,&x);}
    {VuDaz d;kernel<false,true,false>(y.reg,y.scratch,d,y.hop,&y);}
    ++stats.checked;
    if(x.hop==y.hop && x.kick==y.kick && !std::memcmp(&x.reg,&y.reg,sizeof r) &&
       x.pendingQ==y.pendingQ && !std::memcmp(&x.requested,&y.requested,sizeof r) &&
       !std::memcmp(x.atKick,y.atKick,16384) && !std::memcmp(x.scratch,y.scratch,16384))return true;
    if(++stats.failed<=4){
        for(unsigned j=0;j<sizeof r;j+=4){
            u32 a,b;
            std::memcpy(&a,reinterpret_cast<const u8*>(&x.requested)+j,4);
            std::memcpy(&b,reinterpret_cast<const u8*>(&y.requested)+j,4);
            if(a!=b)std::fprintf(stderr,"[native-request] offset=%u ref=%08x actual=%08x\n",j,a,b);
            std::memcpy(&a,reinterpret_cast<const u8*>(&x.reg)+j,4);
            std::memcpy(&b,reinterpret_cast<const u8*>(&y.reg)+j,4);
            if(a!=b)std::fprintf(stderr,"[native-reg] offset=%u ref=%08x actual=%08x\n",j,a,b);
        }
        unsigned i=0;
        while(i<16384 && x.scratch[i]==y.scratch[i])++i;
        std::fprintf(stderr,"[native-diff] byte=%u offset=%d regs=%d kick=%d post=%d hop=%d\n",i,
            int(i)-int(x.kick)*16,std::memcmp(&x.reg,&y.reg,sizeof r),
            std::memcmp(x.atKick,y.atKick,16384),std::memcmp(x.scratch,y.scratch,16384),x.hop!=y.hop);
    }
    return false;
}
#endif
static void entry(Vu0Regs& r,u8* mem){
    u32 hop=kNoHop;
    ++stats.calls;
    bool use=true;
#if CHECK_MESH
    if((r.status&0xc0u)==0xc0u) {
        use=check(r,mem);
        // Avoid counting the verification pass as a cache hit on the live path.
        use=false;
    }
#endif
    {
        VuDaz d;
        if((r.status&0xc0u)!=0xc0u)kernel<true,false,true>(r,mem,d,hop,nullptr);
        else if(use)kernel<false,true,true>(r,mem,d,hop,nullptr);
        else kernel<false,false,true>(r,mem,d,hop,nullptr);
    }
    if(stats.calls==1 || stats.calls%100000==0)stats.print();
    if(hop!=kNoHop)vu::interpret(1,hop);
}
}
void install_mesh_kernel(){
    static const ps2::vu::Program p={0x@KEY@ull,native_strip::entry,1};
    ps2::vu::register_programs(&p,1);
}
"""
def generate(base,out,game,mode):
    if game!="wrc" or mode not in ("audit","fast","pixels","interactive","wave","coverage"):raise ValueError("no verified game adapter")
    mobile_batch.generate(base,out,game)
    if mode=="coverage":
        gs=out/"gs.cpp"
        gs.write_text("#define PS2_MOBILE_INTEGER_COVERAGE 1\n"+gs.read_text())
        gpu=out/"gpu.cpp"
        gpu.write_text(once(gpu.read_text(),"g_native_tile_bounds = g_intel_vulkan &&",
            'g_native_tile_bounds = (g_intel_vulkan || os::env("PS2_PILOT_NATIVE32")=="1") &&'))
    if mode=="wave":
        import native_wave
        native_wave.patch(out,base.parents[1].name)
    if mode=="pixels":
        import native_pixels
        native_pixels.patch(out,base.parents[1].name)
    if mode=="interactive":
        src=Path(__file__).parent
        (out/"game.cpp").write_text((src/"game.cpp").read_text())
        link=out/"link.sh"
        link.write_text(once(link.read_text(),'"$src/game.cpp"','-I"$src" "$tmp/game.cpp"'))
    else:
        mobile_checkpoint.patch(game,Path(__file__).parent,out)
    generated=next(f.read_text() for f in (out/"vu").glob("vu1_*.cpp") if KEY+"_b(" in f.read_text())
    cpp='#include "wrc_strip.hpp"\nnamespace native_strip {\n'
    cpp+=wrapper.replace("@KERNEL@",specialize(generated)).replace("@KEY@",KEY)
    (out/"kernel.cpp").write_text("#define CHECK_MESH "+str(int(mode=="audit"))+"\n"+cpp)
    app=out/"game.cpp"
    register="install_mesh_kernel();" if mode=="interactive" else "if(probeEnv) install_mesh_kernel();"
    code=once(app.read_text(),"    register_mobile_vu();","    register_mobile_vu();\n    "+register)
    if mode=="interactive":
        code=once(code,"geometryRequested=enabled && geometry;","geometryRequested=enabled && (geometry || native32);")
    app.write_text("void install_mesh_kernel();\n"+code)
    link=out/"link.sh"
    link.write_text(once(link.read_text(),'"$tmp/game.cpp"','"$tmp/game.cpp" "$tmp/kernel.o"'))
if __name__=="__main__":
    generate(Path(sys.argv[1]),Path(sys.argv[2]),*sys.argv[3:])
