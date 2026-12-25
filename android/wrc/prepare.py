"""Prepare a fresh, pinned backend with this game's patches for the console. The desktop window has no part in it."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
BACKEND = "157e1781de61c1b338986a8f6350024838c048f1"
CHD = "93d8c239ff0d4e8d7722985992649fce12d2463b"
PINS = {        # file: address, SHA-256, folder inside
    "backend.zip": (f"https://codeload.github.com/exoteric33/ps2-native-recomp/zip/{BACKEND}",
                    "4548f2b3354bb7cd10a42e93b1769ac4d21f69a1f22037f41a8b12a3c146dc4e", f"ps2-native-recomp-{BACKEND}"),
    "libchdr.tar.gz": (f"https://codeload.github.com/rtissera/libchdr/tar.gz/{CHD}",
                       "f38fb1b3e907c8927271a57ad6e3c02347eaa2d5803f910880b4b3c3021b3657", f"libchdr-{CHD}"),
}
CONSOLE = ["pad-pressure", "v0.0.5-gs-upload-cache-overlap", "gs-field-snapshot", "gif-path3", "iop-loader-stack", "iop-module-names",
           "iop-thread-start", "track-runtime", "vu1-setup-drain", "z-card-write", "z-sound-headroom",
           "z-zzzzzzzzzzzzzzz-stereo-bus", "z-zzzzzzzzzzzzzzzz-vu0-returns", "z-zzzzzzzzzzzzzzzzzzzzzzzz-vif-linear",
           "z-zzzzzzzzzzzzzzzzzzzzzzzzz-bus-state"]
# Left out on purpose: clut-history and clut-prefix (the shared renderer has its own way to load palettes, same result) and
# everything that only matters above 1x. The shadow's tolerance is in pictures() and early_shadow().


def replace(path, before, after):
    source = path.read_text()
    if source.count(before) != 1:
        raise ValueError(f"Unexpected {path}: {before}")
    path.write_text(source.replace(before, after))


def apply(tree, name):
    """Apply one of the desktop's patches, or a patch of this folder. The sources have Unix line ends here."""
    path = Path(__file__).parent / name if name.endswith(".patch") else ROOT / "patches" / f"ps2-native-recomp-{name}.patch"
    text = path.read_bytes().replace(b"\r\n", b"\n")
    subprocess.run(["git", "apply", "--no-index", "-"], cwd=tree, input=text, check=True,
                   env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tree.parent)})


def known_modules_first(path):
    """Look for the code at an address without comparing megabytes. One window of this game has 838,250 check words, and three
    functions that have no translation send the search past it nine times per field.

    A module in use has been checked just above: do not compare all of its words again only to skip it. Any other module is
    not in place as long as the word that differed last time still differs. The answers stay the same."""
    replace(path, """\
            if (m.fixed_base && pc - m.fixed_base < m.size && loaded_at(m, m.fixed_base)) {
                if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;
""", """\
            if (m.fixed_base && pc - m.fixed_base < m.size) {
                if (std::any_of(g_instances.begin(), g_instances.end(), [&](const Instance &i) { return i.module == &m; })) continue;
                if (differs(k)) continue;
""")
    replace(path, "// The word a call checks turns with each call,", """\
// Same answer as !loaded_at() for a module with a fixed base, but the word that differed last time comes first.
std::vector<std::uint32_t> g_differed;
bool differs(std::size_t index) {
    const ModuleInfo &m = g_modules[index];
    if (g_differed.size() < g_modules.size()) g_differed.resize(g_modules.size());
    std::uint32_t &last = g_differed[index];
    const auto other = [&](std::uint32_t k) { return ld32(m.fixed_base + m.checks[2 * k]) != m.checks[2 * k + 1]; };
    if (last < m.check_count && other(last)) return true;
    for (std::uint32_t k = 0; k < m.check_count; ++k)
        if (other(k)) return last = k, true;
    return false;
}

// The word a call checks turns with each call,""")


def prepare(work, cache):
    cache.mkdir(parents=True, exist_ok=True)

    def fetch(name):
        url, digest, folder = PINS[name]
        source = cache / name
        if not source.exists():
            subprocess.run(["curl", "-fsSL", "--retry", "3", url, "-o", source], check=True)
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected checksum: {source}")
        return folder, source

    folder, source = fetch("libchdr.tar.gz")
    with tarfile.open(source) as t:
        t.extractall(work, filter="data")
    (work / folder).rename(work / "libchdr")
    folder, source = fetch("backend.zip")
    with zipfile.ZipFile(source) as z:
        z.extractall(work)
    engine = work / folder
    for path in [engine / "CMakeLists.txt", *engine.glob("runtime/**/*")]:
        if path.suffix in (".cpp", ".hpp", ".inc", ".txt") and path.is_file():
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    for name in CONSOLE:
        apply(engine, name)

    # NDK r27c's libc++ lacks atomic_ref. Preserve both relaxed loads.
    src = engine / "runtime/src"
    # The Linux pad check links the software renderer without WebGPU.
    for token in ('#include "gs/gpu/hwdraw.hpp"', '    gs::gpu::hw::read_switches();'):
        replace(src / "system.cpp", token, f"#ifdef PS2_GPU\n{token}\n#endif")
    for field in ("g_cpu.pc", "g_cpu.r[31].w[0]"):
        replace(src / "kernel.cpp", f"std::atomic_ref<std::uint32_t>({field}).load(std::memory_order_relaxed)",
                f"__atomic_load_n(&{field}, __ATOMIC_RELAXED)")
    # Android has no host compiler. Allow an offline build to visit new EE entries.
    replace(src / "dispatch.cpp", "        record_miss(pc);\n        char reason[64];", """\
        if (pc >= 0x10000u && pc < 0x02000000u && !(pc & 3u))
            [[clang::musttail]] return interpret(c, 0u, depth);
        record_miss(pc);
        char reason[64];""")
    known_modules_first(src / "dispatch.cpp")
    for kind, op in (("New", "flush"), ("Dynamic", "sync")):
        line = f'if (kind == ps2::vu::kQ{kind}) qread = "fl.{op}_q(r); ";'
        replace(engine / "recomp/vurecomp_gen.cpp", line, line.replace("qread =", "qread +="))
    # Keep build-machine paths out of both packages.
    cmake = engine / "CMakeLists.txt"
    replace(cmake, 'set_property(SOURCE runtime/src/live_build.cpp APPEND PROPERTY COMPILE_DEFINITIONS "PS2_LIVE_DEFAULT_CXX=\\"${CMAKE_CXX_COMPILER}\\"")',
            'set_property(SOURCE runtime/src/live_build.cpp APPEND PROPERTY COMPILE_DEFINITIONS "PS2_LIVE_DEFAULT_CXX=\\"\\"")')
    gpu = src / "gs/gpu"
    replace(gpu / "gpu.hpp", "Win32, Metal }", "Win32, Metal, Android }")
    replace(gpu / "gpu.hpp", "bool attach_surface(", "void drop_android_surface();\nbool attach_surface(")
    replace(gpu / "gpu.cpp", "bool attach_surface(const SurfaceTarget &target) {", """\
void drop_android_surface() {
    if (!g_surface) return;
    post::drain();
    wgpuSurfaceUnconfigure(g_surface);
    wgpuSurfaceRelease(g_surface);
    g_surface = nullptr;
    if (g_blit_group) wgpuBindGroupRelease(g_blit_group);
    if (g_blit_params) wgpuBufferRelease(g_blit_params);
    if (g_blit) wgpuRenderPipelineRelease(g_blit);
    if (g_blit_layout) wgpuBindGroupLayoutRelease(g_blit_layout);
    g_blit_group = nullptr;
    g_blit_params = nullptr;
    g_blit = nullptr;
    g_blit_layout = nullptr;
}

bool attach_surface(const SurfaceTarget &target) {""")
    replace(gpu / "gpu.cpp", "    sd.nextInChain = &canvas.chain;", """\
    sd.nextInChain = &canvas.chain;
#elif defined(__ANDROID__)
    if (target.kind != SurfaceTarget::Android || !target.surface) return false;
    WGPUSurfaceSourceAndroidNativeWindow window = WGPU_SURFACE_SOURCE_ANDROID_NATIVE_WINDOW_INIT;
    window.window = target.surface;
    sd.nextInChain = &window.chain;""")
    # Tests only: the emulator's Vulkan does not call itself conformant, and wgpu leaves such a chip out.
    replace(gpu / "gpu.cpp", "    extras.backends = backends;\n", """\
    extras.backends = backends;
    if (std::getenv("PS2_GPU_ANY")) {
        extras.flags = WGPUInstanceFlag_AllowUnderlyingNoncompliantAdapter;
        wgpuSetLogCallback([](WGPULogLevel, WGPUStringView text, void *) { std::fprintf(stderr, "[wgpu] %.*s\\n", int(text.length), text.data); }, nullptr);
        wgpuSetLogLevel(WGPULogLevel_Info);
    }
""")
    replace(gpu / "gpu.cpp", "    WGPUDeviceDescriptor dd = WGPU_DEVICE_DESCRIPTOR_INIT;\n", """\
    if (std::getenv("PS2_GPU_ANY")) limits = supported, limits.nextInChain = nullptr;
    WGPUDeviceDescriptor dd = WGPU_DEVICE_DESCRIPTOR_INIT;
""")
    # Last, because they were made against the tree as it is here.
    for name in ("vector-results.patch", "in-place.patch"):
        apply(engine, name)
    engine.rename(work / "engine")


def pictures(runtime):
    """This game's picture fixes, for a runtime that has the shared renderer."""
    # shadow-receiver-depth.patch: the car's shadow can land one depth unit behind the road.
    # light-receiver-depth.patch: so can the two passes after the headlamps' light, which clear the alpha and add the light's texture.
    replace(runtime / "src/gs/gpu/gs.wgsl", """            if ((ztst == 2u && z < old) || (ztst == 3u && z <= old)) {
                return false;
            }
""", """            if ((ztst == 2u && z < old) || (ztst == 3u && z <= old)) {
                let shadow_tie = SCALE == 1u && ztst == 2u && old - z == 1u &&
                    s.fpsm == 0u && s.zpsm == 0x30u && s.fbmsk == 0x7F000000u &&
                    has(s, F_TME) && has(s, F_ABE) && mode(s, 12u, 8u) == 0x46u &&
                    s.tpsm == 0u && s.tbp != s.fbp && s.tw == s.th && (s.tw == 7u || s.tw == 8u);
                let light_tie = SCALE == 1u && ztst == 2u && old - z == 1u && s.fpsm == 0u && s.zpsm == 0x30u &&
                    ((s.fbmsk == 0x80FFFFFFu && !has(s, F_TME) && !has(s, F_ABE)) ||
                     (s.fbmsk == 0x7F000000u && has(s, F_TME) && has(s, F_ABE) && mode(s, 12u, 8u) == 0x68u));
                if (!shadow_tie && !light_tie) { return false; }
            }
""")


def early_shadow(code):
    """The same tolerances in the renderer's fast depth test, which reads the packed setup record."""
    before = """    let ztst = (data[setup_at + 7u] >> 8u) & 3u;
    if (ztst == 1u) { return true; }
    let z = min(zin, pix_zl.mask);
    let old = %s & pix_zl.mask;
    return z > old || (ztst == 2u && z == old);
"""
    for read in ("load_at(pix_zl, k)", "old_depth(k)"):
        text = before % read
        if text not in code:
            raise ValueError("Review the fast depth test")
        code = code.replace(text, text.replace("    return z > old || (ztst == 2u && z == old);\n", """\
    if (z > old || (ztst == 2u && z == old)) { return true; }
    if (ztst != 2u || old - z != 1u || data[setup_at + 3u] != 0u || data[setup_at + 6u] != 0x30u) { return false; }
    let kind = data[setup_at] & (F_TME | F_ABE);
    if (data[setup_at + 4u] == 0x80FFFFFFu) { return kind == 0u; }
    if (data[setup_at + 4u] != 0x7F000000u || kind != (F_TME | F_ABE)) { return false; }
    let blend = (data[setup_at + 7u] >> 12u) & 255u;
    if (blend == 0x68u) { return true; }
    let size = data[setup_at + 15u];
    return blend == 0x46u && data[setup_at + 14u] == 0u &&
           data[setup_at + 12u] != data[setup_at + 1u] && (size == 0x707u || size == 0x808u);
"""))
    return code


def materials(code):
    """Let the fast shader take what this game draws most. Before, it took 40 % of the primitives of a stage; now 99 %."""
    def every(before, after, count=None):
        nonlocal code
        if not (code.count(before) == count if count else before in code):
            raise ValueError(f"Review the fast shader: {before[:60]}")
        code = code.replace(before, after)

    # A test that never passes and keeps depth and alpha (NEVER, RGB_ONLY) is how the game draws colour alone.
    every("""        let alpha_ok = u32(a) > s.aref || (mode(s,0u,3u) == 5u && u32(a) == s.aref);
        if (!alpha_ok) {
            if (mode(s,4u,2u) == 0u) { return; }
            write_z = false;
        }
""", """        let test = mode(s,0u,3u);
        let alpha_ok = (test >= 5u && u32(a) > s.aref) || (test == 5u && u32(a) == s.aref) || (test == 7u && u32(a) < s.aref);
        if (!alpha_ok) {
            let fail = mode(s,4u,2u);
            if (fail == 0u) { return; }
            write_z = false;
            write_alpha = fail != 3u;
        }
""")
    every("    let write_fb = true;\n    let write_alpha = true;\n", "    let write_fb = true;\n    var write_alpha = true;\n")
    every("((f&64u) && ((alpha!=5 && alpha!=6) || (m&32u)))",
          "((f&64u) && ((alpha!=0 && alpha!=5 && alpha!=6 && alpha!=7) || (m&48u)==32u))", 1)
    # The fast shader has no lines. A few of them would keep all the triangles around them out: give them a batch of their own.
    every("    if (b.key != ~0ull && b.key != key) {\n",
          "    if (b.key != ~0ull && (b.key != key || (ordered_strip::lean() && !b.prims.empty() && b.ordered_shapes != ((rec[1]&kKindMask)<=1)))) {\n", 1)
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    prepare(args.work, args.cache)
