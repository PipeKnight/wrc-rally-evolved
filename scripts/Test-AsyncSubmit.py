"""Check asynchronous presentation warnings and the Windows launcher's response."""
import argparse
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile


PROBE = r"""
#include <algorithm>
#include <cstdio>
@helper@
int main() {
    note_async_submit(true, 400, 100);
    note_async_submit(false, 4835, 0);
    for (int i = 0; i < 24; ++i) note_async_submit(true, 998.9, 1);
    note_async_submit(true, 60, 940);
    note_async_submit(true, 1308.2, 0.1);
}
"""


def check_launcher(directory, launcher, events, delay):
    log = directory / "runner-1.stderr.log"
    log.write_bytes(b"[window] presenting through WebGPU\n"
                    b"[gpu] graphics API: Vulkan (asked for by PS2_GPU_BACKEND)\n"
                    b"[video] render 1x 512x480\n" + events)
    with contextlib.redirect_stdout(io.StringIO()) as output:
        launcher["report_video"](log, "1")
    assert "sampled-offscreen-submit-ms=4835" in output.getvalue().split(), output.getvalue()
    key = "sampled-submit-present-ms="
    if delay:
        assert key + str(delay) in output.getvalue().split(), output.getvalue()
    else:
        assert key not in output.getvalue()
    for selector in ("recover_vulkan", "retry_presentation", "stalled_vulkan_copy"):
        if selector not in launcher:
            continue
        args = ["1"] if selector == "recover_vulkan" else []
        with contextlib.redirect_stdout(io.StringIO()):
            for override in (False, True):
                env = {"PS2_GPU_BACKEND": "vulkan"}
                if override:
                    env["PS2_SDL_RENDERER"] = "0"
                assert launcher[selector]([log] if selector == "stalled_vulkan_copy" else directory,
                                          env, *args) == (delay >= 1000 and not override)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path)
    parser.add_argument("--compiler", default="clang++")
    parser.add_argument("--launcher", type=Path, default=Path(__file__).with_name("Run-PreparedWindows.py"))
    args = parser.parse_args()
    src = (args.backend / "runtime/src/gs/gpu/gpu.cpp").read_text(encoding="utf-8")
    a = src.index("void note_async_submit(")
    b = src.index("\n}", a) + 2
    assert src.count("note_async_submit(surface, submit_ms, present_ms);") == 1
    launcher = runpy.run_path(str(args.launcher))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        source = path / "submit.cpp"
        source.write_text(PROBE.replace("@helper@", src[a:b]), encoding="utf-8")
        exe = source.with_suffix(".exe" if os.name == "nt" else ".out")
        subprocess.run([args.compiler, "-std=c++17", "-O2",
                        *(["-static"] if os.name == "nt" else []),
                        str(source), "-o", str(exe)], check=True)
        events = subprocess.run([exe], capture_output=True, check=True, timeout=5).stderr
        assert events.startswith(b"[gpu] async command submission took 4835 ms")
        assert events.count(b"took 999 ms") == 20
        assert events.count(b"[present] async submit") == 22
        assert b"submit 60.0 ms, present 940.0 ms" in events
        check_launcher(path, launcher, events.split(b"[present]")[0], 0)
        check_launcher(path, launcher, events.split(b"took 1000 ms")[0], 999)
        check_launcher(path, launcher, events.split(b"took 1308 ms")[0], 1000)
        check_launcher(path, launcher, events + b"[gpu] async command submission took 501 ms (slow 2)\n"
                       b"[gpu] async command submission took 9999 ms (slow 3) extra\n", 1308)
        check_launcher(path, launcher, events, 1308)


if __name__ == "__main__":
    main()
