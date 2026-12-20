"""Private Android 1x compute rasterizer. Accumulate color/Z per pixel in invocation storage."""
from pathlib import Path
import sys

def accumulate(shader):
    if "// Mobile pixel accumulator" in shader: return shader
    if "// Android coverage" not in shader: raise ValueError("apply native coverage first")
    def swap(a,b):
        nonlocal shader
        if shader.count(a)!=1: raise ValueError(a)
        shader=shader.replace(a,b)
    # GS batches already snapshot textures that overlap a render target.
    # An invocation owns one pixel. Adjacent packed 16-bit pixels can share
    # a word, so change only this lane's bits with store_diff at commit.
    swap("    let raw = load_at(l, k);\n    switch s.fpsm", """    let raw = mobile_color;
    switch s.fpsm""")
    start=shader.index("fn write_frame(")
    end=shader.index("struct Attr",start)
    shader=shader[:start]+"""// Mobile pixel accumulator
var<private> mobile_color: u32;
var<private> mobile_depth: u32;
fn write_frame(s: Setup, l: Loc, k: u32, c: u32, mask: u32) {
    var m = mask;
    var value = c;
    if (s.fpsm == 2u || s.fpsm == 10u) {
        m = pack16(m);
        value = pack16(value);
    }
    mobile_color = ((value & ~m) | (mobile_color & m)) & l.mask;
}

fn mobile_commit(l: Loc, k: u32, old: u32, v: u32) {
    if (old == v) { return; }
    if (l.mask == 0xFFFFFFFFu) {
        atomicStore(&vram[l.word * SCALE * SCALE + k], v);
    } else {
        store_diff(l, k, old, v);
    }
}

"""+shader[end:]
    swap("let old = load_at(pix_zl, k) & s.zmax;", "let old = mobile_depth & s.zmax;")
    swap("        store(zl, k, z);", "        mobile_depth = z & zl.mask;")
    swap("    let xy = u32(x) | (u32(y) << 16u);","""    let original_color = load_at(pix_fl, k);
    let original_depth = load_at(pix_zl, k);
    mobile_color = original_color;
    mobile_depth = original_depth;
    let xy = u32(x) | (u32(y) << 16u);""")
    swap("        shade_at(p, setups, mips, x, y, k, px, py);\n    }","""        shade_at(p, setups, mips, x, y, k, px, py);
    }
    mobile_commit(pix_fl, k, original_color, mobile_color);
    mobile_commit(pix_zl, k, original_depth, mobile_depth);""")
    return shader

if __name__=="__main__":
    for directory in sys.argv[1:]:
        path=Path(directory)/"runtime/src/gs/gpu/gs.wgsl"
        original=path.read_text()
        updated=accumulate(original)
        if updated!=original: path.write_text(updated)
