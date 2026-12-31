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
# A further boot program of the same game comes as libps2game-NAME.a (programs.hpp in the game's repository).
TRANSLATIONS = {
    "RD2": {
        "libps2game.a": "207ca56629491a00748f4bdbdd843786d3a48c0aba4e1f6cf0a660614ceeaabd",
        "libps2game-usa.a": "ec6f6c346a2d443bb5a9c409ce41525b9d44d2d47a757e056bed3a00847bd6ba",
        "leaf.o": "641a74dd7e983915b39c463f93c1ad3f0abd4d0f9e7ffd0f703187347b15d6f1",
        "arm64-v8a-toca2-vu.a": "47480347a15c9a2ec590787cc56fe1885e411e8d6f8b15e8a97a08b7c735af19",
    },
    "RDH": {
        "libps2game.a": "3d7b12a914a4c98fddbdd1b40b745c469117be4ba8e53298d43ccaee04f76787",
        "arm64-v8a-toca3-vu-joint.a": "d1944f7fe32008c511f185b3c162d890c2941c57c09873a6717488b3adfd93db",
    },
    # WRC: Rally Evolved and the games of ../games keep the list of their private inputs beside them (manifest.json), one folder per
    # processor.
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


def picture_skip(runtime, gs):
    """Let the vector thread leave out the programs of a picture that will not be drawn (picture_skip.hpp)."""
    src = runtime / "src"

    def change(name, *pairs):
        text = (src / name).read_text()
        for before, after in pairs:
            text = once(text, before, after)
        (src / name).write_text(text)
    change("gs/queue.hpp", ("kDownloadTrip, kIdle }", "kDownloadTrip, kIdle, kPicture }"))
    change("gs/gif.cpp",
           ("void out(int path, const std::uint8_t *data, std::uint32_t qwc) {\n    if (!qwc) return;\n",
            "void out(int path, const std::uint8_t *data, std::uint32_t qwc) {\n    if (!qwc) return;\n"
            "    if (gs::queue::role() == gs::queue::Role::Vu) picture_skip::scan(path, data, qwc);\n"),
           ("namespace ps2::gif {\n\nnamespace {\n", '#include "picture_skip.hpp"\nnamespace ps2::gif {\n\nnamespace {\n'),
           ("void transfer(int path, const std::uint8_t *data, std::uint32_t qwc) {\n",
            "void transfer(int path, const std::uint8_t *data, std::uint32_t qwc) {\n"
            "    if (path & kTripFlag) picture_skip::ticket();\n"
            "    else if (path == 3) picture_skip::message(gs::queue::kGif, 3, qwc, data, std::size_t(qwc) * 16);\n"),
           ("void vif1_idle() {\n", "void vif1_idle() {\n    picture_skip::message(gs::queue::kPath3Idle, 0, 0, nullptr, 0);\n"))
    change("vif.cpp",
           ("void run_vu(int unit, std::uint32_t address, const Ctx &c) {", "void run_vu(int unit, std::uint32_t address, const Ctx &c, bool resumes = false) {"),
           ("        if (!c.dry) count_up(g_vu_starts);\n",
            "        if (!c.dry && c.vu_thread && picture_skip::program(resumes)) return;\n        if (!c.dry) count_up(g_vu_starts);\n"),
           ("c.dry ? 0u : vu::tpc(unit), c); break;", "c.dry ? 0u : vu::tpc(unit), c, true); break;"),
           ("void transfer_words(int unit, const std::uint32_t *words, std::uint32_t count) {\n",
            "// For picture_skip.hpp, on the vector thread.\n"
            "struct Kept {\n    Unit unit;\n    Vu0Regs regs;\n    std::uint8_t code[sizeof g_vu1_code], mem[sizeof g_vu1_mem];\n};\n"
            "Unit g_noted;\nKept g_kept[2];\n"
            "bool at_rest() { return g_vu_side.pending.empty() && !g_vu_side.stalled; }\n"
            "void note_registers() { g_noted = g_vu_side; }\n"
            "void keep(int slot) {\n    Kept &k = g_kept[slot];\n    k.unit = g_noted;\n    k.unit.vu_pending = false;\n    k.regs = vu::regs(1);\n"
            "    std::memcpy(k.code, g_vu1_code, sizeof k.code);\n    std::memcpy(k.mem, g_vu1_mem, sizeof k.mem);\n}\n"
            "bool restore(int slot) {\n    flush_vu(1);\n    if (!at_rest()) return false;\n    const Kept &k = g_kept[slot];\n    g_vu_side = k.unit;\n    vu::regs(1) = k.regs;\n"
            "    std::memcpy(g_vu1_mem, k.mem, sizeof k.mem);\n    if (std::memcmp(g_vu1_code, k.code, sizeof k.code)) {\n"
            "        std::memcpy(g_vu1_code, k.code, sizeof k.code);\n        vu::code_changed(1);\n    }\n    return true;\n}\n\n"
            "void transfer_words(int unit, const std::uint32_t *words, std::uint32_t count) {\n"
            "    if (unit == 1 && (count & kTicketWords)) picture_skip::ticket();\n"
            "    else if (unit == 1) picture_skip::message(gs::queue::kVif1, count, 0, words, std::size_t(count) * 4);\n"),
           ("        if (changed) vu::code_changed(unit);\n",
            "        if (changed) vu::code_changed(unit);\n        if (changed && unit == 1) picture_skip::uploaded();\n"),
           ("void write(int unit, std::uint32_t reg, std::uint32_t value) {\n",
            "void write(int unit, std::uint32_t reg, std::uint32_t value) {\n"
            "    if (unit == 1) picture_skip::message(gs::queue::kVif1Write, reg, value, nullptr, 0);\n"),
           ('#include "vif.hpp"\n', '#include "vif.hpp"\n#include "picture_skip.hpp"\n'))
    gs = once(gs, "        case queue::kState: serve_state(payload); break;\n",
              "        case queue::kState: serve_state(payload); break;\n        case queue::kPicture: frame_drop::told(h.arg0); break;\n")
    anchor = "Rendered render_pending(const std::function<void(const DisplayRegs &)> &on_present, double budget_ms) {\n"
    return once(gs, anchor, "unsigned pictures_waiting() { return g_posted_presents - g_presented.load(); }\n\n" + anchor)


def prepare(work, archive, translations, game=None):
    dest = work / "ordered"
    runtime = dest / "runtime"
    shutil.copytree(work / "engine/runtime", runtime)
    base = runtime / "src/gs"
    shader = base / "gpu/gs.wgsl"
    shader.write_text(shader.read_text())
    patches = ["renderer.patch"]
    if archive not in ("RD2", "WRC"):
        patches.append("vector-thread.patch")
    if game:
        patches.append("depth-pages.patch")
    if game and "\nlate_depth=1\n" in (game / "game.env").read_text():
        patches.append("late-depth.patch")
    if game:                                # ../games/NAME: what only this game needs, on top of the renderer
        patches += sorted(p.resolve() for p in game.glob("*.patch"))
    if translations:
        files = TRANSLATIONS.get(archive) or json.loads((translations / "manifest.json").read_text())
        for name, digest in files.items():
            path = dest / name
            shutil.copyfile(translations / name, path)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(f"Unverified {archive} translation: {name}")
        if archive in ("RD2", "RDH"):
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
    if archive == "WRC":
        gs = picture_skip(runtime, gs)
    (dest / "gs.cpp").write_text(gs)
    wgsl = shader.read_text()
    gpu = (base / "gpu/gpu.cpp").read_text()
    anchor = '    if ((++seen % 4096u)==1u) std::fprintf(stderr,"[mobile32]'
    marker = "    ++rig_mobile_batches;"
    gpu = once(gpu, anchor, marker + "\n" + anchor)
    gpu = ordered_shader.specialize(pilot_ordered.gpu(gpu), wgsl)
    gpu = once(gpu, marker, "")
    # Two fields are mixed on the screen only if no picture was left out between them (frame_drop::mix).
    gpu = '#include "frame_drop.hpp"\n' + once(gpu, "g_last_height == src.height && !weave_off;",
                                               "g_last_height == src.height && !weave_off && frame_drop::mix();")
    if archive == "WRC":
        gpu = wrc().materials(wrc().early_shadow(gpu))
    if game and "\nframe24=1\n" in (game / "game.env").read_text():
        gpu = ordered_shader.frame24(gpu)
    if game and "\nwide=1\n" in (game / "game.env").read_text():
        gpu = ordered_shader.wide(gpu, wgsl)
    if game and "\ngather=1\n" in (game / "game.env").read_text():
        gpu = ordered_shader.gather(gpu)
    gpu = once(gpu, "extern const char kGsShader[];", 'extern const char kGsShader[]=R"GSW(' + wgsl + ')GSW";')
    (dest / "gpu.cpp").write_text(pilot_ordered.upload_trial(gpu))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("archive")
    parser.add_argument("--translations", type=Path)
    parser.add_argument("--game", type=Path)
    args = parser.parse_args()
    prepare(args.work.resolve(), args.archive, args.translations, args.game)
