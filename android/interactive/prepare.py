"""Prepare the ordered 1x renderer in a disposable copy of a Android runtime."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ordered_shader
import pilot_ordered
from profile_frontend import once


# The private link accepts only previously checked translations. These are hashes,
# not download addresses. An updated recording requires new differential tests.
TRANSLATIONS = {
    "RD2": {
        "libps2game.a": "207ca56629491a00748f4bdbdd843786d3a48c0aba4e1f6cf0a660614ceeaabd",
        "leaf.o": "e41db72411cd8e45a3db39315afd753abc77f6b3a9efdb65d3394c7b7e5ba768",
        "arm64-v8a-toca2-vu.a": "4b9158d4a379756dd772a2a36ba4dd3df4930e4aa73e1c8160f0875d04e1df01",
    },
    "RDH": {
        "libps2game.a": "3d7b12a914a4c98fddbdd1b40b745c469117be4ba8e53298d43ccaee04f76787",
        "arm64-v8a-toca3-vu-joint.a": "93290fb55de7ae9d9dd010faff214c629151f8d842d4af61f33571dde771ce67",
    },
    # WRC: Rally Evolved keeps the list of its private inputs beside them (manifest.json), one folder per processor.
    "WRC": {},
}


def wrc():
    spec = importlib.util.spec_from_file_location("wrc_prepare", HERE.parent / "wrc/prepare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frame_drop(gs):
    """Ask frame_drop.hpp before each draw and each picture (see there)."""
    context = "ctx[(((%s).prmodecont & 1u ? (%s).prim : (%s).prmode) >> 9) & 1u].frame"
    skip = lambda state: f"!frame_drop::skip({state}.{context.replace('%s', state)})"
    gs = once(gs, "            if (gpu_on()) gpu::draw(s, vertices, needed);",
              f"            if (gpu_on() && {skip('s')}) gpu::draw(s, vertices, needed);")
    gs = once(gs, "                    gpu::ordered_draw(g_state,mesh,indices,n);",
              f"                    if ({skip('g_state')}) gpu::ordered_draw(g_state,mesh,indices,n);")
    gs = once(gs, "            on_present(regs);\n",
              "            if (frame_drop::present(h.arg0, regs.dispfb[regs.pmode & 1u ? 0 : 1],\n"
              "                                    g_posted_presents - g_presented.load())) on_present(regs);\n")
    # How far the game may run ahead of the drawing (frame_drop::ahead).
    gs = once(gs, "g_posted_presents - done > 2;", "g_posted_presents - done > frame_drop::ahead;")
    # "blind N" for the software renderer, which has no drawing thread to ask.
    gs = once(gs, "            if (cpu_raster()) raster::draw(s, vertices, needed);",
              "            if (cpu_raster() && !(frame_drop::blind && ps2::frames_run() < frame_drop::blind)) "
              "raster::draw(s, vertices, needed);")
    # The drawing thread reads the guest's count now.
    gs = once(gs, "std::uint32_t g_posted_presents = 0;", "std::atomic<std::uint32_t> g_posted_presents{0};")
    return '#include "frame_drop.hpp"\n' + gs


def prepare(work, archive, translations):
    dest = work / "ordered"
    runtime = dest / "runtime"
    shutil.copytree(work / "engine/runtime", runtime)
    base = runtime / "src/gs"
    shader = base / "gpu/gs.wgsl"
    shader.write_text(shader.read_text())
    patches = ["renderer.patch"]
    if translations:
        files = TRANSLATIONS[archive] or json.loads((translations / "manifest.json").read_text())
        for name, digest in files.items():
            path = dest / name
            shutil.copyfile(translations / name, path)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(f"Unverified {archive} translation: {name}")
        if archive != "WRC":
            patches.append("vector-2.patch" if archive == "RD2" else "vector-3.patch")
    for patch in patches:
        subprocess.run(["git", "apply", "--no-index", HERE / patch], cwd=runtime,
                       env={**os.environ, "GIT_CEILING_DIRECTORIES": str(dest)}, check=True)
    if archive == "WRC":
        wrc().pictures(runtime)

    # Share the tested transformations, without replay entry points or trace files.
    gs = (base / "gs.cpp").read_text()
    anchor = ("void write_packed_run(const std::uint8_t *data, std::uint32_t count, "
              "std::uint64_t regs, std::uint32_t nreg, std::uint32_t reg) {")
    decl = "namespace gpu { void ordered_draw(const State&,const Vertex*,const std::uint8_t*,unsigned); }\n"
    gs = once(gs, anchor, decl + anchor + pilot_ordered.PACKED)
    gs = frame_drop(pilot_ordered.INCLUDE + gs)
    (dest / "gs.cpp").write_text(gs)
    wgsl = shader.read_text()
    gpu = (base / "gpu/gpu.cpp").read_text()
    anchor = '    if ((++seen % 4096u)==1u) std::fprintf(stderr,"[mobile32]'
    marker = "    ++rig_mobile_batches;"
    gpu = once(gpu, anchor, marker + "\n" + anchor)
    gpu = ordered_shader.specialize(pilot_ordered.gpu(gpu), wgsl)
    gpu = once(gpu, marker, "")
    if archive == "WRC":
        gpu = wrc().materials(wrc().early_shadow(gpu))
    gpu = once(gpu, "extern const char kGsShader[];", 'extern const char kGsShader[]=R"GSW(' + wgsl + ')GSW";')
    (dest / "gpu.cpp").write_text(pilot_ordered.upload_trial(gpu))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("archive", choices=TRANSLATIONS)
    parser.add_argument("--translations", type=Path)
    args = parser.parse_args()
    prepare(args.work.resolve(), args.archive, args.translations)
