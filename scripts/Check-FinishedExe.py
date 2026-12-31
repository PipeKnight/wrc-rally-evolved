"""Does the finished WrcRecomp-Windows-x64.exe set the game up on a real Windows? With a made-up disc, up to the first step of the compiler.

  Check-FinishedExe.py EXE [--over OLD.exe ...] [--work FOLDER] [--unmarked] [--needs-compiler]
                       [--to-the-end] [--fails-with TEXT [--disc FILE]]

The EXE is marked as downloaded, as a browser does it, or not with --unmarked, as other programs save it. It runs as RecompLauncher starts it (--prepare) and as a double-click does once a disc is chosen.
--over: an older EXE sets the same folder up first, once broken off at the tools and once up to the compiler, then the new one goes over it. The older ones are never marked.
The tools come from their own sites, about 300 MB. The site of BusyBox refuses GitHub's machines: there the setup ends at that tool, and without
--needs-compiler this counts as passed when all the others were installed. No game data.
--to-the-end: one setup, as RecompLauncher starts it, up to its last line. --fails-with: one setup that has to fail; TEXT has to be among the last six lines
and in logs/setup-error.log. --disc: another file than the made-up disc."""
import argparse
import contextlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading

COMPILER = r"\[[1-9]\d*/\d+\] (Building|Linking)|progress 0\.[2-9]\d* (Building|Compiling)"


def disc(path):
    """An ISO 9660 image with the files that Inspect-Disc.py looks for. The boot program returns at once."""
    code = struct.pack("<4I", 0x03E00008, 0, 0, 0)  # jr ra
    elf = (b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 8, 1, 0x100000, 52, 0, 0x20924001, 52, 32, 1, 40, 0, 0)
           + struct.pack("<8I", 1, 0x80, 0x100000, 0x100000, len(code), len(code), 5, 0x80)).ljust(0x80, b"\0") + code

    def entry(name, sector, size, flags=0):
        body = struct.pack("<BB", 0, 0) + struct.pack("<I", sector) + struct.pack(">I", sector) + struct.pack("<I", size) + struct.pack(">I", size)
        body = body[1:] + bytes(7) + struct.pack("<BBB", flags, 0, 0) + struct.pack("<H", 1) + struct.pack(">H", 1) + struct.pack("<B", len(name)) + name
        body += b"\0" * (len(body) % 2 == 0)
        return struct.pack("<B", len(body) + 1) + body

    def folder(own, parent, entries):
        return (entry(b"\0", own, 2048, 2) + entry(b"\1", parent, 2048, 2) + b"".join(entries)).ljust(2048, b"\0")
    cnf = b"BOOT2 = cdrom0:\\SCES_532.47;1\r\nVER = 1.01\r\nVMODE = PAL\r\n"
    sectors = {18: folder(18, 18, [entry(b"SCES_532.47;1", 22, len(elf)), entry(b"SYSTEM.CNF;1", 21, len(cnf)), entry(b"WRC", 19, 2048, 2)]),
               19: folder(19, 18, [entry(b"DATA", 20, 2048, 2)]),
               20: folder(20, 19, [entry(b"DVD.BIN;1", 23, 2048), entry(b"DVD.DAT;1", 24, 2048)]),
               21: cnf, 22: elf, 23: b"archive", 24: b"archive"}
    volume = bytearray(2048)
    volume[:8] = b"\1CD001\1\0"
    volume[80:88] = struct.pack("<I", 25) + struct.pack(">I", 25)
    volume[120:132] = struct.pack("<H", 1) + struct.pack(">H", 1) + struct.pack("<H", 1) + struct.pack(">H", 1) + struct.pack("<H", 2048) + struct.pack(">H", 2048)
    volume[156:190] = entry(b"\0", 18, 2048, 2)
    sectors[16], sectors[17] = bytes(volume), b"\xffCD001\1"
    path.write_bytes(b"".join(sectors.get(n, b"").ljust(2048, b"\0") for n in range(25)))


def run(exe, arguments, until, launcher, log, limit=3600):
    """Starts the EXE and ends it with everything behind it when a line fits UNTIL. Returns what it said and whether that line came."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RECOMPLAUNCHER", "PS2_"))}
    if launcher:
        env["RECOMPLAUNCHER"] = "1"
    process = subprocess.Popen([str(exe), *map(str, arguments)], env=env, cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace")

    def end():
        subprocess.run([Path(os.environ["SystemRoot"]) / "System32/taskkill.exe", "/PID", str(process.pid), "/T", "/F"], stdin=subprocess.DEVNULL, capture_output=True)
    watch = threading.Timer(limit, end)
    watch.start()
    said, reached = [], False
    for line in process.stdout:
        said.append(line.rstrip())
        if not reached and re.search(until, line):
            reached = True
            end()
    process.wait()
    watch.cancel()
    log.write_text("\n".join(said), encoding="utf-8")
    return "\n".join(said), reached


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--over", type=Path, nargs="*", default=[])
    parser.add_argument("--work", type=Path)
    parser.add_argument("--unmarked", action="store_true")
    parser.add_argument("--needs-compiler", action="store_true")
    parser.add_argument("--to-the-end", action="store_true")
    parser.add_argument("--fails-with")
    parser.add_argument("--disc", type=Path)
    parser.add_argument("--disc-only", type=Path, help="only write the made-up disc")
    args = parser.parse_args()
    if args.disc_only:
        return disc(args.disc_only)
    # Each EXE runs in its own folder, so a relative path would lead it nowhere.
    work = (args.work or Path(tempfile.mkdtemp(prefix="finished exe "))).resolve()
    args.exe, args.over = args.exe.resolve(), [exe.resolve() for exe in args.over]
    work.mkdir(parents=True, exist_ok=True)
    logs, image, faults = work / "logs", work / "made-up disc.iso", []
    logs.mkdir(exist_ok=True)
    disc(image)
    image = args.disc.resolve() if args.disc else image

    def copy(exe, folder):
        target = work / folder / "WrcRecomp-Windows-x64.exe"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(exe, target)
        with contextlib.suppress(OSError):
            os.remove(f"{target}:Zone.Identifier")
        return target
    new, marked = copy(args.exe, "new"), "not marked" if args.unmarked else "marked"
    if not args.unmarked:
        with open(f"{new}:Zone.Identifier", "w") as mark:
            mark.write("[ZoneTransfer]\nZoneId=3\n")

    def check(name, exe, arguments, setup, launcher=True, until=COMPILER, old=False):
        said, reached = run(exe, arguments, until, launcher, logs / f"{name}.log")
        tools = re.findall(r"^Restoring (\S+)|^\[\d/6\] (\S+)(?!.*already there)", said, re.M)
        tools = [a or b for a, b in tools]
        first, last = ((setup / "portable" / file).is_file() for file in ("llvm-mingw/bin/clang++.exe", "mingit/usr/bin/bash.exe"))
        end = "\n".join(said.splitlines()[-60:])
        refused = not args.needs_compiler and last and "frippery.org" in end and re.search("403|Forbidden", end) is not None
        good = "network location" not in said and first and (reached or refused or old)
        result = "the compiler works" if reached and until == COMPILER else "broken off at the tools, as planned" if reached else "all tools but BusyBox, whose site refuses this machine" if refused else "STOPPED: " + " / ".join(said.splitlines()[-4:])[:600]
        print(f"{'ok   ' if good else 'WRONG'} {name}: {result}; tools installed now: {', '.join(tools) or 'none'}", flush=True)
        if not good:
            faults.append(name)
        return first

    def prepare(data):
        return ["--prepare", "--disc", image, "--data-dir", data, "--setup-dir", data / "cache/setup"]
    first = work / "from the launcher/recompdata"
    if args.to_the_end or args.fails_with:
        said, reached = run(new, prepare(first), r"$^" if args.fails_with else r"progress 1\.0 ", True, logs / "one setup.log", 6000)
        end, log = said.splitlines()[-6:], first / "logs/setup-error.log"
        good = reached if args.to_the_end else any(args.fails_with in line for line in end) and log.is_file() and args.fails_with in log.read_text(encoding="utf-8")
        print(f"{'ok   ' if good else 'WRONG'} {'set up to the end' if args.to_the_end else 'fails and says why'}, in {ascii(str(first))}. Its last lines:")
        print("\n".join("      " + ascii(line)[1:300] for line in end))
        sys.exit(not good)
    if not check(f"{marked}, --prepare", new, prepare(first), first / "cache/setup"):
        sys.exit(f"Not one tool was installed. The rest would show nothing. Logs: {logs}")
    beside = new.parent / "WrcRecompData/cache/setup"
    if not beside.exists() and (first / "cache/setup/portable").exists():
        shutil.copytree(first / "cache/setup/portable", beside / "portable")  # not 300 MB once more
    check(f"{marked}, double-click with a chosen disc", new, ["--disc", image], beside, launcher=False)
    for exe in args.over:
        name = exe.parent.name or exe.stem
        old = copy(exe, f"old/{name}")
        for short, how, until in (("half", "half of its tools", r"^\[3/6\]|Restoring ninja|\(ninja\)"), ("full", "up to its compiler", COMPILER)):
            data = work / f"{name} {short}/recompdata"
            if check(f"{name}, {how}", old, prepare(data), data / "cache/setup", until=until, old=True):
                check(f"over {name}, {how}", new, prepare(data), data / "cache/setup")
            shutil.rmtree(data.parent, ignore_errors=True)  # a gigabyte each
    print(f"logs: {logs}")
    if faults:
        sys.exit("Failed: " + ", ".join(faults))


if __name__ == "__main__":
    main()
