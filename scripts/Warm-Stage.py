"""Prepare local EE and VU1 caches from the player's WRC disc."""

import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path


def run_bounded(command, work, env, log):
    windows = os.name == "nt"
    with log.open("wb") as output, subprocess.Popen(
        command, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=output,
        stderr=subprocess.STDOUT, start_new_session=not windows,
        creationflags=subprocess.CREATE_NO_WINDOW if windows else 0,
    ) as process:
        try:
            status = process.wait(timeout=480)
        except subprocess.TimeoutExpired:
            if windows:
                subprocess.run(
                    [str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                     "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW, check=False,
                )
                if process.poll() is None:
                    process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            raise
        if status:
            raise subprocess.CalledProcessError(status, command[0])


def warm(args):
    if args.serial != "SCES-53247" or args.version not in {"1.01", "2.00"}:
        return

    cache = args.cache
    marker = cache / f".easy-setup-monte-carlo-v1-{args.version}"
    if marker.is_file():
        files = marker.read_text(encoding="ascii").splitlines()
        types = {file.partition("/")[0] for file in files}
        if types == {"ee", "vu"} and all(
            re.fullmatch(r"(ee|vu)/[0-9a-f]{8}-[A-Za-z0-9_.-]+", file)
            and (cache / file).is_file() for file in files
        ):
            return

    if args.progress:
        print("progress 0.90 Preparing Monte Carlo code caches", flush=True)
    cache.mkdir(parents=True, exist_ok=True)
    log = cache / "easy-setup-warmup.log"
    with tempfile.TemporaryDirectory(prefix="warmup-", dir=cache) as directory:
        work = Path(directory)
        env = {name: value for name, value in os.environ.items()
               if not name.upper().startswith(("PS2_", "SDL_"))}
        env.update(
            PS2_EE_LIVE=str(work / "ee"), PS2_VU_LIVE=str(work / "vu"),
            PS2_EE_CXX=str(args.compiler), PS2_VU_CXX=str(args.compiler),
            PS2_EE_LIVE_BG="0", PS2_EE_LIVE_QUICK="off",
            PS2_EE_LIVE_REPEATED_INTERPRET="1", PS2_VU_DEFER_XGKICK="1",
            PS2_INTERP_RANGE="00257220,00257600", PS2_VU_LIVE_DRAIN="1",
            PS2_LANGUAGE="1", PS2_THREADS="1", TEMP=directory, TMP=directory, TMPDIR=directory,
        )

        # Navigate with an empty profile in a disposable guest. All game data comes from the DVD.
        limit = 15000
        command = [str(args.runner), "--disc", str(args.disc), "--game-dir", directory,
                   "--no-record", "--pal", "--frames", str(limit)]
        for press in (
            # English, autosave prompt and a temporary name.
            "1900:cross:12", "3850:cross:12", "4180:cross:12",
            "5500:cross:12", "5650:cross:12", "5800:cross:12", "5950:cross:12",
            "6075:cross:12", "6200:down:12", "6350:down:12", "6500:down:12",
            "6655:down:12", "6850:right:12", "7060:cross:12", "7600:cross:12",
            # Drive, Single Stage, WRC, then the default car and Monte Carlo SS1.
            "8200:cross:12", "8500:down:12", "8650:down:12", "8900:cross:12",
            "9400:cross:12", "10000:cross:12", "10600:cross:12", "11200:cross:12",
            "11800:cross:12", "12400:cross:12", "13000:cross:12", "13600:cross:550",
        ):
            command.extend(("--press", press))
        run_bounded(command, work, env, log)
        suffix = ".dll" if os.name == "nt" else ".so"
        libraries = {kind: sorted((work / kind).glob(f"????????-*{suffix}")) for kind in ("ee", "vu")}
        output = log.read_text(encoding="utf-8", errors="replace")
        if (not all(libraries.values()) or "[iop-tty] Init Level" not in output
                or f"stopped after {limit} frames" not in output):
            raise OSError("The setup run did not reach a stage and produce both code caches.")

        written = []
        for kind, generated in libraries.items():
            destination = cache / kind
            destination.mkdir(exist_ok=True)
            # EE whole-window markers prevent another whole-window build for the same overlay.
            if kind == "ee":
                generated += sorted((work / kind).glob("????????-whole-*.mark"))
            for file in generated:
                target = destination / file.name
                if not target.is_file():
                    file.replace(target)
                written.append(target.relative_to(cache).as_posix())
        complete = work / marker.name
        complete.write_text("\n".join(written) + "\n", encoding="ascii")
        complete.replace(marker)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("disc", "runner", "compiler", "cache"):
        parser.add_argument("--" + path, required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--serial", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--progress", action="store_true")
    try:
        warm(parser.parse_args())
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        print(f"WRC warm-up did not finish. Live compilation remains available. {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
