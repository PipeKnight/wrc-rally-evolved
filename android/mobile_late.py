"""Run native-scale scissor and depth rejection before loading full material state."""
from pathlib import Path
import sys

def delay(src):
    if "// Mobile late material" in src: return src
    if "// Android coverage" not in src: raise ValueError("need the 1x coverage shader")
    a=src.index("fn early(")
    b=src.index("fn plot(",a)
    q=src[a:b]
    for key in ["s.scax0","s.scax1","s.scay0","s.scay1","s.zmax","has(s, F_ZTE)","mode(s, 28u, 2u)","mode(s, 8u, 2u)"]:
        if key not in q: raise ValueError(key)
    q=q.replace("early(s: Setup,", "early(base: u32,").replace("    if (x <", """    // Mobile late material
    let xclip = data[base + 10u];
    let yclip = data[base + 11u];
    let modes = data[base + 7u];
    if (x <""")
    for axis in ("x","y"):
        for no,op in enumerate((" & 65535u"," >> 16u")):
            q=q.replace("s.sca"+axis+str(no),"i32("+axis+"clip"+op+")")
    q=q.replace("s.zmax","data[base + 23u]").replace("has(s, F_ZTE)", "(data[base] & F_ZTE) != 0u")
    for bit in (8,28):
        q=q.replace(f"mode(s, {bit}u, 2u)",f"(modes >> {bit}u) & 3u")
    src=src[:a]+q+src[b:]
    a=src.index("fn shade_at(")
    b=src.index("\n}",a)
    body=src[a:b]
    if body.count("s = covered_setup(")!=4 or body.count("!early(s,")!=4: raise ValueError("check all primitives")
    body=body.replace("    var s: Setup;", "    let base = setup_base + data[p] * SETUP_WORDS;")
    body=body.replace("            s = covered_setup(p, setup_base, mips);\n","")
    body=body.replace("!early(s,","!early(base,").replace("    plot(s,", "    let s = covered_setup(p, setup_base, mips);\n    plot(s,")
    if body.count("covered_setup(")!=1: raise ValueError("plot changed")
    return src[:a]+body+src[b:]

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gpu/gs.wgsl"
        original=path.read_text()
        updated=delay(original)
        if updated!=original: path.write_text(updated)
