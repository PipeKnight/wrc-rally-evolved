"""List every place where a VU1 program can start in a game's boot program, as input for vurecomp.

Usage: python vector_starts.py BOOT OUT_DIR [RECORDED_DIR...]

A game uploads its vector code with VIF MPG commands. Where the code lies unpacked in the boot program, the uploads can be read
there, and no car, track or weather has to be driven to meet a program. Each start becomes one 16 KiB file NUMBER_ENTRY.bin with
the module in place, like a file of PS2_VU_RECORD; vurecomp makes its own key from the code. Recordings named after OUT_DIR
are compared with the list. Not found this way: packed modules, code outside the boot program, and a start in one module that runs
on into the rest of another. BOOT and OUT_DIR are game data: keep both out of Git.
"""
from pathlib import Path
import struct
import sys

SIZE = 16384


def uploads(data):
    """Runs of MPG commands that follow each other: lists of (address in VU memory, offset in the file, bytes)."""
    def command(at):
        if at + 4 > len(data):
            return None
        word, = struct.unpack_from("<I", data, at)
        count, to = ((word >> 16 & 255) or 256) * 8, (word & 0xFFFF) * 8
        return (to, at + 4, count) if word >> 24 & 127 == 0x4A and to + count <= SIZE and at + 4 + count <= len(data) else None

    at, end = 0, len(data) & ~3
    while at < end:
        first = command(at) if at & 7 == 4 else None          # the code itself is aligned to 8 bytes
        if not first:
            at += 4
            continue
        run, here = [], at
        while (one := command(here)):
            run.append(one)
            here = one[1] + one[2]
            for _ in range(4):                                # VIF NOPs in between
                if data[here:here + 4] == bytes(4):
                    here += 4
        yield run
        at = here


def is_code(data, run):
    """One module without a gap, and enough NOPs in either half of the instruction pairs to be vector code."""
    if any(b[0] != a[0] + a[2] for a, b in zip(run, run[1:])):
        return False
    pairs = [struct.unpack_from("<II", data, o + i) for _, o, n in run for i in range(0, n, 8)]
    return sum(low in (0x8000033C, 0x80000000) or up & 0x7FFFFFF == 0x2FF for low, up in pairs) > len(pairs) * .08


def starts(code, low, high):
    """The head of the module, branch targets, and the places after an end, an unconditional jump or a call."""
    found = set(range(low, min(low + 0x48, high), 8))         # a table of jumps often stands there
    for pc in range(low, high, 8):
        lower, upper = struct.unpack_from("<II", code, pc)
        if upper >> 31:                                       # the lower word is a number
            continue
        op, step = lower >> 25, lower & 0x7FF
        if op in (0x20, 0x21) or 0x28 <= op <= 0x2F:
            found.add((pc + 8 + (step - ((step & 0x400) << 1)) * 8) % SIZE)
        if upper >> 30 & 1 or op in (0x20, 0x21, 0x24, 0x25):
            found.add(pc + 16)
    return {a for a in found if low <= a < high and code[a:a + 8] != bytes(8)}


def modules(data):
    runs = [r for r in uploads(data) if is_code(data, r)]
    small = [r for r in runs if r[0][0] > 0]                  # code beside a module that begins at 0
    for run in runs:
        low, high = run[0][0], run[-1][0] + run[-1][2]
        code = bytearray(SIZE)
        for other in [r for r in small if r is not run and r[0][0] >= high and low == 0] + [run]:
            for to, at, count in other:
                code[to:to + count] = data[at:at + count]
        yield bytes(code), low, high, starts(code, low, high)


def main(boot, out, *recorded):
    out = Path(out)
    out.mkdir(parents=True)                                   # never mixes two lists
    found = list(modules(Path(boot).read_bytes()))
    for number, (code, low, high, entries) in enumerate(found):
        print(f"module {number}: {low:#x} to {high:#x}, {len(entries)} starts")
        for entry in entries:
            (out / f"{number:016X}_{entry:04X}.bin").write_bytes(code)
    print(len(found), "modules,", sum(len(m[3]) for m in found), "starts")
    files = sorted(f for folder in recorded for f in Path(folder).glob("*.bin"))
    missing = []
    for file in files:
        code, entry = file.read_bytes(), int(file.stem.rsplit("_", 1)[1], 16)
        if not any(entry in m[3] and m[0][entry:entry + 40] == code[entry:entry + 40] for m in found):
            missing.append(file.stem)
    if files:
        print(len(files) - len(missing), "of", len(files), "recordings are in the list; not:", *missing or ["none"])


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
