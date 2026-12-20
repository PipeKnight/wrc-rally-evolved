"""Private ARM pipeline. Advance each pixel to the next active triangle before shading."""
from pathlib import Path
from profile_frontend import once

def transform(shader):
    if "override NATIVE32: u32" not in shader or "fn shade_native_triangle(" not in shader:
        raise ValueError("this backend has no isolated 32-bit triangle pipeline")
    start=shader.index("fn shade_native_triangle(")
    end=shader.index("\n}",start)+2
    body=shader[start:end]
    # Preserve the shader's own arithmetic in both stages. A lane can advance
    # only past triangles excluded by the scissor, edges or original Z test.
    cut=body.index("    rt_copy = false;")
    query=body[body.index("    let x0"):cut]
    if query.count("return;")!=2:raise ValueError("review native coverage")
    query=query.replace("return;","continue;")
    draw=body[cut:-1]
    loop=shader.index("    for (var h = first;",shader.index("fn raster("))
    base=shader[shader.index("        let p = prims",loop):shader.index("        // The set-up",loop)]
    base=once(base,"        let lo =", "        h += 1u;\n        let lo =")
    code="""    if (NATIVE32 == 2u) {
        var h=first;
        let end=first+count;
        loop {
            var hit=false;
            var index_p=0u;
            var weights=vec3<f32>(0.0);
            var depth=0u;
            while (h<end) {
""" +base+query+"""
                hit=true;
                index_p=p;
                weights=vec3<f32>(w0,w1,w2);
                depth=tz;
                break;
            }
            if (!hit) {break;}
            let p=index_p;
            let w0=weights.x;
            let w1=weights.y;
            let w2=weights.z;
            let tz=depth;
            let s=load_setup(setups + data[p]*SETUP_WORDS);
""" +draw+"""
        }
        return;
    }
"""
    shader=shader[:loop]+code+shader[loop:]
    shader=once(shader,"""        if (NATIVE32 == 2u) {
            shade_native_triangle(p, setups, x, y, k, px, py);
            continue;
        }
""","")
    return once(shader,body,"")

def patch(out,backend):
    shader=(Path("gpu-"+backend)/"gs_wgsl.cpp").read_text()
    (out/"gs_wgsl.cpp").write_text(transform(shader))
