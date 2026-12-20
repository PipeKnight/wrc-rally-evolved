"""Run a private desktop runner without live translators. No game code leaves the machine."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def inspect_output(text, rows, end):
    stopped = re.search(r"\[ee\] stopped after (\d+) frames, .*?: frame limit reached", text)
    blocked = re.findall(r"(?im)^.*(?:\[ee-live|\[vu-live|unmapped entry|missing translation|no translation|untranslated|unknown code|missing code at).*$", text)
    miss = re.search(r"missing code at (0x[\da-fA-F]+)", text)
    vu = re.search(r"compiled in: (\d+) VU1 programs, (\d+) VU0", text)
    frames = [int(x[0]) for x in rows]
    valid = (stopped and int(stopped[1]) == end and len(frames) > 1 and
             frames[-1] == end and frames == list(range(frames[0], end + 1)))
    return dict(reached=bool(valid), alerts=len(blocked), frames=len(rows),
                missing_ee=miss[1] if miss else None,
                vu1_static=int(vu[1]) if vu else None, vu0_static=int(vu[2]) if vu else None,
                interpreted=sum(int(x[6]) for x in rows), shapes=sum(int(x[5]) for x in rows),
                seconds=round(sum(float(x[1]) for x in rows)/1000, 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", choices=['r-racing-evolution', 'sega-rally-2006', 'toca-race-driver-2', 'toca-race-driver-3', 'tokyo-xtreme-racer-3', 'tokyo-xtreme-racer-drift', 'tokyo-xtreme-racer-drift-2', 'tokyo-xtreme-racer-zero', 'wrc-rally-evolved'])
    parser.add_argument("runner", type=Path)
    parser.add_argument("disc", type=Path)
    parser.add_argument("end", type=int)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--press", action="append", default=[])
    parser.add_argument("--ntsc", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fallback-ee", action="store_true", help="Use the local relink_ee.py diagnostic")
    mode.add_argument("--prepared-ee", type=Path, help="Test trusted locally generated EE DLLs without a compiler")
    mode.add_argument("--interpret-page", type=lambda s: int(s, 0),
                        help="Diagnostic only. Interpret the 4 KiB page containing the first EE miss")
    parser.add_argument("--coverage-only", action="store_true", help="Disable the frame limiter, never use for timing")
    parser.add_argument("--record-vu", action="store_true",
                        help="Collect private VU inputs under the game's local/android directory")
    parser.add_argument("--timeout", type=int, default=180)
    a = parser.parse_args()
    program = []
    if a.game.startswith("tokyo-xtreme-"):
        backend = a.runner.resolve(strict=True).parents[2]
        launcher = runpy.run_path(str(ROOT / a.game / "scripts/Run-PreparedWindows.py"))
        identity, slot = launcher["identify"](backend, a.disc.resolve(strict=True), "english")
        if a.runner.parent.name != "native-" + slot:
            parser.error(f"Choose the runner matching this disc in native-{slot}")
        if identity.get("selector"):
            program.append((backend / "games" / slot / "core.elf").resolve(strict=True))
        a.ntsc = identity["video"] != "PAL"
    if a.fallback_ee:
        original = a.runner.resolve(strict=True)
        a.runner = original.parents[4] / "android" / "ee-probe" / original.parent.name / "offline.exe"
    base = ROOT / a.game / "local" / "android"
    base.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        d = Path(tmp)
        env = {k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
        env.update(PS2_EE_LIVE="0", PS2_VU_LIVE="0", PS2_LANGUAGE="1", PS2_CARD_TIMING="1",
                   PS2_EE_CXX=str(d/"disabled"), PS2_VU_CXX=str(d/"disabled"),
                   PS2_FRAME_LOG=str(d/"frames.csv"), PS2_WINDOW_SIZE="640x480",
                   PS2_SCALE="1", PS2_SDL_RENDERER="1", PS2_KEYS=str(d/"keys.ini"),
                   PS2_WHEEL_FFB="off", PS2_NO_BEEP="1")
        if os.name == "nt":
            env["PS2_GPU_BACKEND"] = "dx12"
        if a.coverage_only:
            env["PS2_NO_LIMIT"] = "1"
        if a.interpret_page is not None:
            page = a.interpret_page & ~4095
            if not 0 <= page < 32 * 1024 * 1024:
                parser.error("Expected an EE RAM address")
            env["PS2_INTERP_RANGE"] = f"{page:08X},{page+4096:08X}"
        if a.fallback_ee:
            # Ask the interpreter to return to generated code on every translated branch.
            env["PS2_INTERP_RANGE"] = "0,0"
        if a.prepared_ee:
            # An absent path triggers compiler discovery via PATH and build defaults.
            # Select an empty, non-executable file instead. A cache miss must fail.
            (d / "disabled").touch()
            cache = a.prepared_ee.resolve(strict=True)
            if not cache.is_relative_to(base.parent.resolve()) or cache.name != "ee":
                parser.error("Use a trusted EE cache from this game's local directory")
            private = d / "ee"
            private.mkdir()
            for dll in cache.glob("*.dll"):
                if dll.resolve().parent != cache:
                    parser.error("Use only local cache files")
                shutil.copyfile(dll, private / dll.name)
            if not any(private.glob("*.dll")):
                parser.error("No prepared libraries")
            env.update(PS2_EE_LIVE=str(private), PS2_EE_LIVE_BG="0")
        if a.game == "wrc-rally-evolved":
            env["PS2_VU_DEFER_XGKICK"] = "1"
            if a.interpret_page is None:
                env["PS2_INTERP_RANGE"] = "00257220,00257600"
        if a.record_vu:
            for unit in ("vu0", "vu1"):
                target = base / "recordings" / unit
                target.mkdir(exist_ok=True, parents=True)
                env["PS2_VU0_RECORD" if unit == "vu0" else "PS2_VU_RECORD"] = str(target)
        args = [a.runner.resolve(strict=True), *program, "--disc", a.disc.resolve(strict=True),
                "--game-dir", d, "--window", "--memcard", d/"test.ps2", "--no-record",
                "--rtc", "1700000000", "--frames", str(a.end)]
        if a.state:
            args += ["--load-state", a.state.resolve(strict=True)]
        if a.ntsc:
            args.append("--ntsc")
        for p in a.press:
            args.extend(["--press", p])
        # A broken boot selector can emit the same syscall warning indefinitely.
        timed_out = False
        with (d / "console.log").open("w+b") as output:
            try:
                status = subprocess.run(args, cwd=d, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                        stderr=subprocess.STDOUT, timeout=a.timeout).returncode
            except subprocess.TimeoutExpired:
                timed_out, status = True, None
            size = output.tell()
            output.seek(0)
            raw = output.read(1024 * 1024)
            if size > len(raw):
                output.seek(max(len(raw), size - 1024 * 1024))
                raw += output.read()
        text = raw.decode(errors="replace")
        frames = d/"frames.csv"
        rows = [x.split() for x in frames.read_text().splitlines()[1:] if x.strip()] if frames.exists() else []
        inspected = text
        if a.prepared_ee:
            # Only exempt startup messages. Reject any further attempts to compile.
            inspected = re.sub(r"(?m)^\[ee-live \+[\d.]+s f0\] (?:loaded \d+ translated code windows from .*|translating code the build does not have while the game runs, with [^\r\n]*[/\\]disabled, into .*)$", "", text)
        report = inspect_output(inspected, rows, a.end)
        if a.prepared_ee:
            modules = re.search(r"loaded (\d+) translated code windows from", text)
            report["prepared_ee_windows"] = int(modules[1]) if modules else 0
            if not report["prepared_ee_windows"]:
                report["alerts"] += 1
        if not a.state and len(rows) != a.end - 1:
            report["reached"] = False
        report.update(game=a.game, exit=status, restored=bool(a.state), end=a.end,
                      fallback_ee=a.fallback_ee, fallback_entries=text.count("[offline-ee] entry "),
                      diagnostic_page=env.get("PS2_INTERP_RANGE") if not a.fallback_ee else None,
                      timeout=timed_out, truncated=size > len(raw),
                      coverage_only=a.coverage_only)
        print(json.dumps(report), flush=True)
        if status != 0 or report["truncated"] or not report["reached"] or report["alerts"] or not report["shapes"]:
            suffix = ("-interp" if a.interpret_page is not None else "-fallback" if a.fallback_ee
                      else "-prepared" if a.prepared_ee else "")
            (base / f"failure-{a.end}{suffix}.log").write_bytes(raw)
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
