"""Let the graphics driver compile the game's shaders during the setup.

Otherwise it does so at the first start, behind a black window. The driver keeps them for later starts if it has a cache of its own. This step
is never a reason for the setup to fail: a computer without a usable graphics card or a slow driver only loses the advantage."""

import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT = 600  # seconds, for all resolutions with an old shader compiler on a slow computer
TRIES = 3  # failures after which a normal start does not wait for this any more
SOFTWARE = ("soft", "software", "cpu")


def environment(cache, compiler, version):
    """The settings of a normal start, so that the driver sees the same shaders. No fixed resolution: that would leave out the others.
    DISPLAY and the rest stay as they are, because NVIDIA on Linux keeps one cache with a screen and another without."""
    backend = os.environ.get("PS2_GPU_BACKEND")
    if not backend and (cache / ".prefer-vulkan").is_file():
        backend = "vulkan"
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("PS2_", "SDL_"))}
    if backend:
        env["PS2_GPU_BACKEND"] = backend
    env.update(PS2_EE_LIVE=str(cache / "ee"), PS2_VU_LIVE=str(cache / "vu"), PS2_EE_CXX=str(compiler), PS2_VU_CXX=str(compiler),
               PS2_VU_DEFER_XGKICK="1", PS2_EE_LIVE_REPEATED_INTERPRET="1", PS2_LANGUAGE="1", PS2_DEPTH16_BESIDE_32="0",
               SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PS2_NO_SDL_PICTURE="1",  # no window, but the card draws
               PS2_PREWARM_STANDARD="1")  # every resolution now; the game itself builds only the chosen one before its first picture
    if sys.platform == "darwin":
        env["PS2_SDL_RENDERER"] = "1"  # SDL has no Metal window without a screen; the card's programs are made all the same
    if (cache / f".easy-setup-monte-carlo-v2-{version}").is_file():
        env["PS2_EE_INTERACTIVE"] = "1"
    return env


def run_bounded(command, limit, **options):
    """The exit code, or None after the time limit. Nothing that the program started stays behind."""
    windows = os.name == "nt"
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, start_new_session=not windows,
                          creationflags=subprocess.CREATE_NO_WINDOW if windows else 0, **options) as process:
        try:
            return process.wait(limit)
        except subprocess.TimeoutExpired:
            if windows:
                subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"), "/PID", str(process.pid), "/T", "/F"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW, check=False)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            if process.poll() is None:
                process.kill()
            return None


def warm(command, cache, compiler, version, limit=LIMIT):
    """True when the card drew the game's first two pictures, None when there is no card that the game can use."""
    cache.mkdir(parents=True, exist_ok=True)
    log = cache / "easy-setup-card.log"
    with tempfile.TemporaryDirectory(prefix="card-", dir=cache, ignore_cleanup_errors=True) as folder, log.open("wb") as output:
        status = run_bounded([*command, "--game-dir", folder, "--no-record", "--window", "--frames", "2"], limit, cwd=folder,
                             env=environment(cache, compiler, version), stdout=output)
    text = log.read_text(encoding="utf-8", errors="replace")
    if "using the software renderer" in text:
        return None
    # "[gpu] <card> (<driver>) on Vulkan"
    return status == 0 and "FAILED" not in text and bool(re.search(r"^\[gpu\] .+ on (Vulkan|Direct3D 12|Metal)\s*$", text, re.M))


def state(revision, runner):
    """What the marker holds after a success. The driver sees other programs once Microsoft's newer shader compiler lies beside the runner."""
    old = sys.platform == "win32" and not runner.with_name("dxcompiler.dll").is_file()
    return revision + (" without DXC" if old else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("runner", "disc", "cache", "compiler"):
        parser.add_argument("--" + path, required=True, type=Path)
    parser.add_argument("--revision", required=True, help="the revision of the runner")
    parser.add_argument("--version", required=True)
    parser.add_argument("--video", required=True, choices=("PAL", "NTSC"))
    parser.add_argument("--progress", action="store_true", help="a setup that was asked for: do it again even when it was done before")
    args = parser.parse_args()
    if os.environ.get("PS2_GS", "").lower() in SOFTWARE:
        return 0
    marker = args.cache / ".easy-setup-card"
    done = state(args.revision, args.runner)
    failures = 0
    try:
        # A start that comes right after must not wait for this each time. A setup does it again, because a new driver has an empty cache.
        # After a failure it is not done: the next starts try again, but not for ever.
        before = marker.read_text(encoding="ascii") if marker.is_file() else ""
        if before.startswith(done + " failed "):
            failures = int(before.rpartition(" ")[2])
        if not args.progress and (before == done or failures >= TRIES):
            return 0
        print(("progress 0.99 " if args.progress else "") + "Preparing the graphics card. This can take a few minutes", flush=True)
        ready = warm([str(args.runner), "--disc", str(args.disc), "--pal" if args.video == "PAL" else "--ntsc"], args.cache, args.compiler, args.version,
                     LIMIT if args.progress else LIMIT // 3)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Preparing the graphics card: {type(error).__name__}", file=sys.stderr)
        ready = False
    try:
        args.cache.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{done} failed {failures + 1}" if ready is False else done, encoding="ascii")
    except OSError as error:
        print(f"Preparing the graphics card: {type(error).__name__}", file=sys.stderr)
    if ready is None:
        api = {"darwin": "Metal", "win32": "Direct3D 12 or Vulkan"}.get(sys.platform, "Vulkan")
        print(f"No graphics card with {api} could be used. The processor will draw the picture, which is usually too slow to play.", flush=True)
        return 0
    print("Graphics card ready" if ready else "The graphics card was not prepared, so the first start takes longer.", flush=True)
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
