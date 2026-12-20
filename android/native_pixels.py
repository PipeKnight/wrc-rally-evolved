"""Private PS2 GPU experiment. Keep the 32-bit pixel locally during opaque tile traversal."""
from pathlib import Path
from profile_frontend import once

def patch(out,backend):
    gpu=out/"gpu.cpp"
    code=gpu.read_text()
    anchor="    const bool native_tri = native32 && g_raster_native_tri[0] && b.only_triangles && prims >= 64;"
    code=once(code,anchor,anchor.replace("const bool","bool")+"""
    if(native_tri) {
        const auto color=region(b.fbp,b.fbw,b.fpsm,b.minx,b.miny,b.maxx,b.maxy);
        const auto depth=region(b.zbp,b.fbw,b.zpsm,b.minx,b.miny,b.maxx,b.maxy);
        native_tri=b.minx>=0 && b.miny>=0 && b.fbw && unsigned(b.maxx)<b.fbw*64 &&
            color.hi<=4194304 && depth.hi<=4194304 && !color.overlaps(depth.lo,depth.hi);
        for(size_t i=0;native_tri && i<b.setups.size();i+=kSetupWords)
            if((b.setups[i]&2u) && b.setups[i+24]>=0x10000000u) native_tri=false;
        static unsigned calls=0,local=0;
        local+=native_tri;
        if(++calls%4096==0)std::fprintf(stderr,"[pixel-local] safe=%u candidates=%u\\n",local,calls);
    }""")
    gpu.write_text(code)
    shader=(Path("gpu-"+backend)/"gs_wgsl.cpp").read_text()
    anchor="fn read_frame(s: Setup, l: Loc, k: u32) -> u32 {"
    shader=once(shader,anchor,"""var<private> local_color:u32;
var<private> local_z:u32;
var<private> dirty_color:bool;
var<private> dirty_z:bool;
"""+anchor+"""
    if (NATIVE32 == 2u) { return local_color; }""")
    anchor="fn write_frame(s: Setup, l: Loc, k: u32, c: u32, mask: u32) {"
    shader=once(shader,anchor,anchor+"""
    if (NATIVE32 == 2u) {
        local_color=(c & ~mask) | (local_color & mask);
        dirty_color=true;
        return;
    }""")
    shader=once(shader,"let old = load_at(pix_zl, k) & select(s.zmax, 0xFFFFFFFFu, NATIVE32 != 0u);",
                """var old=local_z;
            if (NATIVE32 != 2u) {
                old=load_at(pix_zl, k) & select(s.zmax, 0xFFFFFFFFu, NATIVE32 != 0u);
            }""")
    shader=once(shader,"        store(zl, k, z);",
                """        if (NATIVE32 == 2u) {
            local_z=z;
            dirty_z=true;
        } else { store(zl,k,z); }""")
    anchor="    let xy = u32(x) | (u32(y) << 16u);"
    shader=once(shader,anchor,anchor+"""
    if (NATIVE32 == 2u) {
        local_z=load_at(pix_zl,k);
        local_color=load_at(pix_fl,k);
        dirty_z=false;
        dirty_color=false;
    }""")
    anchor="        shade_at(p, setups, mips, x, y, k, px, py);\n    }"
    shader=once(shader,anchor,anchor+"""
    if(NATIVE32==2u){
        if(dirty_color){store(pix_fl,k,local_color);}
        if(dirty_z){store(pix_zl,k,local_z);}
    }""")
    (out/"gs_wgsl.cpp").write_text(shader)
