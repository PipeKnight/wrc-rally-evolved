"""The two helper threads on Windows, which the launcher switches on at 3x and more: does the window's thread answer messages while it waits for the helper that shows the picture?
A made-up program shows 300 pictures in a real window on Direct3D 12, each with a message to the window before it, as Windows or a driver may send one.
Without patches/speed-71-helper-wait.patch both threads wait for ever. No disc, no game data. Test-GraphicsStart.ps1 starts it with the tools in PATH."""
import argparse, os, re, shutil, struct, subprocess, sys, tempfile, time
from pathlib import Path


def program():
    """An ELF that switches the picture output on (640 x 512, 50 Hz) and then does nothing. Without the output no picture is shown at all."""
    words = [0x3C081200]  # lui t0, 0x1200: the registers of the picture output
    for at, v in ((0x00, 0x8066), (0x20, 1), (0x90, 0x1400), (0xA0, 0x001FF9FF01848290)):  # PMODE, SMODE2, DISPFB2, DISPLAY2
        words += [0x3C090000 | v >> 48, 0x35290000 | v >> 32 & 0xFFFF, 0x0009483C,  # the upper half: lui, ori, dsll32
                  0x3C0A0000 | v >> 16 & 0xFFFF, 0x354A0000 | v & 0xFFFF, 0x000A503C, 0x000A503E,  # the lower half without its sign: lui, ori, dsll32, dsrl32
                  0x012A4825, 0xFD090000 | at]  # or, sd
    words += [0x1000FFFF, 0]
    code, entry = struct.pack(f"<{len(words)}I", *words), 0x100000
    header = struct.pack("<16sHHIIIIIHHHHHH", b"\x7fELF\x01\x01\x01", 2, 8, 1, entry, 52, 0, 0, 52, 32, 1, 0, 0, 0)
    return (header + struct.pack("<8I", 1, 0x100, entry, entry, len(code), len(code), 5, 0x100)).ljust(0x100, b"\0") + code


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="the patched backend, with its libraries")
    p.add_argument("build", type=Path, help="its build folder")
    p.add_argument("--seconds", type=int, default=600, help="a run that takes longer has stopped; GitHub's software card needs about 220")
    args = p.parse_args()
    source, build = args.source.resolve(), args.build.resolve()
    with tempfile.TemporaryDirectory(prefix="helper-wait-", dir=build.parent) as temp:
        work = Path(temp)
        (work / "game").mkdir()
        elf = work / "game/TEST.ELF"
        elf.write_bytes(program())
        (work / "game/disc.json").write_text('{"program": "TEST.ELF"}')
        make, generated = ["cmake", "--build", build, "--target"], build / "helper-wait"  # stays there: a later build looks for these files
        subprocess.run([*make, "eerecomp"], check=True)
        subprocess.run([build / "eerecomp.exe", elf, "--out", generated], check=True)
        subprocess.run(["cmake", "-S", source, "-B", build, f"-DPS2_GENERATED={generated.as_posix()}"], check=True)
        subprocess.run([*make, "ps2run"], check=True)
        for file in (build / "ps2run.exe", source / "third_party/sdl2/bin/SDL2.dll", *(source / "third_party/dxc").glob("*.dll"),
                     Path(shutil.which("clang++")).parent / "libwinpthread-1.dll"):
            shutil.copy2(file, work)
        base = {k: v for k, v in os.environ.items() if not k.startswith(("PS2_", "SDL_"))}
        base.update(SDL_AUDIODRIVER="dummy", PS2_GPU_BACKEND="dx12", PS2_GPU_SOFTWARE_ADAPTER="1", PS2_NO_LIMIT="1", PS2_AUTO_SCALE="0", PS2_SCALE="2",
                    PS2_PRESENT_SKIP="0", PS2_TEST_PRESENT_MESSAGE="1")  # every picture is shown, also one like the last
        for name, on in (("helpers off", "0"), ("helpers on", "1")):
            log, began = work / "log.txt", time.monotonic()
            with log.open("wb") as stream:
                try:
                    code = subprocess.run([work / "ps2run.exe", elf, "--pal", "--frames", "300", "--no-record", "--game-dir", work, "--quick-dir", work, "--window"],
                                          env=dict(base, PS2_TILE_THREAD=on, PS2_GPU_SUBMIT_THREAD=on), cwd=work, stdin=subprocess.DEVNULL, stdout=stream,
                                          stderr=subprocess.STDOUT, timeout=args.seconds).returncode
                except subprocess.TimeoutExpired:
                    code = f"none, it stood still and was ended after {args.seconds} s"
            text = log.read_text(errors="replace")
            shown = re.search(r"^\[gpu\] (\d+) submits", text, re.M)
            shown = int(shown[1]) if shown else 0
            print(f"{name}: exit {code}, {shown} pictures handed over, {time.monotonic() - began:.0f} s", flush=True)
            if code != 0 or "stopped after 300 frames" not in text or " on Direct3D 12" not in text or "presenting through WebGPU" not in text or shown < 200:
                raise SystemExit(f"FAILED: {name}\n{text[-4000:]}")
    print("PASS: the window answers while the helper shows the picture")


if __name__ == "__main__":
    main()
