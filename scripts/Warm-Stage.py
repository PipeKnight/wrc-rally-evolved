"""Prepare local EE and VU1 caches from the player's WRC disc."""

import argparse
import filecmp
import os
import re
import signal
import shutil
import time
from contextlib import contextmanager
import subprocess
import sys
import tempfile
from pathlib import Path


def retry_busy(operation):
    """Allow Windows to release an image mapping after the runner exits."""
    for pause in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6):
        try:
            return operation()
        except OSError as exc:
            if not isinstance(exc, PermissionError) and getattr(exc, "winerror", None) not in (32, 33):
                raise
            time.sleep(pause)
    return operation()


def publish(source, target):
    # A mapped DLL can be readable while a rename still fails on Windows.
    # Do not expose a half-written library to a parallel player.
    if target.is_file() and retry_busy(lambda: filecmp.cmp(source, target, shallow=False)):
        return
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as handle:
        pending = Path(handle.name)
    try:
        retry_busy(lambda: shutil.copyfile(source, pending))
        retry_busy(lambda: pending.replace(target))
    finally:
        if pending.exists():
            retry_busy(pending.unlink)


@contextmanager
def scratch(cache):
    folder = Path(tempfile.mkdtemp(prefix="warmup-", dir=cache))
    try:
        yield str(folder)
    finally:
        # Preserve the real failure if cleanup also fails.
        try:
            retry_busy(lambda: shutil.rmtree(folder))
        except OSError as exc:
            print(f"Temporary folder cleanup deferred ({folder.name}): {exc}", file=sys.stderr)


def build_counts(work):
    # The first EE module can spend minutes compiling before any DLL exists.
    # Only count completed objects. Temporary output may appear on every retry.
    ready = objects = 0
    for kind in ("ee", "vu"):
        folder = work / kind
        ready += sum(1 for _ in folder.glob("????????-*"))
        for _, _, names in os.walk(folder):
            objects += sum(name.endswith((".o", ".obj")) for name in names)
    return ready, objects


shown = 0.75


def share(done=0):
    """The place in the setup's bar, from 0.75 to 0.98. It moves only with finished work. How much there will be is not known beforehand."""
    global shown
    shown = max(shown, 0.75 + 0.23 * done / (done + 250))
    return f"progress {shown:.2f} "


def needed_kinds(runner):
    """The caches a warm-up has to fill. A runner with the game's vector programs built in (Vector-Programs.py) compiles none of them later."""
    game = runner.parents[2] / "games" / runner.parent.name.removeprefix("native-")
    built_in = (game / ".vector-programs").is_file() and any((game / "vu1").glob("*.bin"))
    return {"ee"} if built_in else {"ee", "vu"}


def setup_phase(output):
    if b"[vu-live] final compiler batch finished in " in output:
        return "Closing the setup runner"
    if b"[ee] stopped after 15000 frames" in output:
        return "Finishing the last VU batch"
    return "Preparing Monte Carlo caches"


# Linux: a small program of its own process group stands between the setup and the hidden game. It ends the whole group when this script is gone.
WATCH = """import os, signal, subprocess, sys
parent, part = int(sys.argv[1]), subprocess.Popen(sys.argv[2:])
while True:
    try:
        status = part.wait(0.5)
        break
    except subprocess.TimeoutExpired:
        if os.getppid() != parent:
            os.killpg(0, signal.SIGKILL)
sys.exit(status if status >= 0 else 128 - status)"""
_job = None


def windows_job():
    """Windows ends everything in this job as soon as this process is gone, because nobody else holds the job."""
    global _job
    if _job is not None:
        return
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = kernel.GetCurrentProcess.restype = ctypes.c_void_p
    _job = ctypes.c_void_p(kernel.CreateJobObjectW(None, None))
    limits = (ctypes.c_uint32 * 36)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, 144 bytes in a 64-bit program
    limits[4] = 0x2000  # LimitFlags: JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (_job and kernel.SetInformationJobObject(_job, 9, limits, ctypes.sizeof(limits)) and
            kernel.AssignProcessToJobObject(_job, ctypes.c_void_p(kernel.GetCurrentProcess()))):
        print(f"The parts of the setup are not tied together (Windows error {ctypes.get_last_error()})", file=sys.stderr)


def wait_with_shell(process, shell, seconds):
    """process.wait, but give up at once when AppRun's shell, which waits for this script, was ended."""
    end = time.monotonic() + seconds
    while True:
        try:
            return process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            if os.getppid() != shell:
                raise SystemExit("The setup was closed.") from None
            if time.monotonic() >= end:
                raise


# Looks every twenty seconds without a new file or line of the log: an hour, and ten minutes once the game has played to its end, because a display
# driver can hang there and the run is checked once more then. How long it takes altogether never counts.
STILL, STILL_AFTER = 180, 30


def run_bounded(command, work, env, log, progress=False):
    windows = os.name == "nt"
    shell = os.getppid()
    if windows:
        windows_job()
    else:
        command = [sys.executable, "-I", "-S", "-B", "-c", WATCH, str(os.getpid()), *command]
    with log.open("wb") as output, subprocess.Popen(
        command, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=output,
        stderr=subprocess.STDOUT, start_new_session=not windows,
        creationflags=subprocess.CREATE_NO_WINDOW if windows else 0,
    ) as process:
        try:
            start = time.monotonic()
            # Only a standstill ends it, never the total time: a slow computer needs more than an hour. Looks are counted, one every twenty
            # seconds, not the clock: it also runs while the computer sleeps.
            still = 0
            previous = None
            done = last_ready = last_objects = 0
            while True:
                try:
                    status = wait_with_shell(process, shell, 20)
                    break
                except subprocess.TimeoutExpired:
                    now = time.monotonic()
                    ready, objects = build_counts(work)
                    state = (os.fstat(output.fileno()).st_size, ready, objects)
                    still = 0 if state != previous else still + 1
                    previous = state
                    # The object files of a batch go away when its library is ready.
                    done += max(0, objects - last_objects) + 10 * max(0, ready - last_ready)
                    last_ready, last_objects = ready, objects
                    report = log.read_bytes()
                    crashed = b"[crash] the program crashed:" in report
                    played = b"] stopped after " in report
                    if not crashed and still < (STILL_AFTER if played else STILL):
                        prefix = share(done) if progress else ""
                        detail = f", {ready} cache files, {objects} object files"
                        print(f"{prefix}{setup_phase(report)} ({int(now - start)}s{detail})", flush=True)
                        continue
                    if windows:
                        try:
                            subprocess.run(
                                [str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                                 "/PID", str(process.pid), "/T", "/F"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=False, timeout=15,
                            )
                        finally:
                            if process.poll() is None:
                                process.kill()
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                    raise subprocess.TimeoutExpired(command[0], int(now-start)) from None
        except BaseException:  # also Ctrl+C: the hidden game must not go on alone
            if process.poll() is None:
                process.kill() if windows else os.killpg(process.pid, signal.SIGKILL)
            raise
        if status:
            raise subprocess.CalledProcessError(status, command[0])


def warm(args):
    if args.serial != "SCES-53247" or args.version not in {"1.01", "2.00"}:
        return

    cache = args.cache
    needed = needed_kinds(args.runner)
    # Raise the number, here and where the game is started, with every release whose runner drops the libraries of the one before. It does so
    # when the translator or its headers changed. Without that an updated game would skip this and compile while playing.
    marker = cache / f".easy-setup-monte-carlo-v2-{args.version}"
    if marker.is_file():
        try:
            files = marker.read_text(encoding="ascii").splitlines()
        except UnicodeError:
            files = []
        types = {file.partition("/")[0] for file in files}
        suffix = ".dll" if os.name == "nt" else ".so"
        if needed <= types <= {"ee", "vu"} and all(
            any(f.startswith(kind + "/") and f.endswith(suffix) for f in files) for kind in types
        ) and all(
            re.fullmatch(r"(ee|vu)/[0-9a-f]{8}-[A-Za-z0-9_.-]+", file)
            and (cache / file).is_file()
            and (file.endswith(".mark") or (cache / file).stat().st_size > 0) for file in files
        ):
            return
        retry_busy(lambda: marker.unlink(missing_ok=True))

    # One attempt that failed or was cut off must not hold up every start of the game. Only a new setup or another runner tries again.
    stamp = args.runner.stat()
    attempt = f"{args.runner} {stamp.st_size} {stamp.st_mtime_ns}"
    tried = cache / ".first-stage-tried"
    if not args.progress and tried.is_file() and tried.read_text(encoding="utf-8", errors="replace") == attempt:
        print("The first stage was not prepared completely last time. The game compiles the rest while it runs. A new setup tries again.", flush=True)
        return
    cache.mkdir(parents=True, exist_ok=True)
    tried.write_text(attempt, encoding="utf-8")

    if args.progress:
        print(share() + "Preparing Monte Carlo code caches", flush=True)
    else:
        print("Preparing the first stage. The game window will open after setup. "
              "This may take several minutes.", flush=True)
    log = cache / "easy-setup-warmup.log"
    recovery = cache / ".prefer-vulkan"
    requested = os.environ.get("PS2_GPU_BACKEND")
    driver_fault = False
    with scratch(cache) as directory:
        work = Path(directory)
        env = {name: value for name, value in os.environ.items()
               if not name.upper().startswith(("PS2_", "SDL_"))}
        if requested:
            env["PS2_GPU_BACKEND"] = requested
        elif recovery.is_file():
            env["PS2_GPU_BACKEND"] = "vulkan"
        env.update(
            PS2_EE_LIVE=str(work / "ee"), PS2_VU_LIVE=str(work / "vu"),
            PS2_EE_CXX=str(args.compiler), PS2_VU_CXX=str(args.compiler),
            PS2_EE_LIVE_BG="0", PS2_EE_LIVE_QUICK="off",
            PS2_EE_LIVE_REPEATED_INTERPRET="1", PS2_VU_DEFER_XGKICK="1",
            PS2_INTERP_RANGE="00257220,00257600", PS2_VU_LIVE_DRAIN="1", PS2_DEPTH16_BESIDE_32="0",
            # Threaded headless runs call _Exit before the VU setup drain.
            PS2_LANGUAGE="1", PS2_THREADS="0", TEMP=directory, TMP=directory, TMPDIR=directory,
        )

        # Only the private, headless Windows rehearsal can skip pixel shading.
        # Keep explicit API preferences and any previous recovery choice.
        if os.name == "nt" and not env.get("PS2_GPU_BACKEND"):
            env.update(PS2_GS="software", PS2_WRC_CACHE_ONLY="1")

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
        suffix = ".dll" if os.name == "nt" else ".so"
        try:
            run_bounded(command, work, env, log, args.progress)
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            # The runner logs the frame limit before waiting for its last VU batch.
            # Replay once with the same private compiler outputs but fresh game state.
            # Never promote files on a timeout or accept a crash as a successful run.
            if not log.is_file():
                raise
            output = log.read_text(encoding="utf-8", errors="replace")
            # A Windows display driver can fault before boot and hang on exit.
            # Discard that attempt entirely. Change graphics API only for setup.
            # NVIDIA can crash before the adapter line reaches the log.
            automatic = os.name == "nt" and not env.get("PS2_GPU_BACKEND")
            early_failure = "[crash] game: not started yet" in output and "[gpu]" not in output
            driver_fault = (automatic and "[crash] at: nvwgf2umx.dll" in output
                            and ("on Direct3D 12" in output or early_failure))
            finished = ("[crash]" not in output and "[iop-tty] Init Level" in output
                        and f"stopped after {limit} frames" in output
                        and ("setup did not finish compiling" in output
                             or isinstance(error, subprocess.TimeoutExpired))
                        and all(any((work / kind).glob(f"????????-*{suffix}")) for kind in needed))
            if not (driver_fault or finished):
                raise
            retry = work / "retry"
            retry.mkdir()
            command[command.index("--game-dir") + 1] = str(retry)
            shutil.copyfile(log, cache / "easy-setup-first-pass.log")
            prefix = share() if args.progress else ""
            if driver_fault or (automatic and "on Direct3D 12" in output):
                env.pop("PS2_WRC_CACHE_ONLY", None)
                env.pop("PS2_GS", None)
                env["PS2_GPU_BACKEND"] = "vulkan"
            if driver_fault:
                work = retry
                env.update(PS2_EE_LIVE=str(work / "ee"), PS2_VU_LIVE=str(work / "vu"))
                print(prefix + "Retrying cache preparation on Vulkan", flush=True)
            else:
                print(prefix + "Verifying compiled libraries after a slow final batch", flush=True)
            run_bounded(command, work, env, log, args.progress)
        libraries = {kind: sorted((work / kind).glob(f"????????-*{suffix}")) for kind in ("ee", "vu")}
        output = log.read_text(encoding="utf-8", errors="replace")
        if (not all(libraries[kind] for kind in needed)
                or any(not f.stat().st_size for batch in libraries.values() for f in batch)
                or "[iop-tty] Init Level" not in output
                or f"stopped after {limit} frames" not in output):
            raise OSError("The setup run did not reach a stage and fill the code caches.")

        written = []
        for kind, generated in libraries.items():
            destination = cache / kind
            destination.mkdir(exist_ok=True)
            # EE whole-window markers prevent another whole-window build for the same overlay.
            if kind == "ee":
                generated += sorted((work / kind).glob("????????-whole-*.mark"))
            for file in generated:
                target = destination / file.name
                publish(file, target)
                written.append(target.relative_to(cache).as_posix())
        if driver_fault and "on Vulkan" in output:
            preference = work / recovery.name
            preference.write_text("Setup recovered on Vulkan.\n", encoding="ascii")
            retry_busy(lambda: preference.replace(recovery))
        complete = work / marker.name
        complete.write_text("\n".join(written) + "\n", encoding="ascii")
        retry_busy(lambda: complete.replace(marker))
        tried.unlink(missing_ok=True)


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
        return 1


if __name__ == "__main__":
    sys.exit(main())
