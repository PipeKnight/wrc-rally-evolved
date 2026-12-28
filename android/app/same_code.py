"""Can another edition's boot program run with a translation that exists already?
usage: same_code.py OLD.elf NEW.elf GENERATED      (GENERATED: the folder with table.cpp that eerecomp made from OLD.elf)
It can when both load to the same places and nothing differs inside the translated units. Then a row in game.hpp is enough and the app does not grow.
Differences outside the units are data, such as texts. All three are game data or made from it: keep them out of Git."""
from pathlib import Path
import re
import struct
import sys


def segments(data):
    if data[:6] != b"\x7fELF\x01\x01":
        raise ValueError("not a 32-bit little-endian ELF")
    at, = struct.unpack_from("<I", data, 28)
    size, count = struct.unpack_from("<HH", data, 42)
    rows = [struct.unpack_from("<8I", data, at + i * size) for i in range(count)]
    return struct.unpack_from("<I", data, 24)[0], [(v, data[o:o + f], m) for kind, o, v, _, f, m, _, _ in rows if kind == 1]


def compare(old, new, units):
    """(may the translation serve, why)"""
    (entry, a), (other, b) = segments(old), segments(new)
    if entry != other or [(v, len(d), m) for v, d, m in a] != [(v, len(d), m) for v, d, m in b]:
        return False, "other entry, addresses or lengths"
    changed = [v + i for (v, x, _), (_, y, _) in zip(a, b) if x != y for i in range(len(x)) if x[i] != y[i]]
    inside = [p for p in changed if any(start <= p < start + size for start, size in units)]
    if inside:
        return False, f"{len(inside)} of {len(changed)} changed bytes lie in translated units, the first at {inside[0]:#x}"
    return True, f"{len(changed)} changed bytes, none in the {len(units)} translated units" + (f", from {changed[0]:#x} on" if changed else "")


def units(folder):
    found = re.findall(r"\{0x([0-9A-F]{8})u, (\d+)u, &unit_", (Path(folder) / "table.cpp").read_text())
    if not found:
        raise ValueError("no units in table.cpp")
    return [(int(a, 16), int(n)) for a, n in found]


if __name__ == "__main__":
    same, why = compare(Path(sys.argv[1]).read_bytes(), Path(sys.argv[2]).read_bytes(), units(sys.argv[3]))
    print("the same translation serves both:" if same else "needs a translation of its own:", why)
    sys.exit(not same)
