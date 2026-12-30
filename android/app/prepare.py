"""Prepare a fresh copy of the pinned backend for the shared Android app. No game data and no translation here."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tarfile
import zipfile

# The same versions as in the desktop projects (scripts/WindowsPreviewSources.psd1 of the TOCA repositories).
PINS = {
    "Backend": ("ps2-native-recomp-157e1781de61c1b338986a8f6350024838c048f1",
                "https://codeload.github.com/exoteric33/ps2-native-recomp/zip/157e1781de61c1b338986a8f6350024838c048f1",
                "4548f2b3354bb7cd10a42e93b1769ac4d21f69a1f22037f41a8b12a3c146dc4e"),
    "Chd": ("libchdr-93d8c239ff0d4e8d7722985992649fce12d2463b",
            "https://codeload.github.com/rtissera/libchdr/tar.gz/93d8c239ff0d4e8d7722985992649fce12d2463b",
            "f38fb1b3e907c8927271a57ad6e3c02347eaa2d5803f910880b4b3c3021b3657"),
}


def replace(path, before, after):
    source = path.read_text()
    if source.count(before) != 1:
        raise ValueError(f"Unexpected {path}: {before}")
    path.write_text(source.replace(before, after))


def prepare(work, cache, repo, patches):
    cache.mkdir(parents=True, exist_ok=True)

    def fetch(entry, name):
        folder, url, digest = PINS[entry]
        source = cache / name
        if not source.exists():
            subprocess.run(["curl", "-fsSL", "--retry", "3", url, "-o", source], check=True)
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected checksum: {source}")
        return folder, source

    folder, source = fetch("Chd", "libchdr.tar.gz")
    with tarfile.open(source) as t:
        t.extractall(work, filter="data")
    (work / folder).rename(work / "libchdr")
    folder, source = fetch("Backend", "backend.zip")
    with zipfile.ZipFile(source) as z:
        z.extractall(work)
    engine = work / folder
    for path in [engine / "CMakeLists.txt", *engine.glob("runtime/**/*")]:
        if path.suffix in (".cpp", ".hpp", ".inc", ".txt") and path.is_file():
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    for name in patches:
        patch = next(p for p in (repo / "patches" / f"ps2-native-recomp-{name}.patch", repo / "patches" / f"{name}.patch",
                                      Path(__file__).resolve().parent / f"{name}.patch") if p.is_file())      # last: one that the game's repository does not have yet
        subprocess.run(["git", "apply", "--no-index", patch], cwd=engine, check=True,
                       env={**os.environ, "GIT_CEILING_DIRECTORIES": str(work)})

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
        if (pc >= 0x10000u && pc < 0x02000000u && !(pc & 3u)) {
            ++ps2_ee_interpreted;
            [[clang::musttail]] return interpret(c, 0u, depth);
        }
        record_miss(pc);
        char reason[64];""")
    # Asked before the app is paused or closed (save_first.hpp).
    sio2 = src / "iop/sio2.cpp"
    sio2.write_text(sio2.read_text() + "\nnamespace ps2 { bool memory_card_unsaved() { return iop::sio2::g_card.present && iop::sio2::g_card.dirty; } }\n")
    # Counted for the test report (report.hpp).
    dispatch = src / "dispatch.cpp"
    dispatch.write_text('#include <cstdint>\nextern "C" { std::uint64_t ps2_ee_interpreted = 0; }\n' + dispatch.read_text())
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
    # A driver that gives up would otherwise leave no word in the test report.
    line = "    dd.uncapturedErrorCallbackInfo.callback = on_error;\n"
    replace(gpu / "gpu.cpp", line, line + """\
    dd.deviceLostCallbackInfo.mode = WGPUCallbackMode_AllowSpontaneous;
    dd.deviceLostCallbackInfo.callback = [](WGPUDevice const *, WGPUDeviceLostReason why, WGPUStringView text, void *, void *) {
        std::fprintf(stderr, "[gpu] error: device lost, reason %d: %.*s\\n", int(why), int(text.length == WGPU_STRLEN ? 0 : text.length), text.data);
    };
""")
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
    engine.rename(work / "engine")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("repo", type=Path, help="the game's repository, for its patches")
    parser.add_argument("patches", nargs="*", help="ps2-native-recomp-NAME.patch or NAME.patch, in this order")
    args = parser.parse_args()
    prepare(args.work, args.cache, args.repo, args.patches)
