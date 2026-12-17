"""Summarize PS2_FRAME_LOG locally without exposing paths, disc IDs or raw logs."""
import argparse
import math
import os
from pathlib import Path
import subprocess
import tempfile


HEADER = "frame wall_ms cpu_ms wait_window_ms wait_sound_ms shapes interpreted audio_ms"


def intervals(rows, seconds=10):
    if next(rows, "").strip() != HEADER:
        raise ValueError("This is not a PS2 frame log.")
    elapsed = duration = cpu = window = sound = 0.0
    interpreted = 0
    times = []

    def result():
        times.sort()
        n = len(times)
        return (elapsed / 1000, n, 1000 * n / duration, times[math.ceil(.99 * n) - 1],
                times[-1], cpu / duration, 100 * window / duration, 100 * sound / duration, interpreted)

    for line in rows:
        _, ms, busy, display, audio, _, calls, _ = line.split()
        ms, busy, display, audio = values = list(map(float, (ms, busy, display, audio)))
        if not all(math.isfinite(value) and value >= 0 for value in values):
            raise ValueError("Invalid frame timing.")
        elapsed += ms
        duration += ms
        times.append(ms)
        cpu += busy
        window += display
        sound += audio
        interpreted += int(calls)
        if duration >= seconds * 1000:
            yield result()
            times.clear()
            duration = cpu = window = sound = 0.0
            interpreted = 0
    if not elapsed:
        raise ValueError("No timed frames found.")
    if duration:
        yield result()


def report(path):
    with path.open(encoding="ascii") as rows:
        print("End(s) Frames    FPS    p99ms    Maxms   Cores   Window%   Sound%    VU calls*")
        for sample in intervals(rows):
            print("{:6.1f} {:6d} {:6.1f} {:8.2f} {:8.2f} {:7.2f} {:9.1f} {:8.1f} {:12d}".format(*sample))
    print("* Interpreted VU1 calls. Window and sound show time spent waiting.")
    print("Cores is total process CPU time divided by wall time. It can exceed 1.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--trace", type=Path, help="Read a previous frame log.")
    source.add_argument("--launcher", type=Path, help="Start your prepared portable game EXE.")
    args = parser.parse_args()
    try:
        if args.trace:
            report(args.trace)
            return
        launcher = args.launcher.resolve(strict=True)
        if launcher.suffix.lower() != ".exe" or not launcher.is_file():
            parser.error("Choose the portable EXE.")
        with tempfile.TemporaryDirectory(prefix="stage-") as work:
            trace = Path(work) / "frames.csv"
            print("Drive for at least 30 seconds, then quit normally. Keep this window open.", flush=True)
            result = subprocess.run([str(launcher)], cwd=launcher.parent,
                                    env=dict(os.environ, PS2_FRAME_LOG=str(trace)))
            if not trace.exists():
                parser.error(f"No trace. Complete setup before testing. Exit code {result.returncode}.")
            report(trace)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
