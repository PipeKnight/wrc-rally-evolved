"""Specialize the staged 1x compute program; keep the original module for mode 0."""
from profile_frontend import once


def prefix_palette(src):
    """Keep the original load_clut path for every other format or interval."""
    anchor="    let before = data[first] * CLUT_ENTRIES;"
    return once(src,anchor,anchor+"""
    let width = prm(2u);
    if (width != 0u) {
        let start = wid.x * width;
        let stop = min(start + width, count);
        let prior = data[first + start*12u + 11u];
        // PSMCT32 CSM1: the 8-bit index exchanges bits 3 and 4 before
        // the GS swizzle. The 4-bit view has the same first 16 offsets.
        let off = (k & 1u) | ((k & 6u) << 1u) | ((k & 8u) >> 2u) |
                  ((k & 16u) << 2u) | ((k & 96u) >> 1u) | (k & 128u);
        let upper = clut[before + k + 256u];
        var lower = 0u;
        if (k >= 16u && data[first + start*12u + 6u] == 0u) {
            if (prior == CLUT_NONE) {
                lower = clut[before + k];
            } else {
                lower = atomicLoad(&vram[(prior*64u + off) & 1048575u]);
            }
        }
        for (var n = start; n < stop; n++) {
            let r = first + n*12u;
            if (k < 16u || data[r + 6u] != 0u) {
                lower = atomicLoad(&vram[(data[r + 2u]*64u + off) & 1048575u]);
            }
            let dst = data[r + 1u]*CLUT_ENTRIES + k;
            clut[dst] = lower;
            clut[dst + 256u] = upper;
        }
        return;
    }""")


def native(src,split=True):
    # No replacement textures in this build. At 1x the subpixel source,
    # sharpening and HD paths are disabled. Keep texture and mip arithmetic.
    start=src.index("    if (rt_copy) {",src.index("fn sample(s: Setup"))
    end=src.index("\n    if (!has(s, F_BILINEAR))",start)
    if "hd_shift" not in src[start:end] or "rt_copy = true" in src:
        raise ValueError("review native sampling assumptions")
    src=src[:start]+src[end:]
    src=once(src,"let hd_shift = (s.dec >> 28u) & 7u;","let hd_shift = 0u;")
    if not split: return src
    begin=src.index("        // One level (two when")
    end=src.index("        let tr = i32(t &",begin)
    levels=once(src[begin:end],"        var t = 0u;","")
    return src[:begin]+"""        var t = 0u;
        if (!HAS_MIP || s.mip == 0u) {
            t = sample(s, u, v, k);
        } else {
"""+levels+"        }\n"+src[end:]


def owned(src):
    # Only MOBILE32 batches with an injective pixel map and no possible
    # texture alias. A thread commits to the original words before it exits.
    src=once(src,"var<private> pix_zl: Loc;","""var<private> pix_zl: Loc;
override OWN_COLOR: bool = false;
var<private> owned_z: u32;
var<private> owned_color: u32;
fn old_depth(k: u32) -> u32 {
    if (MOBILE32) { return owned_z; }
    return load_at(pix_zl,k);
}""")
    src=once(src,"let old = load_at(pix_zl, k) &","let old = old_depth(k) &")
    src=once(src,"        store(zl, k, z);","""        if (MOBILE32) {
            owned_z = (owned_z & ~zl.mask) | (z & zl.mask);
        } else { store(zl,k,z); }""")
    src=once(src,"fn read_frame(s: Setup, l: Loc, k: u32) -> u32 {","""fn read_frame(s: Setup, l: Loc, k: u32) -> u32 {
    if (MOBILE32 && OWN_COLOR) { return owned_color; }""")
    src=once(src,"        var value = c;","""        if (OWN_COLOR) {
            owned_color = (c & ~mask) | (owned_color & mask);
            return;
        }
        var value = c;""")
    anchor="    let xy = u32(x) | (u32(y) << 16u);"
    src=once(src,anchor,anchor+"""
    if (MOBILE32) {
        owned_z = atomicLoad(&vram[pix_zl.word]);
        if (OWN_COLOR) { owned_color = atomicLoad(&vram[pix_fl.word]); }
    }
    let before_z = owned_z;
    let before_color = owned_color;""")
    anchor="        shade_at(p, setups, mips, x, y, k, px, py);\n    }"
    return once(src,anchor,anchor+"""
    if (MOBILE32) {
        if (owned_z != before_z) { atomicStore(&vram[pix_zl.word],owned_z); }
        if (OWN_COLOR && owned_color != before_color) { atomicStore(&vram[pix_fl.word],owned_color); }
    }""")


def lean(src,wide=False):
    """A second module used only for eligible MOBILE32 raster commands. `wide` keeps every texture format, fog and the whole alpha test."""
    src=native(src,split=False)
    # Both primitive builders clip the integer sample box to the scissor.
    # Reject scan masks in the batch predicate. Test Z before loading Setup.
    begin=src.index("fn early(")
    end=src.index("\n}",begin)+2
    src=src[:begin]+"""fn lean_early(p: u32, setups: u32, zin: u32) -> bool {
    let k = 0u;
    let setup_at = setups + data[p] * SETUP_WORDS;
    let ztst = (data[setup_at + 7u] >> 8u) & 3u;
    if (ztst == 1u) { return true; }
    let z = min(zin, pix_zl.mask);
    let old = load_at(pix_zl, k) & pix_zl.mask;
    return z > old || (ztst == 2u && z == old);
}"""+src[end:]
    # No lines or points. Keep the original triangle edge/attribute arithmetic
    # and the entire native sprite interpolation including fractional offsets.
    begin=src.index("        case 2u {",src.index("fn shade_at("))
    end=src.index("\n    }\n    plot(",begin)
    src=src[:begin]+"        default { return; }"+src[end:]
    for z in ("tz","data[p + 24u]"):
        src=once(src,f"""            s = covered_setup(p, setup_base, mips);
            if (!early(s, x, y, k, {z})) {{
                return;
            }}""",f"""            if (!lean_early(p, setup_base, {z})) {{ return; }}
            s = covered_setup(p, setup_base, mips);""")
    # The predicate checks the whole texture range at every LOD. No source
    # can depend on the batch's outputs. Elide snapshot and HD sampling.
    begin=src.index("fn in_snapshot(")
    end=src.index("\n}",begin)+2
    src=src[:begin]+"fn in_snapshot(word: u32) -> bool { return false; }"+src[end:]
    if not wide:
        begin=src.index("        case 0x02u,",src.index("fn convert("))
        end=src.index("\n        default {",begin)
        src=src[:begin]+"""        case 0x13u, 0x14u {
            let idx = select(raw & 255u, (s.csa & 15u) * 16u + (raw & 15u), s.tpsm == 0x14u);
            let e = clut[s.clut * CLUT_ENTRIES + idx];
            if (s.cpsm <= 1u) { return e; }
            return expand16(e, s);
        }"""+src[end:]
    begin=src.index("    if (has(s, F_DATE))",src.index("fn plot("))
    end=src.index("    var r = i32(at.r);",begin)
    src=src[:begin]+"""    let zte = true;
    zl = pix_zl;
"""+src[end:]
    if wide: return src
    begin=src.index("    if (has(s, F_FGE))",src.index("fn plot("))
    end=src.index("    if (write_fb) {",begin)
    src=src[:begin]+"""    let write_fb = true;
    let write_alpha = true;
    var write_z = !has(s,F_ZMSK);
    if (has(s,F_ATE)) {
        let alpha_ok = u32(a) > s.aref || (mode(s,0u,3u) == 5u && u32(a) == s.aref);
        if (!alpha_ok) {
            if (mode(s,4u,2u) == 0u) { return; }
            write_z = false;
        }
    }

"""+src[end:]
    return src


def level_zero(src,modulate=False):
    """Keep TEX1 filtering, but only sample level 0. Selection is per batch."""
    src=once(src,"if (HAS_MIP && mips != 0xFFFFFFFFu)", "if (mips != 0xFFFFFFFFu)")
    begin=src.index("        // One level (two when",src.index("fn plot("))
    end=src.index("        let tr = i32(t &",begin)
    src=src[:begin]+"""        var base = s;
        if (s.mip != 0u) {
            let pick = mip_pick(s,q);
            base.flags = (s.flags & ~F_BILINEAR) | (pick.linear * F_BILINEAR);
        }
        let t = sample(base,u,v,k);
"""+src[end:]
    if not modulate: return src
    begin=src.index("    let setup_at =",src.index("fn lean_early("))
    end=src.index("\n}",begin)
    src=src[:begin]+"    return min(zin,0xffffffu) >= (owned_z & 0xffffffu);"+src[end:]
    for axis,dim in (("x","w"),("y","h")):
        begin=src.index("    return u32(wrap_coord",src.index(f"fn texel_{axis}("))
        end=src.index("\n}",begin)
        src=src[:begin]+f"    return u32(clamp({axis}i,0,(1 << s.t{dim})-1));"+src[end:]
    begin=src.index("    let ux = u32(x);",src.index("fn plot("))
    end=src.index("\n}",begin)
    # 0x44 = (Cs-Cd)*As/128+Cd, 0x09 = (Cd-0)*As/128+Cs.
    # Keep signed shifts and unmasked alpha. FB_ONLY still commits color.
    return src[:begin]+"""    let q = select(at.q,1.0,at.q==0.0);
    let u = (at.s / q) * f32(1u << s.tw);
    let v = (at.t / q) * f32(1u << s.th);
    var base = s;
    if (s.mip != 0u && mip_pick(s,q).linear == 0u) {
        base.flags = s.flags & ~F_BILINEAR;
    }
    let t = sample(base,u,v,k);
    let tex = vec4<i32>(i32(t&255u),i32((t>>8u)&255u),i32((t>>16u)&255u),i32(t>>24u));
    let c = clamp((tex*vec4<i32>(i32(at.r),i32(at.g),i32(at.b),i32(at.a)))>>vec4<u32>(7u),
                  vec4<i32>(0),vec4<i32>(255));
    let dst = vec3<i32>(i32(owned_color&255u),i32((owned_color>>8u)&255u),i32((owned_color>>16u)&255u));
    let add = mode(s,12u,8u)==9u;
    let delta = select(c.xyz-dst,dst,add);
    let rgb = clamp(((delta*c.w)>>vec3<u32>(7u))+select(dst,c.xyz,add),vec3<i32>(0),vec3<i32>(255));
    owned_color = u32(rgb.x) | (u32(rgb.y)<<8u) | (u32(rgb.z)<<16u) | (u32(c.w)<<24u);
    if (!has(s,F_ATE) || u32(c.w)>s.aref) {
        owned_z = (owned_z & 0xff000000u) | min(at.z,0xffffffu);
    }"""+src[end:]


def prefix_modulate(src):
    """Keep the original MODULATE path after the decoded CT32 sprites."""
    # A sprite uses FST, repeat on both axes, nearest and MODULATE+TCC.
    # ALPHA 0x89 uses only Cd and As. FBA affects stored alpha, not As.
    start=src.index("        case 1u {",src.index("fn shade_at("))
    begin=src.index("            let c = vertex_attr(p, 1u);",start)
    end=src.index("\n        }",begin)
    if "lean_early(" not in src[start:begin] or "lerp1(a.x, b.x, tx)" not in src[begin:end]:
        raise ValueError("review prefix sprite Z and FST interpolation")
    return src[:begin]+"""            let u = u32(i32(floor(lerp1(a.x, b.x, tx) / 16.0))) & ((1u << s.tw)-1u);
            let v = u32(i32(floor(lerp1(a.y, b.y, ty) / 16.0))) & ((1u << s.th)-1u);
            let tex = decoded[min(s.dec+(v<<s.tw)+u, arrayLength(&decoded)-1u)];
            let alpha = min(255u, ((tex>>24u)*(data[p+13u]>>24u))>>7u);
            let dst = vec3<u32>(owned_color,owned_color>>8u,owned_color>>16u) & vec3<u32>(255u);
            let rgb = min(vec3<u32>(255u),(dst*alpha)>>vec3<u32>(7u));
            owned_color = rgb.x | (rgb.y<<8u) | (rgb.z<<16u) | ((alpha|128u)<<24u);
            return;"""+src[end:]


def mixed_alpha(src):
    """The same batch can contain KEEP, FB_ONLY and unblended writes."""
    src=once(src,"    let add = mode(s,12u,8u)==9u;", """    let pass_alpha = !has(s,F_ATE) || u32(c.w)>s.aref;
    if (!pass_alpha && mode(s,4u,2u)==0u) { return; }
    let add = mode(s,12u,8u)==9u;""")
    src=once(src,"    let rgb = clamp(((delta*c.w)", "    let blended = clamp(((delta*c.w)")
    src=once(src,"    owned_color = u32(rgb.x)", """    let rgb = select(c.xyz,blended,has(s,F_ABE));
    owned_color = u32(rgb.x)""")
    return once(src,"    if (!has(s,F_ATE) || u32(c.w)>s.aref) {","    if (pass_alpha) {")


def solid_material(src):
    """Untextured triangles and sprites. Keep the original depth and RGBA interpolation."""
    start=src.index("fn plot(")
    end=src.index("\n}",start)
    return src[:start]+"""fn plot(s: Setup, x: i32, y: i32, k: u32, at: Attr) {
    var rgb = vec3<i32>(i32(at.r),i32(at.g),i32(at.b));
    if (has(s,F_ABE)) {
        let dst = vec3<i32>(i32(owned_color&255u),i32((owned_color>>8u)&255u),i32((owned_color>>16u)&255u));
        // 0x29: Cd*FIX/128+Cs. 0xa1: (Cd-Cs)*FIX/128. Shift before clamping.
        let add = mode(s,12u,8u)==0x29u;
        let diff = select(dst-rgb,dst,add);
        rgb = clamp(((diff*i32(s.fix))>>vec3<u32>(7u))+select(vec3<i32>(0),rgb,add),
                    vec3<i32>(0),vec3<i32>(255));
    }
    let word = u32(rgb.x) | (u32(rgb.y)<<8u) | (u32(rgb.z)<<16u) | (u32(i32(at.a))<<24u);
    owned_color = (owned_color & s.fbmsk) | (word & ~s.fbmsk);
    if (!has(s,F_ZMSK)) { owned_z = (owned_z & 0xff000000u) | min(at.z,0xffffffu); }"""+src[end:]


def compact_hits(src):
    """Only for private pixels. Each lane stops at its own next visible sample."""
    # Keep the original three edge evaluations, depth rounding, and order. The
    # inner loop skips uncovered and Z-rejected shapes before the wave enters
    # material evaluation. No cross-pixel reads of the batch outputs are legal.
    start=src.index("fn shade_at(")
    test=src.index("            let x0 = fat(",start)
    end=src.index("            s = covered_setup(",test)
    coverage=src[test:end].replace("return;","continue;")
    if coverage.count("continue;")!=2:
        raise ValueError("review triangle coverage and early Z")
    src=src[:test]+"""            let w0 = hit.weights.x;
            let w1 = hit.weights.y;
            let w2 = hit.weights.z;
            let tz = hit.depth;
"""+src[end:]
    src=once(src,"            if (!lean_early(p, setup_base, data[p + 24u])) { return; }\n","")
    src=once(src,"fn shade_at(p: u32, setup_base: u32,", """struct SampleHit {
    prim: u32,
    weights: vec3<f32>,
    depth: u32,
}

fn shade_at(hit: SampleHit, setup_base: u32,""")
    src=once(src,"    // Android coverage","    let p = hit.prim;")
    start=src.index("    for (var h = first;",src.index("fn raster("))
    end=src.index("        // The set-up is read again",start)
    body=src[src.index("        let p = prims",start):end]
    stop=src.index("\n    if (MOBILE32) {",end)
    return src[:start]+"""    let setup_base = setups;
    var cursor = first;
    while (cursor < first + count) {
        var hit: SampleHit;
        var found = false;
        while (cursor < first + count) {
            let h = cursor;
            cursor += 1u;
"""+body+"""
            if ((data[p + 1u] & 255u) == 1u) {
                if (!lean_early(p, setup_base, data[p + 24u])) { continue; }
                hit = SampleHit(p, vec3<f32>(0.0), data[p + 24u]);
                found = true;
                break;
            }
"""+coverage+"""
            hit = SampleHit(p, vec3<f32>(w0,w1,w2), tz);
            found = true;
            break;
        }
        if (found) { shade_at(hit, setups, mips, x, y, k, px, py); }
    }"""+src[stop:]


def four_taps(src):
    """Factor CT32/24 and indexed bilinear addressing across four taps."""
    start=src.index("    if (s.dec == 0xFFFFFFFFu && s.tpsm <= 1u)",src.index("fn sample(s: Setup"))
    end=src.index("\n}",start)
    return src[:start]+"""    var taps: vec4<u32>;
    if (s.dec != 0xFFFFFFFFu) {
        let last = arrayLength(&decoded) - 1u;
        let a = s.dec + (ya << s.tw);
        let b = s.dec + (yb << s.tw);
        taps = vec4<u32>(decoded[min(a+xa,last)], decoded[min(a+xb,last)],
                         decoded[min(b+xa,last)], decoded[min(b+xb,last)]);
    } else {
        let base = s.tf.base >> 2u;
        let stride = s.tf.per_row * 2048u;
        if (s.tpsm <= 1u) {
            let x1 = base + (xa >> 6u) * 2048u + spread_x(xa);
            let x2 = base + (xb >> 6u) * 2048u + spread_x(xb);
            let y1 = (ya >> 5u) * stride + spread_y(ya);
            let y2 = (yb >> 5u) * stride + spread_y(yb);
            taps = vec4<u32>(atomicLoad(&vram[(x1+y1)&1048575u]),atomicLoad(&vram[(x2+y1)&1048575u]),
                             atomicLoad(&vram[(x1+y2)&1048575u]),atomicLoad(&vram[(x2+y2)&1048575u]));
            if (s.tpsm == 1u) {
                taps &= vec4<u32>(0xFFFFFFu);
                let opaque = vec4<u32>(s.ta0 << 24u);
                taps |= select(opaque,vec4<u32>(0u),(taps == vec4<u32>(0u)) & vec4<bool>(has(s,F_AEM)));
            }
        } else {
            // T8 tables count bytes, T4 tables count nibbles.
            let four = s.tpsm == 0x14u;
            let ph = select(6u,7u,four);
            let x1 = base + (xa >> 7u) * 2048u;
            let x2 = base + (xb >> 7u) * 2048u;
            let y1 = (ya >> ph) * stride;
            let y2 = (yb >> ph) * stride;
            let row1 = s.tf.table + ((ya & ((1u << ph)-1u)) << 7u);
            let row2 = s.tf.table + ((yb & ((1u << ph)-1u)) << 7u);
            let n = vec4<u32>(tables[row1+(xa&127u)],tables[row1+(xb&127u)],
                              tables[row2+(xa&127u)],tables[row2+(xb&127u)]);
            let page = vec4<u32>(x1+y1,x2+y1,x1+y2,x2+y2);
            let addr4 = (page + (n >> vec4<u32>(select(2u,3u,four)))) & vec4<u32>(1048575u);
            let raw = vec4<u32>(atomicLoad(&vram[addr4.x]),atomicLoad(&vram[addr4.y]),
                                atomicLoad(&vram[addr4.z]),atomicLoad(&vram[addr4.w]));
            let shifts = (n << vec4<u32>(select(3u,2u,four))) & vec4<u32>(31u);
            let idx = (raw >> shifts) & vec4<u32>(select(255u,15u,four));
            let pal = s.clut * CLUT_ENTRIES + select(0u,(s.csa & 15u)*16u,four);
            taps = vec4<u32>(clut[pal+idx.x],clut[pal+idx.y],clut[pal+idx.z],clut[pal+idx.w]);
            if (s.cpsm > 1u) {
                taps = vec4<u32>(expand16(taps.x,s),expand16(taps.y,s),expand16(taps.z,s),expand16(taps.w,s));
            }
        }
    }
    return blend4(taps.x,taps.y,taps.z,taps.w,fx,fy);"""+src[end:]


def vector_base(src):
    """Keep the rounded channels in registers between filtering and MODULATE."""
    begin=src.index("fn blend4(")
    last=src.index("    return o.x |",begin)
    blend=once(src[begin:last],"fn blend4(","fn filtered_channels(")
    blend=once(blend," -> u32 {"," -> vec4<i32> {")
    src=src[:begin]+blend+"    return vec4<i32>(o);\n}\n"+src[begin:]
    begin=src.index("fn sample(s: Setup")
    end=src.index("    let u = uin - 0.5;",begin)
    src=src[:begin]+"""fn sample(s: Setup, uin: f32, vin: f32, k: u32) -> vec4<i32> {
    if (!has(s, F_BILINEAR)) {
        let t = fetch(s, i32(floor(uin)), i32(floor(vin)), k);
        return vec4<i32>(i32(t&255u),i32((t>>8u)&255u),i32((t>>16u)&255u),i32(t>>24u));
    }
"""+src[end:]
    src=once(src,"return blend4(taps.x,","return filtered_channels(taps.x,")
    begin=src.index("    let t = sample(base,u,v,k);")
    end=src.index("    let c = clamp(",begin)
    return src[:begin]+"    let tex = sample(base,u,v,k);\n"+src[end:]


def indexed_material(src,unroll):
    """Only CT32 palettes on private Z24, with the original LOD and rounding."""
    begin=src.index("    let setup_at =",src.index("fn lean_early("))
    end=src.index("\n}",begin)
    src=src[:begin]+"    return min(zin,0xffffffu) >= (owned_z & 0xffffffu);"+src[end:]
    begin=src.index("        if (s.tpsm <= 1u) {",src.index("    var taps: vec4<u32>;"))
    end=src.index("            // T8 tables",begin)
    src=src[:begin]+src[end:]
    begin=src.index("            if (s.cpsm > 1u)",src.index("            // T8 tables"))
    end=src.index("    return blend4(taps.x,",begin)
    src=src[:begin]+"    }\n"+src[end:]
    begin=src.index("fn plot(")
    end=src.index("\n}",begin)
    # Do not rescale level-zero UVs for smaller levels: dimensions can
    # saturate at 1 independently, and integer region masks also shrink.
    sample="""fn indexed_level(s: Setup, uv: vec2<f32>, n: u32) -> u32 {
    var l = s;
    if (n != 0u) { l = level_setup(s,n); }
    return sample(l,uv.x*f32(1u<<l.tw),uv.y*f32(1u<<l.th),0u);
}
"""
    pick="""    var t = indexed_level(base,uv,p.level);
    if (p.frac > 0.0) {
        t = blend_levels(t,indexed_level(base,uv,p.level+1u),p.frac);
    }
""" if unroll else """    var t = 0u;
    for (var i = 0u; i < select(1u,2u,p.frac > 0.0); i++) {
        let c = indexed_level(base,uv,p.level+i);
        if (i == 0u) { t = c; } else { t = blend_levels(t,c,p.frac); }
    }
"""
    return src[:begin]+sample+"""fn plot(s: Setup, x: i32, y: i32, k: u32, at: Attr) {
    let q = select(at.q,1.0,at.q==0.0);
    let uv = vec2<f32>(at.s/q,at.t/q);
    var p = Pick(0u,0.0,1u);
    var base = s;
    if (s.mip != 0u) {
        p = mip_pick(s,q);
        if (p.linear == 0u) { base.flags = s.flags & ~F_BILINEAR; }
    }
"""+pick+"""    let tex = vec4<i32>(i32(t&255u),i32((t>>8u)&255u),i32((t>>16u)&255u),i32(t>>24u));
    let a = i32(at.a);
    let lit = (tex * vec4<i32>(i32(at.r),i32(at.g),i32(at.b),a)) >> vec4<u32>(7u);
    let highlight = mode(s,20u,2u)==3u;
    let alpha = select(a,select(clamp(lit.w,0,255),tex.w,highlight),has(s,F_TCC));
    if (has(s,F_ATE) && u32(alpha)<=s.aref) { return; }
    var rgb = clamp(lit.xyz + vec3<i32>(select(0,a,highlight)),vec3<i32>(0),vec3<i32>(255));
    if (has(s,F_ABE)) {
        let dst = vec3<i32>(i32(owned_color&255u),i32((owned_color>>8u)&255u),i32((owned_color>>16u)&255u));
        let left = select(rgb,vec3<i32>(0),mode(s,12u,2u)==2u);
        let right = select(dst,vec3<i32>(0),mode(s,14u,2u)==2u);
        rgb = clamp((((left-right)*alpha)>>vec3<u32>(7u))+dst,vec3<i32>(0),vec3<i32>(255));
    }
    let word = u32(rgb.x) | (u32(rgb.y)<<8u) | (u32(rgb.z)<<16u) | (u32(alpha)<<24u);
    owned_color = (owned_color & s.fbmsk) | (word & ~s.fbmsk);
    if (!has(s,F_ZMSK)) { owned_z = (owned_z & 0xff000000u) | min(at.z,0xffffffu); }"""+src[end:]


def dual_material(src):
    """Keep the original ordered coverage, GEQUAL and STQ. Skip only identity blends."""
    src=indexed_material(src,True)
    anchor="    let q = select(at.q,1.0,at.q==0.0);"
    src=once(src,anchor,"""    let overlay = has(s,F_ABE);
    let a = i32(at.a);
    // No TCC, alpha write, or depth write in this pass. A zero
    // coefficient leaves Cd unchanged even for a negative Cs-Cd.
    if (overlay && a == 0) { return; }
"""+anchor)
    start=src.index("    let a = i32(at.a);",src.index("    let tex = vec4<i32>",src.index("fn plot(")))
    stop=src.index("\n}",start)
    return src[:start]+"""    let lit = (tex.xyz * vec3<i32>(i32(at.r),i32(at.g),i32(at.b))) >> vec3<u32>(7u);
    var rgb = clamp(lit + vec3<i32>(select(a,0,overlay)),vec3<i32>(0),vec3<i32>(255));
    var alpha = t & 0xff000000u;
    if (overlay) {
        let dst = vec3<i32>(i32(owned_color&255u),i32((owned_color>>8u)&255u),i32((owned_color>>16u)&255u));
        rgb = clamp((((rgb-dst)*a)>>vec3<u32>(7u))+dst,vec3<i32>(0),vec3<i32>(255));
        alpha = owned_color & 0xff000000u;
    } else {
        owned_z = (owned_z & 0xff000000u) | min(at.z,0xffffffu);
    }
    owned_color = u32(rgb.x) | (u32(rgb.y)<<8u) | (u32(rgb.z)<<16u) | alpha;"""+src[stop:]


def inset(src):
    """Private CT32 and one Z16S halfword. Keep the staged depth swizzle."""
    src=indexed_material(src,False)
    src=once(src,"return min(zin,0xffffffu) >= (owned_z & 0xffffffu);",
             "return min(zin,65535u) >= owned_z;")
    src=once(src,"if (!has(s,F_ZMSK)) { owned_z = (owned_z & 0xff000000u) | min(at.z,0xffffffu); }",
             "owned_z = min(at.z,65535u);")
    src=once(src,"        pix_zl = Loc((zbase + (offset ^ 1536u)) & 1048575u, 0u, data[setups + 39u]);",
             "        pix_zl = addr(fmt_at(setups + 35u), sx, sy);")
    src=once(src,"owned_z = atomicLoad(&vram[pix_zl.word]);","owned_z = load_at(pix_zl,0u);")
    # Each invocation owns exactly one half. XOR only that half's changed
    # bits, so two workgroups racing on the same word commute in either order.
    return once(src,"if (owned_z != before_z) { atomicStore(&vram[pix_zl.word],owned_z); }",
                "store_diff(pix_zl,0u,before_z,owned_z);")


def sprite16(src):
    """Masked 16-bit sprites. Preserve the staged pixel and snapshot address functions."""
    begin=src.index("fn shade_at(")
    head=src.index("\n",begin)
    first=src.index("            let x0 = fat(",src.index("        case 1u {",head))
    end=src.index("            let c = vertex_attr(",first)
    body=src[first:end]
    if "s = covered_setup(" not in body or "if (!early(" not in body:
        raise ValueError("review sprite interpolation, scissor and Z")
    stop=src.index("\n}",end)
    # DECAL+TCC ignores the vertex colour. pack16(0x3fff) preserves the
    # low byte. Equation 0x88 is (Cs-0)*As/128+0, including saturation.
    return src[:head]+"""
            var s: Setup;
"""+body+"""            let u = i32(floor(lerp1(a.x, b.x, tx) / 16.0));
            let v = i32(floor(lerp1(a.y, b.y, ty) / 16.0));
            let ix = u32(u) & ((1u << s.tw) - 1u);
            let iy = u32(v) & ((1u << s.th) - 1u);
            let raw = load_texel(addr(s.tf, ix, iy), k);
            let alpha = select(s.ta0, s.ta1, (raw & 32768u) != 0u);
            var gb = raw & 0x7f00u;
            if (has(s, F_ABE)) {
                let g = min(31u, (((raw >> 5u) & 31u) * alpha) >> 7u);
                let b5 = min(31u, (((raw >> 10u) & 31u) * alpha) >> 7u);
                gb = ((g << 5u) | (b5 << 10u)) & 0x7f00u;
            }
            let old = load_at(pix_fl, k);
            store_diff(pix_fl, k, old, (old & 255u) | gb | ((alpha & 128u) << 8u));"""+src[stop:]


def high_lanes(src):
    """Process whole disjoint CT16 blocks in word order, preserving the other three bytes."""
    begin=src.index("    let group = wid.x",src.index("fn raster("))
    end=src.index("\n}",begin)
    return src[:begin]+"""    let group = wid.x + wid.y * 1024u;
    if (group >= prm(3u)) { return; }
    let setup = prm(2u);
    let lane = lid.y * 8u + lid.x;
    let fb = data[setup + 1u] * 64u;
    var offset = group * 64u + lane;
    var value = 0u;
    if (data[setup + 14u] == 50u) {
        let z = data[setup + 5u] * 64u;
        value = atomicLoad(&vram[z + (offset ^ 1536u)]) << 16u;
    } else {
        let origin = data[prm(1u) + 2u];
        let width = prm(3u) / select(224u, 320u, data[setup + 5u] == 8192u);
        let page = group >> 5u;
        let x = ((origin & 65535u) >> 6u) + page % width;
        let y = (origin >> 22u) + page / width;
        offset = (y * 8u + x) * 2048u + (offset & 2047u);
        let raw = atomicLoad(&vram[12544u * 64u + offset]);
        let alpha = select(data[setup + 20u] & 255u, 128u, (raw & 32768u) != 0u);
        let g = (((raw >> 5u) & 31u) * alpha) >> 7u;
        let b = (((raw >> 10u) & 31u) * alpha) >> 7u;
        value = (g << 21u) | (b << 26u) | ((raw & 32768u) << 16u);
    }
    let dst = atomicLoad(&vram[fb + offset]);
    atomicStore(&vram[fb + offset], (dst & 0xFFFFFFu) | (value & 0xFF000000u));"""+src[end:]


def raw_prefix(src):
    """Keep box checks and issue order, including suffix-only and edge tiles."""
    begin=src.index("        case 1u {",src.index("fn shade_at("))
    end=src.index("        default { return; }",begin)
    if "lean_early(p, setup_base, data[p + 24u])" not in src[begin:end]:
        raise ValueError("review raw sprite coverage")
    # GEQUAL with saturated Z always passes; ZMSK is set. MODULATE
    # uses vertex alpha 128, so As is the original CT32 high byte.
    # ALPHA 0x89 = (Cd - 0) * As / 128 + 0. Apply FBA after blending.
    return src[:begin]+"""        case 1u {
            let alpha = owned_color >> 24u;
            let dst = vec3<u32>(owned_color,owned_color>>8u,owned_color>>16u) & vec3<u32>(255u);
            let rgb = min(vec3<u32>(255u),(dst*alpha)>>vec3<u32>(7u));
            owned_color = rgb.x | (rgb.y<<8u) | (rgb.z<<16u) | ((alpha|128u)<<24u);
            return;
        }
"""+src[end:]


def overlay(src):
    """Peel one decoded T8H sprite per tile, then walk the original mixed suffix."""
    begin=src.index("    for (var h = first;",src.index("fn raster("))
    if "let before_color = owned_color;" not in src[src.index("fn raster("):begin]:
        raise ValueError("review private pixel initialization")
    # FST endpoints are half a texel past integer coordinates on both axes.
    # A GREATER failure skips the prefix only. The sprite always masks Z.
    return src[:begin]+"""    if ((owned_z & 0xFFFFFFu) < 65535u) {
        let tex = decoded[data[setups + 24u] + sy * 512u + sx];
        let shift = vec3<u32>(0u,8u,16u);
        let cs = vec3<i32>((vec3<u32>(tex) >> shift) & vec3<u32>(255u));
        let cd = vec3<i32>((vec3<u32>(owned_color) >> shift) & vec3<u32>(255u));
        let rgb = vec3<u32>(clamp(cs + (((cd-cs)*i32(tex >> 24u)) >> vec3<u32>(7u)),
                                  vec3<i32>(0),vec3<i32>(255)));
        let alpha = select(tex,owned_color,data[setups + 4u] != 0u) & 0xFF000000u;
        owned_color = alpha | rgb.r | (rgb.g << 8u) | (rgb.b << 16u);
    }
""" + once(src[begin:],"for (var h = first;","for (var h = first + 1u;")


def page_sweep(src):
    """Linear CT32 and Z24 writes after proving full final column coverage."""
    begin=src.index("    let group = wid.x",src.index("fn raster("))
    end=src.index("\n}",begin)
    if "@compute @workgroup_size(TILE, ROWS)\nfn raster(" not in src:
        raise ValueError("review native 8x8 dispatch dimensions")
    return src[:begin]+"""    let group = wid.x + wid.y * 1024u;
    if (group >= prm(3u)) { return; }
    let setup = prm(2u);
    let pitch = data[setup + 2u];
    let column = (group >> 5u) % pitch;
    let sprite = prm(1u) + (pitch + column) * PRIM_WORDS;
    let word = group * 64u + lid.y * 8u + lid.x;
    let color = data[setup + 1u] * 64u + word;
    let depth = data[setup + 5u] * 64u + word;
    let high = atomicLoad(&vram[depth]) & 0xFF000000u;
    atomicStore(&vram[color], data[sprite + 13u]);
    atomicStore(&vram[depth], high | min(data[sprite + 24u], 0xFFFFFFu));"""+src[end:]


def world_columns(src):
    """Keep the original f32 vertical interpolation, bilinear rounding and signed GS shifts."""
    begin=src.index("@compute @workgroup_size(TILE, ROWS)\nfn raster(")
    end=src.index("\n}",begin)+2
    return src[:begin]+"""fn column_rgb(c: u32) -> vec3<i32> {
    return vec3<i32>(vec3<u32>(c, c >> 8u, c >> 16u) & vec3<u32>(255u));
}
fn column_tap(x: u32, y: u32) -> u32 {
    let page = (x >> 6u) + (y >> 5u) * 8u;
    return atomicLoad(&vram[12544u * 64u + page * 2048u + (spread_x(x) | spread_y(y))]);
}
@compute @workgroup_size(TILE, ROWS)
fn raster(@builtin(workgroup_id) wid: vec3<u32>, @builtin(local_invocation_id) lid: vec3<u32>) {
    let group = wid.x + wid.y * 1024u;
    if (group >= prm(3u)) { return; }
    let tile = prm(0u) + 2u * group;
    let origin = data[tile];
    let x = (origin & 65535u) * 8u + lid.x;
    let y = (origin >> 16u) * 8u + lid.y;
    let page = ((x >> 6u) + (y >> 5u) * 8u) * 2048u;
    let offset = spread_x(x) | spread_y(y);
    let color = data[prm(2u) + 1u] * 64u + page + offset;
    let z = atomicLoad(&vram[7168u * 64u + page + (offset ^ 1536u)]) & 0xFFFFFFu;
    let overlay = data[tile + 3u] - data[tile + 1u] == 2u;
    if (z > 32767u && !overlay) { return; }
    let dst = atomicLoad(&vram[color]);
    var rgb = column_rgb(dst);
    var alpha = dst >> 24u;
    if (z <= 32767u) {
        let u = f32(x) * 0.5 - 0.5;
        // Keep the generic sprite's runtime division and lerp. Folding
        // the height into a constant changes half ties on Adreno.
        let p = prm(1u) + (x >> 5u) * PRIM_WORDS;
        let ty = (f32(y) - fat(p + 5u)) / fat(p + 7u);
        let v = lerp1(fat(p + 16u), fat(p + 19u), ty) / 16.0 - 0.5;
        let xa = u32(max(floor(u), 0.0));
        let xb = u32(floor(u) + 1.0);
        let ya = u32(max(floor(v), 0.0));
        let yb = u32(floor(v) + 1.0);
        let t = blend4(column_tap(xa, ya), column_tap(xb, ya), column_tap(xa, yb),
                       column_tap(xb, yb), u - floor(u), v - floor(v));
        let src = column_rgb(t);
        rgb = clamp((((rgb - src) * i32(alpha)) >> vec3<u32>(7u)) + src, vec3<i32>(0), vec3<i32>(255));
        alpha = t >> 24u;
    }
    if (overlay) {
        let add = data[prm(1u) + (16u + (x >> 5u)) * PRIM_WORDS + 13u];
        let fix = i32(data[prm(2u) + 40u + 9u]);
        rgb = min(((rgb * fix) >> vec3<u32>(7u)) + column_rgb(add), vec3<i32>(255));
        alpha = add >> 24u;
    }
    atomicStore(&vram[color], u32(rgb.x) | (u32(rgb.y) << 8u) | (u32(rgb.z) << 16u) | (alpha << 24u));
}"""+src[end:]


def indexed_pipeline(code):
    # The extra raster pipelines use the same layout. The mip table, if
    # present, is still addressed through prm(9), independently of the key.
    # Include the selector in both the submit and replay pipeline cache keys.
    code=once(code,"bool mip = false;  // kRaster only:", "std::uint8_t mip = 0;  // 2 indexed or CT16, 3 solid. Original key 1:")
    if code.count("bool current_mip = false, current_strips = false;")!=2:
        raise ValueError("review raster pipeline changes")
    code=code.replace("bool current_mip = false, current_strips = false;",
                      "std::uint8_t current_mip = 0; bool current_strips = false;")
    code=once(code,"WGPUComputePipeline g_raster_mip = nullptr;",
              "WGPUComputePipeline g_solid = nullptr, g_material = nullptr, g_stack[ordered_strip::Kinds]{}, g_raster_mip = nullptr;")
    code=once(code,"    if (!c.mip) return c.strips", """    if (c.mip==3) return g_solid;
    if (c.mip>=4) return g_stack[c.mip];
    if (c.mip==2) return g_material;
    if (!c.mip) return c.strips""")
    code=once(code,"WGPUComputePipeline mip{}, strips{}, strips_mip{};",
              "WGPUComputePipeline mip{}, strips{}, strips_mip{}, material{}, solid{}, stack[ordered_strip::Kinds]{};")
    code=once(code,"        std::swap(mip, g_raster_mip);",
              "        std::swap(stack, g_stack);\n        std::swap(solid, g_solid);\n        std::swap(material, g_material);\n        std::swap(mip, g_raster_mip);")
    code=once(code,"        if (mip) wgpuComputePipelineRelease(mip);",
              """        for (auto p : stack) if (p) wgpuComputePipelineRelease(p);
        if (solid) wgpuComputePipelineRelease(solid);
        if (material) wgpuComputePipelineRelease(material);
        if (mip) wgpuComputePipelineRelease(mip);""")
    code=once(code,"    if (g_raster_mip) wgpuComputePipelineRelease(g_raster_mip);",
              """    for (auto& p : g_stack) { if (p) wgpuComputePipelineRelease(p); p=nullptr; }
    if (g_solid) wgpuComputePipelineRelease(g_solid);
    g_solid=nullptr;
    if (g_material) wgpuComputePipelineRelease(g_material);
    g_material=nullptr;
    if (g_raster_mip) wgpuComputePipelineRelease(g_raster_mip);""")
    code=once(code,"bool mobile = false) {","bool mobile = false, WGPUShaderModule special = nullptr) {")
    code=once(code,"        cd.compute.module = module;",
              "        cd.compute.module = special ? special : mobile && compact ? (!mip && level_zero ? level_zero : compact) : module;")
    anchor="        mobile_color32 = g_raster_strips && g_raster_strips_mip;"
    return once(code,anchor,anchor+"""
        if (material_module) {
            const bool indexed=!ordered_strip::stack() && (ordered_strip::indexed_mip() || ordered_strip::inset() || ordered_strip::overlay() || ordered_strip::raw() || ordered_strip::dual());
            g_material=make_pipeline(kRaster,indexed,false,indexed || ordered_strip::prefix_modulate() || ordered_strip::tour() || ordered_strip::sweep(),material_module);
            if (!g_material) return false;
        }
        for (unsigned k=ordered_strip::KindOverlay;k<ordered_strip::Kinds;++k) {
            if (!stack_modules[k]) continue;
            const bool mip=k==ordered_strip::KindOverlay || k==ordered_strip::KindInset || k==ordered_strip::KindMips;
            const bool native=mip || k==ordered_strip::KindSweep || k==ordered_strip::KindPlain;
            g_stack[k]=make_pipeline(kRaster,mip,false,native,stack_modules[k]);
            wgpuShaderModuleRelease(stack_modules[k]);
            if (!g_stack[k]) return false;
        }
        if (solid_module) {
            g_solid=make_pipeline(kRaster,false,false,true,solid_module);
            if (!g_solid) return false;
        }""")


def indexed_swizzle(src):
    """Replace only the four T8/T4 table reads. In-page word bit 3 is an XOR."""
    begin=src.index("            let row1 = s.tf.table")
    end=src.index("            let raw = vec4<u32>",begin)
    if "let addr4 =" not in src[begin:end]: raise ValueError("review four-tap addressing")
    src=src[:begin]+"""            let xs = vec4<u32>(xa,xb,xa,xb);
            let ys = vec4<u32>(ya,ya,yb,yb);
            let xw = (xs & 1u) | ((xs & 6u) << 1u);
            let yw = ((ys & 1u) << 1u) | ((ys & 12u) << 2u) |
                     (((ys << 2u) ^ (ys << 1u)) & 8u);
            let high = select(xs,ys,four);
            let low = select(ys,xs,four);
            let blocks = ((high & 16u) << 2u) | ((high & 32u) << 3u) | ((high & 64u) << 4u) |
                         ((low & select(16u,32u,four)) << select(3u,2u,four)) |
                         ((low & select(32u,64u,four)) << select(4u,3u,four));
            let page = vec4<u32>(x1+y1,x2+y1,x1+y2,x2+y2);
            let addr4 = (page + (blocks | (xw ^ yw))) & 1048575u;
"""+src[end:]
    src=once(src,"            let shifts = (n << vec4<u32>(select(3u,2u,four))) & vec4<u32>(31u);",
             """            let shifts = select(((xs & 8u) << 1u) | ((ys & 2u) << 2u),
                                (xs & 24u) | ((ys & 2u) << 1u),four);""")
    # WGSL bitwise operators use matching vector types on both sides.
    start=src.index("            let xw = (xs & 1u)")
    end=src.index("            let idx = (raw >> shifts)",start)
    import re
    block=re.sub(r"(&|<<) (select\(\d+u,\d+u,four\)|\d+u)",r"\1 vec4<u32>(\2)",src[start:end])
    return src[:start]+block+src[end:]


ELIGIBLE="""
    if (ordered_strip::mode==ordered_strip::PrivateZ || ordered_strip::mode==ordered_strip::PrivatePair ||
        ordered_strip::lean()) {
        auto& stats=ordered_strip::batches;
        ++stats.batches;
        const auto n=b.prims.size()/kPrimWords;
        stats.prims+=n;
        if(!b.fbw || b.minx<0 || b.miny<0 || unsigned(b.maxx)>=64*b.fbw) {
            ++stats.bounds; return false;
        }
        const auto color=pages(b.fbp,b.fbw,b.fpsm,b.minx,b.miny,b.maxx,b.maxy);
        const auto depth=pages(b.zbp,b.fbw,b.zpsm,b.minx,b.miny,b.maxx,b.maxy);
        if(color.hi>kMemorySize || depth.hi>kMemorySize || color.overlaps(depth.lo,depth.hi)) {
            ++stats.alias; return false;
        }
        bool conflict=false,t8h=false,ct32=false;
        for(const auto& t:g_batch_reads) {
            if(t.hi>kMemorySize || t.overlaps(color.lo,color.hi) || t.overlaps(depth.lo,depth.hi)) {
                const bool prefix=(ordered_strip::prefix_modulate() || ordered_strip::tour() ||
                                   (ordered_strip::overlay() && b.setups[14]==27)) &&
                                  n>kDecodePrims && b.prims.data()[1]==1;
                if((!ordered_strip::feedback() && !prefix) || !b.ordered_shapes || b.zpsm!=PSMZ24 ||
                   (b.any_mip && b.mips.size()!=b.setups.size()/kSetupWords*kMipWords)){
                    ++stats.texture; return false;
                }
                conflict=true;
                break;
            }
        }
        if(ordered_strip::lean() && !b.ordered_shapes) { ++stats.kind; return false; }
        for(size_t i=0;i<b.setups.size();i+=kSetupWords){
            const auto f=b.setups[i],m=b.setups[i+7],fmt=b.setups[i+14];
            if((f&2u) && (!ordered_strip::bounded_axis((m>>24)&3u,b.setups[i+15]&255u,b.setups[i+18]) ||
                          !ordered_strip::bounded_axis((m>>26)&3u,b.setups[i+15]>>8,b.setups[i+19]))){
                ++stats.texture; return false;
            }
            if(ordered_strip::lean()){
                if(conflict && (f&2u)){
                    const auto* s=b.setups.data()+i;
                    const auto* mip=b.any_mip ? b.mips.data()+i/kSetupWords*kMipWords : nullptr;
                    const auto tw=s[15]&255u,th=s[15]>>8;
                    if(tw>10 || th>10){ ++stats.texture; return false; }
                    // Reconstruct the original conservative range per setup,
                    // including all higher levels. Do not edit g_batch_reads,
                    // the snapshot, decode plan, or any batch boundary.
                    const int w=std::max(1u<<tw,(s[18]>>16)+1);
                    const int h=std::max(1u<<th,(s[19]>>16)+1);
                    auto t=region(s[12],s[13],fmt,0,0,w-1,h-1);
                    const auto top=mip ? mip_top_of(mip) : 0u;
                    if(top){
                        const auto levels=mip_range(s,mip,top);
                        t.add(levels.lo,levels.hi);
                    }
                    if(t.hi>kMemorySize){ ++stats.texture; return false; }
                    if(fmt==0x1b || t.overlaps(color.lo,color.hi) || t.overlaps(depth.lo,depth.hi)){
                        if(!ordered_strip::feedback_source(s,mip ? *mip : 0u,kCachedWords+kDecodedWords)){
                            ++stats.texture; return false;
                        }
                        t8h|=fmt==0x1b;
                        ct32|=fmt==0;
                    }
                }
                const auto alpha=m&7u;
                if((f&(4u|128u)) || !(f&512u) || !(m&768u) || (m&(3u<<28)) ||
                   ((f&64u) && ((alpha!=5 && alpha!=6) || (m&32u))) ||
                   ((f&2u) && fmt!=0 && fmt!=1 && fmt!=0x13 && fmt!=0x14 && !(conflict && fmt==0x1b))){
                    if(conflict) ++stats.texture; else ++stats.state;
                    return false;
                }
            }
        }
        if(conflict){
            if(!t8h && !ct32){ ++stats.texture; return false; }
            if(ordered_strip::overlay()){
                // Preserve the physical fallback classification and all
                // baseline counters. The material key is selected separately.
                overlay_safe=t8h && !ct32 && b.any_mip && ordered_strip::overlay_prefix(
                    b.prims.data(),n,b.setups.data(),b.setups.size()/kSetupWords,
                    b.mips.data(),kCachedWords+kDecodedWords);
                // In a stack the batches that the overlay shader refuses go on to the other checks.
                if(!ordered_strip::stack() || overlay_safe){
                    ++stats.texture;
                    return false;
                }
            }
            if(ordered_strip::prefix_modulate() || ordered_strip::tour()){
                static_assert(kSetupWords==40 && kMipWords==8 && kPrimWords==28);
                const auto prefix=ct32 && !t8h && n>kDecodePrims ? ordered_strip::modulate_prefix(
                    b.prims.data(),n,b.setups.data(),b.setups.size()/kSetupWords,
                    b.any_mip ? b.mips.data() : nullptr,kCachedWords+kDecodedWords,ordered_strip::tour()) : 0u;
                // This is a subset of Feedback, not a second promotion.
                // Keep all other decoded aliases on the general shader.
                if(!prefix && !ordered_strip::feedback()){ ++stats.texture; return false; }
                if(prefix){
                    ++ordered_strip::prefix_batches;
                    ordered_strip::prefix_prims+=n;
                    ordered_strip::prefix_sprites+=prefix;
                }
            }
            auto& p=ordered_strip::promoted;
            ++p.batches;
            p.prims+=n;
            p.t8h+=t8h;
            p.ct32+=ct32;
        }
        ++stats.eligible;
        stats.selected+=n;
    }
"""


def tile_materials(code):
    """Use the same completed lists for immediate and worker-built draws."""
    # Keep only a setup count in the command's trailing padding. The read
    # footprint is transient; evaluate it before reset_batch. The submit's
    # shape and setup stores may move, so recover pointers from offsets only
    # after place_tiles has grown the arena, and before place_shapes rebases it.
    anchor="    bool strips = false;  // kRaster only:"
    end=code.index("\n",code.index(anchor))
    code=code[:end]+"\n    std::uint16_t pending_setups = 0;\n    std::uint8_t pending_kind = 0;"+code[end:]
    anchor="void place_tiles(tiles::Job *job) {"
    code=once(code,anchor,r"""void finish_material(Command& c,const tiles::Lists& lists,
                     const std::uint32_t* shapes,const std::uint32_t* setups,
                     std::uint32_t prims,std::uint32_t count,unsigned kind){
    if(lists.strips || !lists.tiles || lists.total<lists.tiles) return;
    if(kind==ordered_strip::KindRaw){
        ++ordered_strip::raw_batches;
        ordered_strip::raw_prims+=prims;
        ordered_strip::raw_setups+=count;
        ordered_strip::raw_tiles+=lists.tiles;
        ordered_strip::raw_entries+=lists.total;
        for(unsigned j=0;j<prims && !shapes[j*28];++j) ++ordered_strip::raw_sprites;
    }else if(kind==ordered_strip::KindOverlay){
        if(lists.tiles!=setups[5]/2) return;
        ++ordered_strip::overlay_batches;
        ordered_strip::overlay_prims+=prims;
        ordered_strip::overlay_setups+=count;
        ordered_strip::overlay_tiles+=lists.tiles;
        ordered_strip::overlay_entries+=lists.total;
    }else if(kind==ordered_strip::KindInset){
        ++ordered_strip::inset_batches;
        ordered_strip::inset_prims+=prims;
        ordered_strip::inset_setups+=count;
        ordered_strip::inset_tiles+=lists.tiles;
        ordered_strip::inset_entries+=lists.total;
    }else if(kind==ordered_strip::KindLanes){
        if(!ordered_strip::high_lanes(shapes,prims,setups,count,lists.tiles,lists.total)) return;
        ++ordered_strip::lane_batches;
        ordered_strip::lane_blocks+=lists.tiles;
        (prims>=32 ? ordered_strip::lane_depth : ordered_strip::lane_blend)+=prims;
    }else if(kind==ordered_strip::KindColumns){
        if(!ordered_strip::world_columns(shapes,prims,setups,count,lists.tiles,lists.total)) return;
        ++ordered_strip::column_batches;
        ordered_strip::column_double+=prims==32;
    }else if(kind==ordered_strip::KindSweep){
        if(!ordered_strip::page_sweep(shapes,prims,setups,count,lists.tiles)) return;
        ++ordered_strip::sweep_batches;
        ordered_strip::sweep_prims+=prims;
        ordered_strip::sweep_pages+=lists.tiles/32;
    }else return;
    c.mip=ordered_strip::stack() ? kind : 2;
}

"""+anchor)
    anchor="    tiles::release(job);"
    code=once(code,anchor,"""    if(c.pending_setups){
        finish_material(c,lists,g_shapes.words.data()+record[1],g_arena.data()+record[2],
                        job->count.load(std::memory_order_relaxed),c.pending_setups,c.pending_kind);
        c.pending_setups=0;
        if(c.mip>=2) ++ordered_strip::worker_materials;
    }
"""+anchor)
    anchor="    g_shape_params.push_back(param);"
    return once(code,anchor,"""    if((g_material || ordered_strip::stack()) && ordered_strip::tile_material() && !snapshot && !g_split &&
       !g_strips && g_tile==8 && g_scale==1 && !lists.strips){
        auto& c=g_commands.back();
        const auto count=b.setups.size()/kSetupWords;
        const bool mip=mip_offset!=~0u;
        const bool half=ordered_strip::lanes() && b.fpsm==2;
        const unsigned kind=c.strips ? ordered_strip::KindSweep : ordered_strip::raw() ? ordered_strip::KindRaw :
            mip ? (overlay_safe ? ordered_strip::KindOverlay : ordered_strip::KindInset) :
            half ? ordered_strip::KindLanes : ordered_strip::KindColumns;
        const bool candidate=c.strips ? (ordered_strip::sweep() && !mip && prims<=64) :
            ordered_strip::raw() ? (mip==b.any_mip && (!mip || b.mips.size()==count*kMipWords) && ordered_strip::raw_prefix(
                    b.prims.data(),prims,b.setups.data(),count,mip ? b.mips.data() : nullptr,g_batch_reads)) :
            mip ? (overlay_safe || (ordered_strip::inset() && b.zpsm==58 &&
                    ordered_strip::inset_triangles(b.prims.data(),prims,b.setups.data(),count,g_batch_reads))) :
            (half || ordered_strip::columns());
        if(candidate && count && count<=65535){
            if(job){
                c.pending_setups=static_cast<std::uint16_t>(count);
                c.pending_kind=static_cast<std::uint8_t>(kind);
            }else finish_material(c,lists,b.prims.data(),b.setups.data(),prims,count,kind);
        }
    }
"""+anchor)


def specialize(code,source):
    # A C++ raw string in the staged unit avoids modifying the archived
    # gs_wgsl.cpp.o or requiring its original code generation directory.
    simple=native(source)
    pair=owned(simple)
    fast=lean(source)
    cached=owned(fast)
    taps=four_taps(cached)
    anchor="        if (clut) g_commands.push_back({kLoadClut, (count + 15) / 16, 1, push_params({offset, count})});"
    code=once(code,anchor,"""        if (clut) {
            const auto width=ordered_strip::palette_width();
            if (width && ordered_strip::plan_prefix(records,count,kClutSlots)) {
                const auto groups=(count+width-1)/width;
                ordered_strip::prefix_loads+=count;
                ordered_strip::prefix_groups+=groups;
                g_commands.push_back({kLoadClut,groups,1,push_params({offset,count,width})});
            } else {
                if (width) ordered_strip::prefix_fallback+=count;
                g_commands.push_back({kLoadClut,(count+15)/16,1,push_params({offset,count})});
            }
        }""")
    anchor="    g_commands.push_back({kRaster, std::min(groups, 1024u)"
    code=once(code,anchor,"""    bool overlay_safe=false;
    const auto feedback_before=ordered_strip::promoted.batches;
    const auto prefix_before=ordered_strip::prefix_batches;
"""+anchor)
    code=once(code,"mobile_target32(b)});","mobile_target32(b,overlay_safe)});")
    anchor="    g_shape_params.push_back(param);"
    code=once(code,anchor,"""    if (ordered_strip::sprite16() && g_material && b.fpsm==2 &&
            !g_commands.back().strips && mip_offset==~0u) {
        bool ok=true;
        for(size_t i=0;i<b.setups.size() && ok;i+=kSetupWords)
            ok=ordered_strip::accepts_sprite16(b.setups.data()+i);
        unsigned depth=0,blend=0;
        for(size_t i=0;i<b.prims.size() && ok;i+=kPrimWords){
            const auto* p=b.prims.data()+i;
            if(p[1]!=1){ ok=false; break; }
            const auto* s=b.setups.data()+p[0]*kSetupWords;
            depth+=s[14]==0x32;
            blend+=(s[0]&8)!=0;
        }
        if(ok){
            g_commands.back().mip=2;
            ++ordered_strip::sprite_batches;
            ordered_strip::sprite_prims+=prims;
            ordered_strip::sprite_depth+=depth;
            ordered_strip::sprite_blend+=blend;
            ordered_strip::sprite_snapshot+=snapshot!=0;
        }
    }
    if (ordered_strip::tour() && g_commands.back().strips && prims>kDecodePrims) {
        const bool prefix=ordered_strip::promoted.batches!=feedback_before;
        if(prefix || ((!b.any_mip || mip_offset!=~0u) && ordered_strip::tour_triangles(
                b.prims.data(),prims,b.setups.data(),b.setups.size()/kSetupWords,
                mip_offset!=~0u ? b.mips.data() : nullptr))){
            g_commands.back().mip=2;
            if(!prefix){
                ++ordered_strip::tour_batches;
                ordered_strip::tour_prims+=prims;
            }
        }
    } else if (ordered_strip::prefix_modulate() && ordered_strip::prefix_batches!=prefix_before) {
        g_commands.back().mip=2;
    } else if (ordered_strip::base_shader() && g_commands.back().strips) {
        // Reuse the two MOBILE32 pipeline slots. The physical mip table and
        // prm(9) do not change. The full pipeline accepts a missing table.
        bool base_only=true;
        for (size_t i=0; i<b.setups.size()/kSetupWords; ++i) {
            const auto m=mip_offset==0xFFFFFFFFu ? 0u : b.mips[i*kMipWords];
            if (!ordered_strip::accepts_level_zero(b.setups.data()+i*kSetupWords,m,
                                                   ordered_strip::modulate(),ordered_strip::mixed_alpha())) {
                base_only=false;
                break;
            }
        }
        g_commands.back().mip=!base_only;
        if (base_only) {
            ++ordered_strip::specialized;
            ordered_strip::specialized_prims+=prims;
        } else if (ordered_strip::dual() && mip_offset!=~0u &&
                   ordered_strip::dual_material(b.setups.data(),b.setups.size()/kSetupWords)) {
            g_commands.back().mip=2;
            ++ordered_strip::dual_batches;
            ordered_strip::dual_prims+=prims;
            ordered_strip::dual_setups+=b.setups.size()/kSetupWords;
        } else if (ordered_strip::indexed_mip()) {
            bool indexed=true;
            for (size_t i=0; i<b.setups.size(); i+=kSetupWords) {
                if (!ordered_strip::accepts_indexed(b.setups.data()+i,ordered_strip::mixed_alpha())) { indexed=false; break; }
            }
            if (indexed) {
                g_commands.back().mip=2;
                ++ordered_strip::indexed_batches;
                ordered_strip::indexed_prims+=prims;
            } else if (ordered_strip::solid()) {
                bool solid=true;
                for (size_t i=0; i<b.setups.size(); i+=kSetupWords) {
                    if (!ordered_strip::accepts_solid(b.setups.data()+i)) { solid=false; break; }
                }
                if (solid) {
                    g_commands.back().mip=3;
                    ++ordered_strip::solid_batches;
                    ordered_strip::solid_prims+=prims;
                }
            }
        }
    }
    // base_shader() has already picked the cheaper program where the pipeline without mipmaps is set.
    if (ordered_strip::stack() && g_commands.back().strips && g_commands.back().mip<2 &&
            (g_commands.back().mip || !ordered_strip::base_shader())) {
        if (const auto kind=ordered_strip::stack_kind(b.setups.data(),b.setups.size()/kSetupWords))
            g_commands.back().mip=static_cast<std::uint8_t>(kind);
    }
"""+anchor)
    code=once(code,"struct Batch {","struct Batch {\n    bool ordered_shapes = true;")
    anchor="    const bool fresh_batch = b.prims.empty();"
    code=once(code,anchor,anchor+"""
    if (ordered_strip::lean()) {
        const bool ok=(rec[1]&kKindMask)<=1;
        b.ordered_shapes=fresh_batch ? ok : b.ordered_shapes && ok;
    }""")
    # Evaluate eligibility after plan_decodes, with the full setup and mip
    # range helpers in scope. A missing physical table cannot authorize reuse.
    start=code.index("bool mobile_target32(const Batch &b) {")
    end=code.index("\n}",start)+2
    target=once(code[start:end],"bool mobile_target32(const Batch &b)","bool mobile_target32(const Batch &b,bool& overlay_safe)")
    code=code[:start]+code[end:]
    code=once(code,"void flush_batch() {",target+"\n\nvoid flush_batch() {")
    code=once(code,"    ++rig_mobile_batches;",ELIGIBLE+"    ++rig_mobile_batches;")
    anchor="    source.code = shader_text.empty() ? view(kGsShader) : WGPUStringView{shader_text.data(), shader_text.size()};"
    code=once(code,anchor,anchor+"""
    if(ordered_strip::palette_width()) source.code=view(kOrderedPalette);
    if(ordered_strip::mode>=ordered_strip::Native && ordered_strip::mode<=ordered_strip::PrivatePair){
        if(requested_scale!=1 || !shader_text.empty() || g_live || hw::enabled() ||
                g_tex_overrides_enabled || g_tex_dump_enabled || os::env("PS2_MOBILE_POINT")=="1") return false;
        source.code=ordered_strip::mode==ordered_strip::Native ? view(kOrderedNative) : view(kOrderedOwned);
    }""")
    anchor='    const char *trusted_why = "";'
    code=once(code,anchor,anchor+"""
    if(ordered_strip::mode>=ordered_strip::Trusted &&
       (requested_scale!=1 || !shader_text.empty() || g_live || hw::enabled() ||
        g_tex_overrides_enabled || g_tex_dump_enabled || os::env("PS2_MOBILE_POINT")=="1")) return false;""")
    code=once(code,'os::env("PS2_GPU_TRUSTED"), &trusted_why',
              '(ordered_strip::trusted() ? "1" : os::env("PS2_GPU_TRUSTED")), &trusted_why')
    anchor="    const int scale = static_cast<int>(requested_scale), tile = g_tile;"
    code=once(code,anchor,anchor+r"""
    WGPUShaderModule compact=nullptr,level_zero=nullptr,material_module=nullptr,solid_module=nullptr;
    WGPUShaderModule stack_modules[ordered_strip::Kinds]{};
    if(ordered_strip::lean()){
        switch(ordered_strip::mode){
            case ordered_strip::LeanPair: source.code=view(kOrderedLeanPair); break;
            case ordered_strip::Hits: source.code=view(kOrderedHits); break;
            case ordered_strip::Taps:
            case ordered_strip::TapsRing:
            case ordered_strip::TapsSprite16:
            case ordered_strip::ReuseSprite16:
            case ordered_strip::PaletteSprite16:
            case ordered_strip::ReuseUpload:
            case ordered_strip::PaletteUpload:
            case ordered_strip::TapsUpload:
            case ordered_strip::ReuseFeedback:
            case ordered_strip::PaletteFeedback:
            case ordered_strip::TapsFeedback:
            case ordered_strip::TapsTour:
            case ordered_strip::TourUpload:
            case ordered_strip::TourRing:
            case ordered_strip::FeedbackPrefix:
            case ordered_strip::FeedbackUpload:
            case ordered_strip::FeedbackInset:
            case ordered_strip::TapsPalette:
            case ordered_strip::ReuseSweep:
            case ordered_strip::TapsColumns:
            case ordered_strip::ReuseLanes:
            case ordered_strip::TapsLanes:
            case ordered_strip::ReuseInset:
            case ordered_strip::TapsInset:
            case ordered_strip::ReuseOverlay:
            case ordered_strip::ReuseRaw:
            case ordered_strip::ReuseDual:
            case ordered_strip::TapsOverlay:
            case ordered_strip::TourStack:
            case ordered_strip::FeedbackStack:
            case ordered_strip::RallyStack:
            case ordered_strip::PrefixModulate:
            case ordered_strip::TapsZero:
            case ordered_strip::TapsModulate:
            case ordered_strip::TapsReuse:
            case ordered_strip::IndexedMip:
            case ordered_strip::IndexedUnroll:
            case ordered_strip::IndexedVector:
            case ordered_strip::MixedAlpha:
            case ordered_strip::MixedSolid:
            case ordered_strip::IndexedSolid:
            case ordered_strip::ReusePaletteOne:
            case ordered_strip::ReusePaletteEight:
            case ordered_strip::TapsModulateReuse: source.code=view(kOrderedTaps); break;
            case ordered_strip::TapsSwizzle: source.code=view(kOrderedTapsSwizzle); break;
            case ordered_strip::HitsTaps: source.code=view(kOrderedHitsTaps); break;
            case ordered_strip::PaletteOne:
            case ordered_strip::PaletteEight:
            case ordered_strip::DirectReuse:
            case ordered_strip::ModulateReuse:
            case ordered_strip::LevelZero:
            case ordered_strip::Modulate: source.code=view(kOrderedLeanPair); break;
            default: source.code=view(kOrderedLean); break;
        }
        compact=trusted ? wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None)
                        : wgpuDeviceCreateShaderModule(g_device,&md);
        if(!compact) return false;
        if(ordered_strip::base_shader()){
            if(ordered_strip::trace || g_strips || g_split) return false;
            if(ordered_strip::mixed_alpha()) source.code=view(kOrderedMixed);
            else if(ordered_strip::mode==ordered_strip::IndexedVector) source.code=view(kOrderedVector);
            else if(ordered_strip::mode>=ordered_strip::TapsZero)
                source.code=ordered_strip::modulate() ? view(kOrderedTapsModulate) : view(kOrderedTapsZero);
            else source.code=ordered_strip::modulate() ? view(kOrderedModulate) : view(kOrderedLevelZero);
            level_zero=trusted ? wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None)
                               : wgpuDeviceCreateShaderModule(g_device,&md);
            if(!level_zero) return false;
            if(ordered_strip::solid()){
                source.code=view(kOrderedSolid);
                solid_module=trusted ? wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None)
                                     : wgpuDeviceCreateShaderModule(g_device,&md);
                if(!solid_module) return false;
            }
        }
        if(ordered_strip::indexed_mip() || ordered_strip::sprite16() || ordered_strip::prefix_modulate() || ordered_strip::tour() || (!ordered_strip::stack() && ordered_strip::tile_material()) || ordered_strip::dual()){
            if(ordered_strip::trace || g_strips || g_split) return false;
            source.code=ordered_strip::stack() ? view(kOrderedTour) :
                        ordered_strip::dual() ? view(kOrderedDual) :
                        ordered_strip::raw() ? view(kOrderedRaw) :
                        ordered_strip::overlay() ? view(kOrderedOverlay) :
                        ordered_strip::inset() ? view(kOrderedInset) :
                        ordered_strip::lanes() ? view(kOrderedLanes) :
                        ordered_strip::columns() ? view(kOrderedColumns) :
                        ordered_strip::sweep() ? view(kOrderedSweep) :
                        ordered_strip::tour() ? view(kOrderedTour) :
                        ordered_strip::prefix_modulate() ? view(kOrderedPrefix) :
                        ordered_strip::sprite16() ? view(kOrderedSprite16) :
                        ordered_strip::mode==ordered_strip::IndexedMip ? view(kOrderedIndexed) : view(kOrderedUnroll);
            material_module=trusted ? wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None)
                                    : wgpuDeviceCreateShaderModule(g_device,&md);
            if(!material_module) return false;
        }
        if(ordered_strip::stack()){
            const struct { unsigned kind; bool on; const char* code; } list[]={
                {ordered_strip::KindOverlay,ordered_strip::overlay(),kOrderedOverlay},
                {ordered_strip::KindInset,ordered_strip::inset(),kOrderedInset},
                {ordered_strip::KindLanes,ordered_strip::lanes(),kOrderedLanes},
                {ordered_strip::KindColumns,ordered_strip::columns(),kOrderedColumns},
                {ordered_strip::KindSweep,ordered_strip::sweep(),kOrderedSweep},
                {ordered_strip::KindMips,ordered_strip::part(ordered_strip::Mips),kOrderedUnroll},
                {ordered_strip::KindPlain,ordered_strip::part(ordered_strip::Plain),kOrderedSolid}};
            for(const auto& e:list){
                if(!e.on) continue;
                source.code=view(e.code);
                stack_modules[e.kind]=trusted ? wgpuDeviceCreateShaderModuleTrusted(g_device,&md,WGPUShaderRuntimeChecks_None)
                                              : wgpuDeviceCreateShaderModule(g_device,&md);
                if(!stack_modules[e.kind]) return false;
            }
        }
    }
    std::fprintf(stderr,"[ordered-shader] lean=%d trusted=%d tile=%d precise=%d\n",
        int(compact!=nullptr),int(trusted),tile,int(ordered_strip::precise()));""")
    code=tile_materials(indexed_pipeline(code))
    code=once(code,'    std::fprintf(stderr, "[gpu] %d shaders compiled',
              '    if(solid_module) wgpuShaderModuleRelease(solid_module);\n    if(material_module) wgpuShaderModuleRelease(material_module);\n    if(level_zero) wgpuShaderModuleRelease(level_zero);\n    if(compact) wgpuShaderModuleRelease(compact);\n    std::fprintf(stderr, "[gpu] %d shaders compiled')
    code=once(code,"WGPUConstantEntry constants[10];","WGPUConstantEntry constants[11];")
    anchor='        set(mobile, "MOBILE32", 1.0);'
    code=once(code,anchor,anchor+'\n        set(mobile && ordered_strip::owns_color(),"OWN_COLOR",1.0);')
    return ('static const char kOrderedNative[]=R"GSW('+simple+')GSW";\n'
            'static const char kOrderedPalette[]=R"GSW('+prefix_palette(source)+')GSW";\n'
            'static const char kOrderedLean[]=R"GSW('+fast+')GSW";\n'
            'static const char kOrderedLeanPair[]=R"GSW('+cached+')GSW";\n'
            'static const char kOrderedHits[]=R"GSW('+compact_hits(cached)+')GSW";\n'
            'static const char kOrderedTaps[]=R"GSW('+taps+')GSW";\n'
            'static const char kOrderedTapsSwizzle[]=R"GSW('+indexed_swizzle(taps)+')GSW";\n'
            'static const char kOrderedTapsZero[]=R"GSW('+level_zero(taps)+')GSW";\n'
            'static const char kOrderedTapsModulate[]=R"GSW('+level_zero(taps,True)+')GSW";\n'
            'static const char kOrderedPrefix[]=R"GSW('+prefix_modulate(level_zero(taps,True))+')GSW";\n'
            'static const char kOrderedTour[]=R"GSW('+prefix_modulate(mixed_alpha(level_zero(taps,True)))+')GSW";\n'
            'static const char kOrderedVector[]=R"GSW('+vector_base(level_zero(taps,True))+')GSW";\n'
            'static const char kOrderedMixed[]=R"GSW('+mixed_alpha(level_zero(taps,True))+')GSW";\n'
            'static const char kOrderedSolid[]=R"GSW('+solid_material(cached)+')GSW";\n'
            'static const char kOrderedSweep[]=R"GSW('+page_sweep(cached)+')GSW";\n'
            'static const char kOrderedColumns[]=R"GSW('+world_columns(source)+')GSW";\n'
            'static const char kOrderedLanes[]=R"GSW('+high_lanes(source)+')GSW";\n'
            'static const char kOrderedInset[]=R"GSW('+inset(taps)+')GSW";\n'
            'static const char kOrderedOverlay[]=R"GSW('+overlay(taps)+')GSW";\n'
            'static const char kOrderedRaw[]=R"GSW('+raw_prefix(taps)+')GSW";\n'
            'static const char kOrderedDual[]=R"GSW('+dual_material(taps)+')GSW";\n'
            'static const char kOrderedSprite16[]=R"GSW('+sprite16(source)+')GSW";\n'
            'static const char kOrderedIndexed[]=R"GSW('+indexed_material(taps,False)+')GSW";\n'
            'static const char kOrderedUnroll[]=R"GSW('+indexed_material(taps,True)+')GSW";\n'
            'static const char kOrderedHitsTaps[]=R"GSW('+compact_hits(taps)+')GSW";\n'
             'static const char kOrderedLevelZero[]=R"GSW('+level_zero(cached)+')GSW";\n'
             'static const char kOrderedModulate[]=R"GSW('+level_zero(cached,True)+')GSW";\n'
            'static const char kOrderedOwned[]=R"GSW('+pair+')GSW";\n'+code)


def frame24(code):
    """For a game that draws into a 24-bit frame (PSMCT24, laid out like PSMCT32): it may use the fast programs too.

    Their batches never look at the frame's alpha (ELIGIBLE), so only the last store matters: the upper byte of the word belongs to
    somebody else and stays. The game's game.env asks for this with frame24=1; for every other game the programs stay as they are.
    """
    old = "        if (OWN_COLOR && owned_color != before_color) { atomicStore(&vram[pix_fl.word],owned_color); }"
    if code.count(old) < 10 or code.count(old) != code.count("    let before_color = owned_color;"):
        raise ValueError("review the last store of the fast programs")
    code = code.replace(old, """        if (OWN_COLOR) {
            let theirs = select(0u,0xFF000000u,data[setups + 3u] == 1u);
            let word = (owned_color & ~theirs) | (before_color & theirs);
            if (word != before_color) { atomicStore(&vram[pix_fl.word],word); }
        }""")
    code = once(code, "    if (!mobile_color32 || b.fpsm != PSMCT32 || (b.zpsm != PSMZ24 && b.zpsm != PSMZ32))",
                """    if (!mobile_color32 || (b.fpsm != PSMCT32 && (b.fpsm != PSMCT24 || !ordered_strip::owns_color())) ||
        (b.zpsm != PSMZ24 && b.zpsm != PSMZ32))""")
    # One shape whose texture shares memory with the frame keeps its whole batch on the slow program. A big batch is cut there, a few times
    # per picture at most. The order of the shapes does not change.
    code = exact_levels(code)
    code = once(code, "struct Batch {\n", "struct Batch {\n    bool shares = false;            // a texture of it lies in the frame's or the depth buffer's memory\n")
    code = once(code, "    g_batch_reads.clear();\n    b.key = ~0ull;\n", "    g_batch_reads.clear();\n    b.shares = false;\n    b.key = ~0ull;\n")
    code = once(code, "    const Range &tex = cache.tex;\n    if (flags & 2u) {\n        if (!b.prims.empty()) {\n            batch_ranges();\n",
                """    const Range &tex = cache.tex;
    if (flags & 2u) {
        if (!b.prims.empty()) {
            batch_ranges();
            const bool shares = cache.meets(b.fb_range) || cache.meets(b.z_range);
            if (shares != b.shares) {
                static const std::size_t big = [] { const char *v = std::getenv("PS2_CUT"); return std::size_t(v ? std::atoi(v) : 256); }();
                static std::uint64_t field = 0;
                static unsigned cuts = 0;
                if (field != frame_count()) field = frame_count(), cuts = 0;
                if (big && (b.shares || b.prims.size() / kPrimWords >= big) && cuts < 16) {
                    ++cuts;
                    emit_all();
                }
                if (!b.prims.empty()) b.shares = true;
            }
        }
        if (!b.prims.empty()) {
""")
    code = once(code, "    b.maxy = std::max(b.maxy, maxy);\n    if (b.prims.size() >= kPrimWords * 65536) {",
                """    b.maxy = std::max(b.maxy, maxy);
    if (fresh_batch && (flags & 2u)) {
        batch_ranges();
        b.shares = cache.meets(b.fb_range) || cache.meets(b.z_range);
    }
    if (b.prims.size() >= kPrimWords * 65536) {""")
    return code


def exact_levels(code):
    """The memory of a texture with mipmaps, level by level.

    The renderer takes everything from the first to the last byte of all levels. A game that keeps the small levels behind its buffers then
    seems to read the frame: every sprite with such a texture ended its batch and copied the frame and the depth buffer first
    (Rumble Racing: the sun's flare, 17 copies of 0.9 MB in each picture).
    """
    code = once(code, "Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t top);\n",
                """Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t top);
Range mip_level(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t n);
""")
    code = once(code, "Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t top) {\n",
                """Range mip_level(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t n) {
    return mip_range(setup, mip, n, n);
}

Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t top) {
    return mip_range(setup, mip, 1, top);
}

Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t from, std::uint32_t top) {
""")
    code = once(code, "Range mip_level(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t n) {\n",
                "Range mip_range(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t from, std::uint32_t top);\n"
                "Range mip_level(const std::uint32_t *setup, const std::uint32_t *mip, std::uint32_t n) {\n")
    code = once(code, "    for (std::uint32_t n = 1; n <= top; ++n) {\n        const std::uint32_t lw = tw > n",
                "    for (std::uint32_t n = from; n <= top; ++n) {\n        const std::uint32_t lw = tw > n")
    # What a setup reads, kept with it: the base texture first, then the levels.
    code = once(code, "    Range tex;\n    int route = 0;  // hw::live_route of this setup",
                """    Range tex;
    Range levels[8];
    bool meets(const Range &r) const {
        for (std::uint32_t n = 0; n <= mip_top; ++n)
            if (levels[n].overlaps(r.lo, r.hi)) return true;
        return false;
    }
    int route = 0;  // hw::live_route of this setup""")
    code = once(code, "            cache.tex = region(w[12], w[13], w[14], 0, 0, tex_w - 1, tex_h - 1);\n",
                """            cache.tex = region(w[12], w[13], w[14], 0, 0, tex_w - 1, tex_h - 1);
            cache.levels[0] = cache.tex;
            for (std::uint32_t n = 1; n <= cache.mip_top; ++n) cache.levels[n] = mip_level(w, cache.mip, n);
""")
    code = once(code, "            if (written(tex)) {\n", """            bool reads_drawn = written(cache.levels[0]);
            for (std::uint32_t n = 1; n <= cache.mip_top; ++n) reads_drawn = reads_drawn || written(cache.levels[n]);
            if (reads_drawn) {
""")
    begin = code.index("        if (g_batch_reads.empty() || g_batch_reads.back().lo != tex.lo")
    end = code.index("            if (!known) g_batch_reads.push_back(tex);\n        }\n", begin)
    code = code[:begin] + """        if (b.reads_serial != cache.serial) {
            b.reads_serial = cache.serial;
            for (std::uint32_t n = 0; n <= cache.mip_top; ++n) {
                const Range &one = cache.levels[n];
                bool known = false;
                for (const Range &t : g_batch_reads) known = known || (t.lo <= one.lo && one.hi <= t.hi);
                if (!known) g_batch_reads.push_back(one);
            }
        }
""" + code[end + len("            if (!known) g_batch_reads.push_back(tex);\n        }\n"):]
    code = once(code, "struct Batch {\n", "struct Batch {\n    std::uint32_t reads_serial = 0;  // the cache serial of the setup whose textures are the last ones in g_batch_reads\n")
    code = once(code, "    g_batch_reads.clear();\n    b.key = ~0ull;\n", "    b.reads_serial = 0;\n    g_batch_reads.clear();\n    b.key = ~0ull;\n")
    # snapshot_batch
    code = once(code, "        Range t = top ? rectangle : listed ?", """        if (top) {
            for (std::uint32_t n = 0; n <= top; ++n) {
                const Range one = n ? mip_level(setup, mip, n) : rectangle;
                if (b.zwrite && one.overlaps(z.lo, z.hi)) shared.add(std::max(one.lo, z.lo), std::min(one.hi, z.hi)), rect = false, reads_z = true;
                if (one.overlaps(fb.lo, fb.hi)) shared.add(std::max(one.lo, fb.lo), std::min(one.hi, fb.hi)), rect = false;
            }
            continue;
        }
        Range t = top ? rectangle : listed ?""")
    # and the choice of the fast programs
    code = once(code, "                    if(fmt==0x1b || t.overlaps(color.lo,color.hi) || t.overlaps(depth.lo,depth.hi)){\n",
                """                    const auto base=region(s[12],s[13],fmt,0,0,w-1,h-1);
                    bool meets=base.overlaps(color.lo,color.hi) || base.overlaps(depth.lo,depth.hi);
                    for(unsigned k=1;k<=top && !meets;++k){
                        const auto one=mip_level(s,mip,k);
                        meets=one.overlaps(color.lo,color.hi) || one.overlaps(depth.lo,depth.hi);
                    }
                    if(fmt==0x1b || meets){
""")
    return code


def wide(code, source):
    """For games whose race the fast programs above refuse: fog, a 16-bit depth buffer, any alpha test, any texture format.

    One more program, with and without mipmaps, for batches that got none of the others. Like them it keeps the pixel's color and depth in
    registers from the first shape to the last; what it leaves out is only what wide_target() excludes: destination alpha tests,
    lines and points, textures in the memory that the batch draws to. A 16-bit depth value shares its word with another pixel, so the change
    of the own half goes back with one atomicXor. The game's game.env asks for this with wide=1. PS2_WIDE=0 turns it off, to compare.
    """
    src = owned(lean(source, wide=True))
    place = "        pix_zl = Loc((zbase + (offset ^ 1536u)) & 1048575u, 0u, data[setups + 39u]);"
    src = once(src, place, "        if (data[setups + 39u] == 0xFFFFu) { pix_zl = addr(fmt_at(setups + 35u),sx,sy); } else {\n    " + place + "\n        }")
    src = once(src, "        owned_z = atomicLoad(&vram[pix_zl.word]);", "        owned_z = atomicLoad(&vram[pix_zl.word]) >> pix_zl.shift;")
    src = once(src, "        if (owned_z != before_z) { atomicStore(&vram[pix_zl.word],owned_z); }", """        if (owned_z != before_z) {
            if (pix_zl.mask == 0xFFFFu) { atomicXor(&vram[pix_zl.word],((owned_z ^ before_z) & 0xFFFFu) << pix_zl.shift); }
            else { atomicStore(&vram[pix_zl.word],owned_z); }
        }""")
    src = once(src, "fn lean_early(p: u32, setups: u32, zin: u32) -> bool {", "fn lean_early(p: u32, setups: u32, y: i32, zin: u32) -> bool {")
    src = once(src, "    let ztst = (data[setup_at + 7u] >> 8u) & 3u;\n", """    let modes = data[setup_at + 7u];
    let scan = (modes >> 28u) & 3u;            // 2: even lines stay as they are, 3: odd ones
    if (scan > 1u && (u32(y) & 1u) == (scan & 1u)) { return false; }
    let ztst = (modes >> 8u) & 3u;
""")
    for z in ("tz", "data[p + 24u]"):
        src = once(src, f"!lean_early(p, setup_base, {z})", f"!lean_early(p, setup_base, y, {z})")
    src = four_taps(src)
    src = once(src, "        } else {\n            // T8 tables count bytes, T4 tables count nibbles.", """        } else if (s.tpsm != 0x13u && s.tpsm != 0x14u) {
            taps = vec4<u32>(fetch_at(s,xa,ya,k),fetch_at(s,xb,ya,k),fetch_at(s,xa,yb,k),fetch_at(s,xb,yb,k));
        } else {
            // T8 tables count bytes, T4 tables count nibbles.""")
    code = once(code, "\n\nvoid flush_batch() {", """

bool wide_target(const Batch &b) {
    static const bool on = os::env("PS2_WIDE") != "0";
    if (!on || !mobile_color32 || !b.ordered_shapes || b.fpsm != PSMCT32 ||
        (b.zpsm != PSMZ32 && b.zpsm != PSMZ24 && b.zpsm != PSMZ16 && b.zpsm != PSMZ16S)) return false;
    if (!b.fbw || b.minx < 0 || b.miny < 0 || unsigned(b.maxx) >= 64 * b.fbw) return false;
    const auto color = pages(b.fbp, b.fbw, b.fpsm, b.minx, b.miny, b.maxx, b.maxy);
    const auto depth = pages(b.zbp, b.fbw, b.zpsm, b.minx, b.miny, b.maxx, b.maxy);
    if (color.hi > kMemorySize || depth.hi > kMemorySize) return false;
    // Displays are drawn with the depth buffer's address left at the frame's: no shape of the batch tests or writes a depth value then.
    bool deep = false;
    for (std::size_t i = 0; i < b.setups.size(); i += kSetupWords) deep = deep || !(b.setups[i] & 32u) || ((b.setups[i + 7] >> 8) & 3u) != 1u;
    if (deep && color.overlaps(depth.lo, depth.hi)) return false;
    for (const auto &t : g_batch_reads)
        if (t.hi > kMemorySize || t.overlaps(color.lo, color.hi) || (deep && t.overlaps(depth.lo, depth.hi))) return false;
    for (std::size_t i = 0; i < b.setups.size(); i += kSetupWords) {
        const auto *s = b.setups.data() + i;
        const auto f = s[0], m = s[7];
        if ((f & 128u) || !(f & 512u) || !(m & 768u)) return false;
        if ((f & 2u) && (!ordered_strip::bounded_axis((m >> 24) & 3u, s[15] & 255u, s[18]) ||
                         !ordered_strip::bounded_axis((m >> 26) & 3u, s[15] >> 8, s[19]))) return false;
    }
    ++ordered_strip::wide_batches;
    ordered_strip::wide_prims += b.prims.size() / kPrimWords;
    return true;
}

void flush_batch() {""")
    code = once(code, "    if((g_material || ordered_strip::stack()) && ordered_strip::tile_material() && !snapshot && !g_split &&\n",
                """    if (ordered_strip::stack() && !snapshot && !g_split && !lists.strips && !g_commands.back().strips && wide_target(b))
        g_commands.back().mip = mip_offset != ~0u ? ordered_strip::KindWideMips : ordered_strip::KindWide;
    if((g_material || ordered_strip::stack()) && ordered_strip::tile_material() && !snapshot && !g_split &&
""")
    code = once(code, "                {ordered_strip::KindPlain,ordered_strip::part(ordered_strip::Plain),kOrderedSolid}};",
                """                {ordered_strip::KindPlain,ordered_strip::part(ordered_strip::Plain),kOrderedSolid},
                {ordered_strip::KindWide,true,kOrderedWide},{ordered_strip::KindWideMips,true,kOrderedWide}};""")
    code = once(code, "k==ordered_strip::KindOverlay || k==ordered_strip::KindInset || k==ordered_strip::KindMips;",
                "k==ordered_strip::KindOverlay || k==ordered_strip::KindInset || k==ordered_strip::KindMips || k==ordered_strip::KindWideMips;")
    code = once(code, "const bool native=mip || k==ordered_strip::KindSweep || k==ordered_strip::KindPlain;",
                "const bool native=mip || k==ordered_strip::KindSweep || k==ordered_strip::KindPlain || k==ordered_strip::KindWide;")
    return 'static const char kOrderedWide[]=R"GSW(' + src + ')GSW";\n' + code


def gather(code):
    """Send texture uploads and palette loads in groups, for games that alternate between them before every batch.

    Uploads that follow each other already share a command, and so do palette loads, but texture, palette, texture, palette was a command and a wait
    of the graphics chip each. What may trade places was decided by whole pages, so a palette beside a texture kept both apart. Now every upload and
    load gets a step from the blocks of 256 bytes that it writes or reads: an upload comes after every load that read these blocks before it and after
    every upload that wrote them, a load after every upload that it reads. Loads keep their order among themselves. One step is one command. An upload
    whose blocks are all written over by later ones, before any load reads them, is left out: no batch lies between, as a batch that reads them would
    have sent the list first.

    These games also send every texture through the same place in memory, and each time the open batch had to go out, as it still read the texture
    before. Most of these textures are in the decode cache, which finds them by their contents. settle() looks there first: when every texture of the
    batch in the memory that is about to change is kept, the batch reads them from the cache and stays open. A texture that is missed for the second
    time is decoded with its batch, however small, so that it is there the next time. A palette load that then has no reader, and whose colours the
    next load replaces, is left out, and with it often the upload that brought it.

    The cache's number for a block of memory grew with every upload that covers only a part of it, so a small icon was new in every picture.
    patched_id() keeps such uploads as a short list over the block's last whole contents and drops those that a newer one covers, and view_id() asks
    only for those that the texture or palette can see. And the number of a texture's bytes was that of its place in the ring of uploaded data, which
    is full after a picture or two: content_id() reads the bytes. The part of the palette memory that a palette is loaded into (CSA) is no longer a
    part of any number: the colours do not depend on it. And a palette of 256 colours is numbered in parts of 16: the icons of Tokyo Xtreme Racer
    Drift use the first part, while the memory of the others holds something else in every picture.
    The game's game.env asks for this with gather=1. PS2_GATHER=0 turns it off, to compare.
    """
    code = once(code, "struct PreOp {\n", "struct PreOp {\n    std::uint32_t step = 0;      // gather_pre\n")
    code = once(code, "void emit_pre() {\n", """bool gather_on() {
    static const bool on = os::env("PS2_GATHER") != "0";
    return on && !g_live && !hwcache::g_on && !g_bench.capturing && !g_swizzle.empty();
}

bool settle_on() {
    static const bool on = os::env("PS2_SETTLE") != "0";
    return on && gather_on() && g_dec_on && g_dec_small && g_decode && g_scale == 1 && !hw::enabled() && !g_tex_dump_enabled && !g_tex_overrides_enabled;
}

bool setup_mips(std::uint32_t i) {
    const Batch &b = g_batch;
    return b.any_mip && (i + 1) * kMipWords <= b.mips.size() && mip_top_of(b.mips.data() + i * kMipWords);
}

// Take the texture of a setup from the decode cache, as plan_decodes would when the batch goes out.
bool settle_setup(std::uint32_t *w) {
    if (!(w[0] & 2u) || w[24] != 0xFFFFFFFFu) return true;
    const std::uint32_t tw = w[15] & 0xFFu, th = w[15] >> 8;
    const auto inside = [](std::uint32_t mode, std::uint32_t region, std::uint32_t size) { return mode < 2 || ((region & 0x3FFu) < (1u << size) && (region >> 16) < (1u << size)); };
    if (tw > 10 || th > 10 || !inside((w[7] >> 24) & 3u, w[18], tw) || !inside((w[7] >> 26) & 3u, w[19], th)) return ++ordered_strip::pre_why[0], false;
    std::uint64_t ident;
    if (!texture_id(w, ident)) return ++ordered_strip::pre_why[1], false;
    std::uint32_t key[8];
    key_of(w, key);
    const std::uint64_t pal = palette_id(w);
    const auto [first, last] = g_kept_index.equal_range(kept_hash(key, pal, ident));
    for (auto it = first; it != last; ++it) {
        Kept &e = g_kept[it->second];
        if (e.pal != pal || e.ident != ident || !std::equal(key, key + 8, e.key)) continue;
        e.used = g_serial;
        e.batch = g_dec_batch;
        w[24] = e.offset;
        g_held.push_back(it->second);
        return true;
    }
    g_dec_want = true;
    return ++ordered_strip::pre_why[2], false;
}

// Memory that the open batch reads is about to change. True: every texture in it is kept, the batch reads it from there and stays open.
bool settle(const Range &r) {
    Batch &b = g_batch;
    const std::uint32_t setups = static_cast<std::uint32_t>(b.setups.size() / kSetupWords);
    if (!settle_on() || g_exact.pending_valid || g_exact.state == 1 || g_setup_reads.size() < setups) return false;
    batch_ranges();
    static std::vector<Range> rest;
    rest.clear();
    bool all = true;
    for (std::uint32_t i = 0; i < setups; ++i) {
        std::uint32_t *w = b.setups.data() + i * kSetupWords;
        if (!(w[0] & 2u)) continue;
        const bool mips = setup_mips(i);
        if (w[24] != 0xFFFFFFFFu && !mips) continue;
        const Range &t = g_setup_reads[i];
        if (t.overlaps(r.lo, r.hi)) {
            if (b.fb_range.overlaps(t.lo, t.hi) || (b.zte && b.z_range.overlaps(t.lo, t.hi))) return ++ordered_strip::pre_why[3], false;
            if (mips) return ++ordered_strip::pre_why[4], false;
            all &= settle_setup(w);
        } else if (rest.empty() || rest.back().lo != t.lo || rest.back().hi != t.hi) {
            bool known = false;
            for (const Range &o : rest) known = known || (o.lo <= t.lo && t.hi <= o.hi);
            if (!known) rest.push_back(t);
        }
    }
    if (!all) return false;
    g_batch_reads.swap(rest);
    b.setup_serial = 0;                          // the same setup words mean the new contents from now on
    ++ordered_strip::pre_settled;
    return true;
}

std::vector<std::uint32_t> g_slot_read(kClutSlots);      // the palette slots that the open batch reads: g_slot_serial
std::uint32_t g_slot_serial = 0;

// Before the list goes out: which palettes does the open batch still need?
void settle_rest() {
    ++g_slot_serial;
    Batch &b = g_batch;
    const std::uint32_t setups = static_cast<std::uint32_t>(b.setups.size() / kSetupWords);
    for (std::uint32_t i = 0; i < setups; ++i) {
        std::uint32_t *w = b.setups.data() + i * kSetupWords;
        if (!(w[0] & 2u) || (settle_setup(w) && !setup_mips(i))) continue;
        g_slot_read[w[22] % kClutSlots] = g_slot_serial;
    }
}

// The blocks of 256 bytes that an upload writes or a palette load reads. True when it writes them whole.
bool blocks_of(const PreOp &op, std::vector<std::uint16_t> &out) {
    const std::uint32_t *r = op.rec;
    std::uint32_t psm = r[2], bp = r[0], bw = r[1], x0 = op.x0, y0 = op.y0, x1 = op.x1, y1 = op.y1;
    if (op.clut) {
        psm = r[3], bp = r[2], bw = r[4] ? r[7] : 1;
        x0 = r[4] ? r[8] * 16 : 0, y0 = r[4] ? r[9] : 0;
        x1 = r[4] ? x0 + 255 : r[6] ? 15 : 7, y1 = r[4] ? y0 : r[6] ? 15 : 1;
    }
    std::uint32_t f[5];
    fmt_words(psm, bp, bw, f);
    out.clear();
    bool whole = !op.clut && psm != PSMCT24 && psm != PSMZ24 && psm != PSMT8H && psm != PSMT4HL && psm != PSMT4HH;
    for_cells(f, x0, y0, x1, y1, [&](std::uint32_t b, std::uint32_t cx0, std::uint32_t cy0, std::uint32_t cx1, std::uint32_t cy1) {
        out.push_back(static_cast<std::uint16_t>(b));
        whole = whole && cx0 >= x0 && cy0 >= y0 && cx1 <= x1 && cy1 <= y1;
    });
    return whole && !r[6] && r[7] == op.image_pixels && r[7] % r[5] == 0;
}

struct GatherBlock {
    std::uint32_t serial = 0, writes = 0, reads = 0, writer = 0;    // step + 1 of the last write and read, and whose write it was
    bool alone = false;
};

// False: the list stays as it was.
bool gather_pre() {
    if (g_pre.size() < 2) return false;
    for (const PreOp &op : g_pre)
        if (!op.clut && upload_may_wrap(op)) return false;
    static std::vector<GatherBlock> cells(16384);
    static std::uint32_t serial = 0;
    static std::vector<std::uint16_t> blocks;
    static std::vector<PreOp> kept, sorted;
    // From the end: which uploads are written over before anything reads them?
    ++serial;
    kept.clear();
    const bool settles = settle_on();
    std::uint32_t next = ~0u, next_entries = 0;  // the palette load after this one: its place in `kept` and the entries it writes
    for (std::size_t i = g_pre.size(); i--;) {
        const PreOp &op = g_pre[i];
        const bool whole = blocks_of(op, blocks);
        if (op.clut) {
            const std::uint32_t entries = op.rec[10];
            const bool replaced = next != ~0u && ((entries - next_entries) & 511u) + (entries >> 16) <= next_entries >> 16;
            next_entries = entries;
            if (settles && replaced && g_slot_read[op.rec[1] % kClutSlots] != g_slot_serial) {
                kept[next].rec[0] = op.rec[0];   // the next load starts from what this one started from
                ++ordered_strip::pre_dead;
                continue;
            }
            next = static_cast<std::uint32_t>(kept.size());
            for (const std::uint16_t b : blocks) cells[b].serial = 0;
        } else {
            bool covered = true;
            for (const std::uint16_t b : blocks) covered &= cells[b].serial == serial;
            if (covered) {
                ++ordered_strip::pre_dead;
                continue;
            }
            if (whole)
                for (const std::uint16_t b : blocks) cells[b].serial = serial;
        }
        kept.push_back(op);
    }
    ++serial;
    std::uint32_t palette = 1, last = 1;     // uploads have even steps, palette loads odd ones
    for (std::size_t i = kept.size(); i--;) {
        PreOp &op = kept[i];
        blocks_of(op, blocks);
        std::uint32_t at = op.clut ? palette : 0;
        for (const std::uint16_t b : blocks) {
            GatherBlock &c = cells[b];
            if (c.serial != serial) c = {serial};
            if (c.writes) {
                if (op.clut) at = std::max(at, c.writes);
                else {
                    const PreOp &before = kept[c.writer];
                    const bool apart = (op.image && op.image == before.image) || (c.alone && !uploads_overlap(before, op));
                    at = std::max(at, c.writes - 1 + (apart ? 0u : 2u));
                }
            }
            if (!op.clut) at = std::max(at, c.reads);
        }
        for (const std::uint16_t b : blocks) {
            GatherBlock &c = cells[b];
            if (op.clut) c.reads = std::max(c.reads, at + 1);
            else {
                c.alone = c.writes != at + 1;
                c.writes = at + 1;
                c.writer = static_cast<std::uint32_t>(i);
            }
        }
        op.step = at;
        if (op.clut) palette = at;
        last = std::max(last, at);
    }
    static std::vector<std::uint32_t> place;     // counting sort: the steps in order, inside a step the order of the game
    place.assign(last + 2, 0);
    for (const PreOp &op : kept) ++place[op.step + 1];
    for (std::uint32_t at = 0; at <= last; ++at) place[at + 1] += place[at];
    sorted.resize(kept.size());
    for (std::size_t i = kept.size(); i--;) sorted[place[kept[i].step]++] = kept[i];
    ordered_strip::pre_ops += g_pre.size();
    g_pre.swap(sorted);
    return true;
}

void emit_pre() {
    const bool gathers = gather_on() && gather_pre();
""")
    code = once(code, """        while (j < g_pre.size() && g_pre[j].clut == clut) {
            bool overlap = false;
            if (!clut)
""", """        const bool squares_first = gathers && !clut && upload_in_squares(g_pre[i].rec);
        while (j < g_pre.size() && g_pre[j].clut == clut) {
            // one record that needs a thread per pixel would take the whole group with it
            bool overlap = gathers && (g_pre[j].step != g_pre[i].step || (!clut && upload_in_squares(g_pre[j].rec) != squares_first));
            if (!clut && !gathers)
""")
    code = once(code, """void emit_all() {
    emit_pre();
""", """void emit_all() {
    if (settle_on()) settle_rest();
    emit_pre();
""")
    code = once(code, "id_upload(op.rec, source ?", "id_upload(op.rec, n >= kCacheMinBytes && gather_on() ? content_id(bytes, n) : source ?")
    code = once(code, "bool id_upload(const std::uint32_t *rec, std::uint64_t content) {\n", """// A number for all `n` bytes, 32 at least.
std::uint64_t content_id(const std::uint8_t *p, std::size_t n) {
    std::uint64_t h[4] = {n, 1, 2, 3}, v[4];
    const auto mix = [&](const std::uint8_t *at) {
        std::memcpy(v, at, 32);
        for (int k = 0; k < 4; ++k) {
            h[k] = (h[k] ^ v[k]) * 0x9FB21C651E98DF25ull;
            h[k] ^= h[k] >> 32;
        }
    };
    for (std::size_t i = 0; i + 32 <= n; i += 32) mix(p + i);
    mix(p + n - 32);
    return mix64(mix64(h[0], h[1]), mix64(h[2], h[3])) | 1;
}

// Uploads that cover a part of a block, over the number the block had before them. All coordinates are pixels inside the block.
struct BlockPatches {
    struct Patch {
        std::uint64_t id = 0, shape = 0;
        std::uint32_t psm = 0;
        std::uint8_t x0 = 0, y0 = 0, x1 = 0, y1 = 0;
        bool whole_rows = false;
    };
    std::uint64_t base = 0, now = 0;
    std::uint32_t count = 0;
    Patch list[8];
};

std::vector<BlockPatches> g_patches(16384);

std::uint64_t patched_id(std::uint32_t block, std::uint64_t prev, const BlockPatches::Patch &add) {
    BlockPatches &p = g_patches[block];
    if (p.now != prev || p.count == 8) p.base = prev, p.count = 0;       // written in another way since, or too many
    std::uint32_t kept = 0;
    for (std::uint32_t i = 0; i < p.count; ++i) {
        const BlockPatches::Patch &o = p.list[i];
        const bool covered = o.psm == add.psm && (o.shape == add.shape ||
                             (add.whole_rows && add.x0 <= o.x0 && add.y0 <= o.y0 && o.x1 <= add.x1 && o.y1 <= add.y1));
        if (!covered) p.list[kept++] = o;
    }
    p.list[kept] = add;
    p.count = kept + 1;
    std::uint64_t h = p.base;
    for (std::uint32_t i = 0; i < p.count; ++i) h = mix64(h, p.list[i].id);
    return p.now = mix64(h, block) | 1;
}

// The number of the pixels x0..x1, y0..y1 of a block-sized cell, read in format `psm`. The block's own number says more than that.
std::uint64_t view_id(std::uint32_t block, bool &drawn, std::uint32_t psm, std::uint32_t x0, std::uint32_t y0, std::uint32_t x1, std::uint32_t y1) {
    const std::uint64_t all = block_id(block, drawn);
    const BlockPatches &p = g_patches[block];
    if (!p.count || p.now != all || !gather_on()) return all;
    std::uint64_t h = 0x71E3ull;
    for (std::uint32_t i = p.count; i--;) {                              // the newest first
        const BlockPatches::Patch &o = p.list[i];
        if (o.psm == psm) {
            if (o.x1 < x0 || x1 < o.x0 || o.y1 < y0 || y1 < o.y0) continue;
            h = mix64(h, o.id);
            if (o.whole_rows && o.x0 <= x0 && o.y0 <= y0 && x1 <= o.x1 && y1 <= o.y1) return mix64(h, block) | 1;
        } else h = mix64(h, o.id);
    }
    return mix64(mix64(h, p.base), block) | 1;
}

bool id_upload(const std::uint32_t *rec, std::uint64_t content) {
""")
    code = once(code, "    for (int k : {0, 1, 2, 3, 4, 5, 6, 7, 9}) chunk = mix64(chunk, rec[k]);\n",
                "    std::uint64_t shape = 0x5A9Eull;\n    for (int k : {0, 1, 2, 3, 4, 5, 6, 7, 9}) chunk = mix64(chunk, rec[k]), shape = mix64(shape, rec[k]);\n")
    code = once(code, "        const std::uint64_t next = (full ? mix64(chunk, b) : mix64(mix64(prev, chunk), b)) | 1;\n", """        std::uint64_t next = mix64(chunk, b) | 1;
        if (!full && !gather_on()) next = mix64(mix64(prev, chunk), b) | 1;
        else if (!full) {
            BlockPatches::Patch add;
            add.id = chunk;
            add.shape = mix64(shape, (std::uint64_t{cx0} << 32) | cy0);
            add.psm = psm;
            const std::uint32_t lx = std::max(x0, cx0), ly = std::max(y0, cy0), hx = std::min(x1, cx1), hy = std::min(y1, cy1);
            add.x0 = static_cast<std::uint8_t>(lx - cx0), add.y0 = static_cast<std::uint8_t>(ly - cy0);
            add.x1 = static_cast<std::uint8_t>(hx - cx0), add.y1 = static_cast<std::uint8_t>(hy - cy0);
            add.whole_rows = ly >= full0 && hy < full_end;
            next = patched_id(b, prev, add);
        }
""")
    code = once(code, "for_cells(f, 0, 0, (1u << tw) - 1, (1u << th) - 1, [&](std::uint32_t b, std::uint32_t, std::uint32_t, std::uint32_t, std::uint32_t) {\n        h = mix64(h, block_id(b, drawn));",
                """const std::uint32_t tx = (1u << tw) - 1, ty = (1u << th) - 1;
    for_cells(f, 0, 0, tx, ty, [&](std::uint32_t b, std::uint32_t cx0, std::uint32_t cy0, std::uint32_t cx1, std::uint32_t cy1) {
        h = mix64(h, view_id(b, drawn, w[14], 0, 0, std::min(tx, cx1) - cx0, std::min(ty, cy1) - cy0));""")
    code = once(code, "    key[7] = w[0] & 32768u;  // AEM\n", "    key[7] = w[0] & 32768u;  // AEM\n    if (gather_on()) key[5] = 0;             // CSA: palette_id() looks at the entries it stands for\n")
    code = once(code, "void id_clut(const std::uint32_t *rec) {\n", """void id_clut_groups(const std::uint32_t *rec) {
    const std::uint32_t cbp = rec[2], cpsm = rec[3], csm = rec[4], csa = rec[5], groups = rec[6] ? 16u : 1u;
    std::uint32_t f[5];
    fmt_words(cpsm, cbp, csm ? rec[7] : 1u, f);
    std::array<std::uint64_t, 32> next = g_id.slot[rec[0] % kClutSlots];
    for (std::uint32_t g = 0; g < groups; ++g) {        // 16 colours each: a row of 16 pixels, or two of 8 as clut_read (gs.wgsl) finds them
        const std::uint32_t x0 = csm ? (rec[8] + g) * 16 : (g & 1u) * 8, y0 = csm ? rec[9] : (g >> 1) * 2;
        const std::uint32_t x1 = x0 + (csm ? 15 : 7), y1 = y0 + (csm ? 0 : 1);
        std::uint64_t h = mix64(mix64(mix64(0xC1u, cpsm), cbp), (std::uint64_t{csm} << 40) | (std::uint64_t{x0} << 20) | y0);
        for_cells(f, x0, y0, x1, y1, [&](std::uint32_t b, std::uint32_t cx0, std::uint32_t cy0, std::uint32_t cx1, std::uint32_t cy1) {
            bool drawn = false;
            h = mix64(h, view_id(b, drawn, cpsm, std::max(x0, cx0) - cx0, std::max(y0, cy0) - cy0, std::min(x1, cx1) - cx0, std::min(y1, cy1) - cy0));
        });
        next[csm ? (csa + g) & 31u : groups == 16 ? g : csa & 15u] = h | 1;
    }
    g_id.slot[rec[1] % kClutSlots] = next;
}

void id_clut(const std::uint32_t *rec) {
    if (gather_on()) return id_clut_groups(rec);
""")
    code = once(code, "std::uint64_t mix64(std::uint64_t a, std::uint64_t b) {\n", "bool gather_on();\n\nstd::uint64_t mix64(std::uint64_t a, std::uint64_t b) {\n")
    code = once(code, "bool batch_conflict(const Range &r, bool clut) {\n", "bool settle(const Range &r);\n\nbool batch_conflict(const Range &r, bool clut) {\n")
    code = once(code, "            if (t.overlaps(r.lo, r.hi)) return true;\n    return false;\n", "            if (t.overlaps(r.lo, r.hi)) return !settle(r);\n    return false;\n")
    code = once(code, "            b.setups.insert(b.setups.end(), setup, setup + kSetupWords);\n",
                "            b.setups.insert(b.setups.end(), setup, setup + kSetupWords);\n            g_setup_reads.resize(setup_index);\n            g_setup_reads.push_back(tex);\n")
    code = once(code, "void plan_decodes(std::uint32_t prims) {\n", """std::vector<Range> g_setup_reads;         // what every setup of the open batch may read
std::vector<std::uint32_t> g_held;       // kept textures that the open batch reads already (settle_setup)
bool g_dec_want = false;                 // the open batch missed one and had to go out for it
bool missed_before(std::uint64_t hash) {
    static std::array<std::uint64_t, 4096> seen{};
    std::uint64_t &at = seen[hash & 4095u];
    if (at == hash) return true;
    at = hash;
    return false;
}

void plan_decodes(std::uint32_t prims) {
    const bool want = g_dec_want;
    g_dec_want = false;
    const std::uint64_t held_batch = g_dec_batch + 1;
    for (const std::uint32_t k : g_held)
        if (k < g_kept.size()) g_kept[k].batch = held_batch;
    g_held.clear();
""")
    code = once(code, """                if (!big) continue;
                if (!worth()) {
                    ++g_dec_count.in_place;
                    continue;
                }
                std::uint32_t offset;
""", """                const bool wanted = want && words <= 1u << 18 && missed_before(kept_hash(key, pal, ident));
                if (!big && !wanted) continue;
                if (!wanted && !worth()) {
                    ++g_dec_count.in_place;
                    continue;
                }
                std::uint32_t offset;
""")
    code = once(code, "        i = j;\n    }\n    g_pre.clear();\n", "        i = j;\n        ++ordered_strip::pre_commands;\n    }\n    if (!gathers) ordered_strip::pre_ops += g_pre.size();\n    g_pre.clear();\n")
    return once(code, "                if (squares) g_commands.push_back({kUpload,", "                ++ordered_strip::pre_commands;\n                if (squares) g_commands.push_back({kUpload,")
