"""Take the vector unit programs from the player's disc, so that setup compiles them into the game.

usage: Vector-Programs.py --disc ISO --backend DIR --game SLOT
       Vector-Programs.py --backend DIR --game SLOT --built     after that build: note that the programs are in the game

The runner compiles a program of the second vector unit when the game first starts it, and interprets it until then. The setup drive through
Monte Carlo SS1 meets only the programs of that stage, so other rallies stuttered while theirs were compiled. Programs of the first
unit were always interpreted, unless they are in the build.

The boot program is packed, so nothing can be read from the disc directly. One second after power-on it lies unpacked in main memory,
with all vector programs in one table. This script starts the finished runner without a window for that second, cuts the programs out of
its memory and writes them to games/SLOT/vu0 and vu1, where port.sh compiles recorded programs. There are no programs in this file, only where
they lie: address of the first upload code, bytes, and addresses at which the game starts them (found by driving the first stage of all 15
rallies with the default car, on the Android version). Ten were not met there and have none; for every program the usual start and the places
behind each pause are added, where the game can go on with it.

Another edition of the game has its table elsewhere. There the script searches the memory for the programs and for every place where one can start,
after the way of tools/vectors.py in this author's Kaido Battle 2 Recomp. In the known edition it finds 444 of the 449
starts of the second unit, and more that the game may never use, so that edition keeps its list.

Exit code 3: files written, run port.sh once more and then this script with --built; a setup that is closed
before that gets 3 again. 0: nothing to do, or a game version that is not known here (it plays, only slower).
"""

import argparse
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

FRAMES, LIMIT = 60, 300
NOT_BUILT = " not built yet"  # behind the stamp until the game has been built with the programs
FIRST_TIME = 946_728_000  # 1 January 2000, earlier than anything recorded while playing
TABLE = (0x44FD14, 0x23D3C, "43484d4fb4d8bf11398663abfd03292eecdb035b9da4a66d0c60e51208d3208f")  # address, bytes, SHA-256
BASE = 0x454914  # 248 bytes that stay at the start of the second unit's memory; the others are loaded behind them, one at a time
VU1 = (
    (0x44FD14, 4072, "F8 148 790 B28 BD0 C78 D20 1060 1070 1080 1090"),
    (0x451794, 4744, ""),
    (0x452A54, 4016, "F8 148"),
    (0x453A54, 3712, "0 F8 108 3F8 928 9E0 A98 F38 F48 F68"),
    (0x454A54, 800, "108"),
    (0x454DD4, 704, "F8 108 340"),
    (0x4550D4, 3864, ""),
    (0x456054, 4016, ""),
    (0x457054, 4016, ""),
    (0x458054, 6784, "F8 108 158 190 228 748 B58 10B0 1328 15E0 1838"),
    (0x459B14, 4088, ""),
    (0x45AB54, 10376,
     "F8 108 178 1D8 1F0 208 220 238 250 268 280 298 2B0 2C8 2E0 2F8 310 328 340 358 388 DA8 E38 E80 EC8 F10 FA0 1500 1540 "
     "1618 16A8 1738 1CB0 1CF0 1D10 1F68"),
    (0x45D454, 7112,
     "F8 108 190 1A0 1C0 1E0 200 220 240 260 280 2A0 2C0 2E0 300 320 340 360 380 3A0 3C0 3E0 400 420 440 460 480 4A0 4C0 4E0 "
     "500 B58 B70 B90 BB0 BD0 BF0 C10 C30 C50 C70 C90 CB0 CD0 CF0 D10 11C0 1578 1620 16C8"),
    (0x45F094, 3944, ""),
    (0x460054, 1184, "F8 110 188 538"),
    (0x460554, 1128, ""),
    (0x460A14, 5064, "F8 108 1A0 1C0 220 240 2A0 2C0 320 340 3A0 3C0 420 440 4A0 4C0 DC8 E70 F18"),
    (0x461E14, 7600, ""),
    (0x463C14, 5688, "F8 1D8 1F0 208 220 238 250 268 280 298 2B0 2C8 2E0 310 328 340 358 388 8F0"),
    (0x465294, 6960, "F8 A08"),
    (0x466E14, 1072, "F8 108 170"),
    (0x467294, 3888, "F8 108 1A0 A20 AC8"),
    (0x468214, 6008, "F8 168 190 1B8 1E0 208 230 258 DA0 DB8 E10 1180 1228 12D0 17F0 1800 1820"),
    (0x4699D4, 3744, "F8 108 1A0 938 9E0 A88 B30 BD8"),
    (0x46A8D4, 3824, "F8 108 1C0 3A0"),
    (0x46B814, 3880, "108 1A8 6D0 9C0 A68 B10 BB8 C60"),
    (0x46C794, 5160, ""),
    (0x46DC14, 4008, "F8 108 188 1A0 1B8 1D0 1E8 200 218 628 640 9B0 A58 B00"),
    (0x46EC14, 3752, "108 188 640 940 9E8 A90 B38 BE0"),
    (0x46FB14, 1296, ""),
    (0x470054, 3968, "F8 108 140 1D0 9C8 A70 B18 BC0"),
    (0x4714D4, 9552, "80 F8 1D0 2E0 300 388 790 998 C18 C60 D58 E90 1098 1300 14F0 1718 1760 1810 19A0 19D0 19E0 19F0 1A00 1A10 1F88 1FB0 2390 23B8"),
)
# First unit: the block at 0x450D54, alone and with the one at 0x471014 on top. (block on top, file names: the key by which the runner finds it, start)
VU0 = (
    (None, ("E31336F43010B8DA_02A8", "F828A0A2A94ED26A_0580", "748DC0ED46D04707_05B8")),
    (0x471014, ("17D4B723996B2749_00C0", "3DAC7FDB0E4E20CC_0000")),
)
VU0_BASE = 0x450D54


def upload(memory, at):
    """The bytes that the upload codes at this address send, and where they go."""
    data, start = b"", None
    while True:
        code = struct.unpack_from("<I", memory, at)[0]
        target = (code & 0xFFFF) * 8
        if code >> 24 & 0x7F != 0x4A or (start is not None and target != start + len(data)):
            return start, data
        start = target if start is None else start
        size = (code >> 16 & 0xFF or 256) * 8
        data += memory[at + 4:at + 4 + size]
        at += 4 + size
        if struct.unpack_from("<I", memory, at)[0] >> 24 & 0x7F != 0x4A:
            at += 4     # the next code is aligned


def pauses(code, target):
    """The start of a program, and where it goes on after each end bit and its delay slot."""
    count = len(code) // 8
    return {target} | {target + (i + 2) * 8 for i in range(count - 2) if struct.unpack_from("<I", code, i * 8 + 4)[0] >> 30 & 1}


def programs(memory):
    """File name (unit/key_start) and code memory of every program; nothing for an unknown version."""
    address, size, digest = TABLE
    if len(memory) < address + size:
        raise ValueError("the memory of the game is incomplete")  # no sign of another version: the next setup tries again
    if hashlib.sha256(memory[address:address + size]).hexdigest() != digest:
        return search(memory)
    files, base = {}, upload(memory, BASE)[1]
    for at, size, starts in VU1:
        target, code = upload(memory, at)
        if target != len(base) or len(code) != size:
            raise ValueError(f"unexpected vector program at 0x{at:06X}")
        image = (base + code).ljust(16384, b"\0")
        for start in {int(s, 16) for s in starts.split()} | pauses(code, target):
            files[f"vu1/{at:016X}_{start:04X}.bin"] = image  # the tool works the key out from the code
    for top, names in VU0:
        image = upload(memory, VU0_BASE)[1].ljust(4096, b"\0")
        if top:
            code = upload(memory, top)[1]
            image = code + image[len(code):]
        files.update((f"vu0/{name}.bin", image) for name in names)
    return files


def is_data(code):
    """No instruction has the number of an upload code in the top byte of its upper half. Where one stands there, the first "code" was data, and it
    must not swallow the real one inside. From my WRC II Extreme Recomp (e15b7bb)."""
    return any(top & 0x7F == 0x4A for top in code[7::8])


def modules(memory):
    """Address, target and code of everything in the memory that looks like uploaded code."""
    at = 4  # the code is aligned to 8 bytes, so its upload code lies 4 bytes before that
    while at + 4 <= len(memory):
        code, = struct.unpack_from("<I", memory, at)
        if code >> 24 & 0x7F != 0x4A:
            at += 8
            continue
        target, data, first = (code & 0xFFFF) * 8, b"", at
        while at + 4 <= len(memory):
            code, = struct.unpack_from("<I", memory, at)
            size = (code >> 16 & 0xFF or 256) * 8
            if code >> 24 & 0x7F != 0x4A or (code & 0xFFFF) * 8 != target + len(data) or target + len(data) + size > 16384 or \
                    at + 4 + size > len(memory) or is_data(memory[at + 4:at + 4 + size]):
                break
            data += memory[at + 4:at + 4 + size]
            at += 4 + size
            if at + 4 <= len(memory) and struct.unpack_from("<I", memory, at)[0] >> 24 & 0x7F != 0x4A:
                at += 4
        if not data:
            at += 8
            continue
        at += (4 - at) % 8
        # Data can look like an upload code. In real code many instruction pairs do nothing in one half.
        idle = sum(low in (0x8000033C, 0x80000000) or up & 0x7FFFFFF == 0x2FF for low, up in struct.iter_unpack("<II", data))
        if idle > len(data) // 8 * 0.08:
            yield first, target, data


def entries(code, target):
    """Every place where a program can start: the head, and behind each end, jump and call. Tables of jumps are padded, so there
    the first instruction that does something counts as well."""
    pairs, found = list(struct.iter_unpack("<II", code)), {target}
    for i, (low, up) in enumerate(pairs):
        jump = not up >> 31 and low >> 25 in (0x20, 0x21, 0x24, 0x25)  # B, BAL, JR, JALR; with bit 31 the lower half is a number
        if not jump and not up >> 30 & 1:
            continue
        place = i + 2  # behind the instruction that still runs
        if place < len(pairs):
            found.add(target + place * 8)
        while place < len(pairs) and pairs[place] == (0x8000033C, 0x2FF):
            place += 1
        if place < len(pairs):
            found.add(target + place * 8)
    return found


def search(memory):
    """The same files as programs() for the second unit, without an address: for editions that are not in the table."""
    parts, files = list(modules(memory)), {}
    bases = {len(code): code for _, target, code in reversed(parts) if target == 0}
    for at, target, code in parts:
        if target and target in bases:  # loaded behind a block that stays at the start
            image = (bases[target] + code).ljust(16384, b"\0")
            for start in entries(code, target) | {0}:
                files[f"vu1/{at:016X}_{start:04X}.bin"] = image
    return files


def write(game, files):
    """The tool that compiles the programs sorts them by the time of their files, and of two copies of one program it takes the earlier.
    Fixed times that rise with the names give every setup the same program, whatever the order of writing or of the folder."""
    for number, name in enumerate(sorted(files)):
        path = game / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(files[name])
        when = FIRST_TIME + 2 * number  # two seconds, the coarsest step of a file system
        os.utime(path, (when, when))


def take():
    """3 when programs were written, 0 when there is nothing to do. A failure leaves no stamp, so the next setup tries again. Until the game is
    built with the programs the stamp says so and counts for nobody: a setup that was closed in between once left a game without them for good."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--disc", type=Path)
    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--game", required=True)
    parser.add_argument("--built", action="store_true")
    args = parser.parse_args()
    if not (args.disc or args.built):
        parser.error("--disc is missing")
    game = args.backend.resolve() / "games" / args.game
    runner = args.backend.resolve() / f"build/native-{args.game}/ps2run"
    if os.name == "nt":
        runner = runner.with_suffix(".exe")
    done = game / ".vector-programs"
    stamp = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    if args.built:
        if done.read_text(encoding="ascii") != stamp + NOT_BUILT:
            raise ValueError("no programs were waiting for a build")
        done.write_text(stamp, encoding="ascii")
        return 0
    if done.is_file() and done.read_text(encoding="ascii") == stamp:
        return 0
    with tempfile.TemporaryDirectory(dir=game) as folder:
        dump = Path(folder) / "memory.bin"
        env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("PS2_", "SDL_"))}
        env.update(PS2_GS="software", PS2_DUMP=str(dump), PS2_THREADS="0")
        with (Path(folder) / "run.log").open("wb") as log:
            subprocess.run([runner, "--disc", args.disc.resolve(), "--game-dir", folder, "--no-record", "--pal", "--frames", str(FRAMES)],
                           cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=LIMIT,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        files = programs(dump.read_bytes())
    write(game, files)
    done.write_text(stamp + NOT_BUILT if files else stamp, encoding="ascii")
    if not files:
        print("Vector programs: this version of the game is not known, they are compiled while playing.")
        return 0
    print(f"Vector programs: {len(files)} taken from the disc.", flush=True)
    return 3


def main():
    try:
        return take()
    except Exception as error:  # whatever it is: the setup goes on without these programs
        # Players send the output of the setup along. Other texts than our own would show their folders.
        reason = error if type(error) is ValueError else type(error).__name__
        print(f"Vector programs: they could not be taken from the disc and are compiled while playing ({reason}).", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
