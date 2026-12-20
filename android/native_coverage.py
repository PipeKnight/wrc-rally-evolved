"""Evaluate the native-resolution triangle edges before fetching material state."""
from pathlib import Path
import sys

def specialize(shader):
    if "// Android coverage" in shader: return shader
    # A rejected triangle at scale 1 needs only primitive data. Keep the
    # original material and texture code on every covered pixel.
    start=shader.index("fn shade_at(")
    end=shader.index("\n}",start)
    part=shader[start:end]
    assert part.count("if (!early(s,")==4
    part=part.replace("p: u32, s: Setup,","p: u32, setup_base: u32, mips: u32,")
    part=part.replace("    rt_copy = false;", """    // Android coverage
    var s: Setup;
    rt_copy = false;""")
    # At native scale the rectangle-special-case predicate is always false.
    a=part.index("            let inclusive = ")
    b=part.index("            let w2 = 1.0",a)
    part=part[:a]+"""            let inclusive = data[p + 27u];
            if (!edge_in(s0, inclusive & 1u) || !edge_in(s1, inclusive & 2u) || !edge_in(c2, inclusive & 4u)) {
                return;
            }
            let w0 = s0;
            let w1 = s1;
"""+part[b:]
    part=part.replace("            if (!early(s,", "            s = covered_setup(p, setup_base, mips);\n            if (!early(s,")
    # Sprite positions at 1x are already at pixel centres.
    a=part.index("            var du = b.x")
    b=part.index("            var tx = 0.0;",a)
    part=part[:a]+"            let ux = px;\n            let uy = py;\n"+part[b:]
    assert part.index("s = covered_setup") < part.index("if (!early(s,")
    a=shader.index("        let si = data[p];",end)
    b=shader.index("        shade_at(p, s, x, y, k, px, py);",a)
    helper="fn covered_setup(p: u32, setups: u32, mips: u32) -> Setup {\n"+shader[a:b]+"        return s;\n}\n\n"
    return shader[:start]+helper+part+shader[end:a]+shader[b:].replace("shade_at(p, s, x,", "shade_at(p, setups, mips, x,")

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gpu/gs.wgsl"
        updated=specialize(path.read_text())
        if path.read_text()!=updated: path.write_text(updated)
