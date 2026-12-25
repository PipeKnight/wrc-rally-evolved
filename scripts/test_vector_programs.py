"""The table of vector programs, and how they are put together, with made-up code."""

import hashlib
import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("vectors", Path(__file__).with_name("Vector-Programs.py"))
vectors = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vectors)


def upload(target, data):
    """Upload codes as the game has them: at most 256 instructions each."""
    out = b""
    for at in range(0, len(data), 2048):
        part = data[at:at + 2048]
        out += struct.pack("<I", 0x4A000000 | (len(part) // 8 & 255) << 16 | (target + at) // 8) + part + b"\0" * 4
    return out


class VectorPrograms(unittest.TestCase):
    def test_table(self):
        address, size, _ = vectors.TABLE
        self.assertEqual(len(vectors.VU1), 32)
        self.assertEqual(sum(len(starts.split()) for _, _, starts in vectors.VU1), 271)
        for at, length, starts in vectors.VU1:
            self.assertTrue(address <= at and at + length <= address + size and length % 8 == 0)
            for start in (int(s, 16) for s in starts.split()):
                self.assertTrue(start % 8 == 0 and start < 248 + length)

    def test_programs(self):
        memory = bytearray(0x4000)
        base, code = bytes(range(248)), bytearray(b"\x11" * 3000)
        struct.pack_into("<I", code, 5 * 8 + 4, 1 << 30)   # an end bit: the game can go on two instructions later
        for at in range(4, 3000, 8):
            if at != 5 * 8 + 4:
                struct.pack_into("<I", code, at, 0)
        first, over = b"\x22" * 2104, b"\x33" * 1192
        for at, data in ((0x100, upload(0, base)), (0x400, upload(248, bytes(code))), (0x1400, upload(0, first)), (0x2000, upload(0, over))):
            memory[at:at + len(data)] = data
        table = (0x100, 0x3000, hashlib.sha256(memory[0x100:0x3100]).hexdigest())
        with patch.multiple(vectors, TABLE=table, BASE=0x100, VU1=((0x400, 3000, "100"),), VU0_BASE=0x1400,
                            VU0=((None, ("A_0000",)), (0x2000, ("B_0000",)))):
            files = vectors.programs(bytes(memory))
            memory[0x3000] ^= 1
            self.assertEqual(vectors.programs(bytes(memory)), {})  # another version of the game
        starts = {name[-8:-4] for name in files if name.startswith("vu1/")}
        self.assertEqual(starts, {"00F8", "0100", f"{248 + 7 * 8:04X}"})
        image = next(data for name, data in files.items() if name.startswith("vu1/"))
        self.assertEqual(image, (base + bytes(code)).ljust(16384, b"\0"))
        self.assertEqual(files["vu0/A_0000.bin"], first.ljust(4096, b"\0"))
        self.assertEqual(files["vu0/B_0000.bin"], (over + first[1192:]).ljust(4096, b"\0"))


    def test_times_rise_with_the_names(self):
        files = {f"vu1/{n:016X}_0000.bin": bytes([n]) for n in (7, 2, 200, 31)} | {"vu0/A_0000.bin": b"a"}
        seen = []
        for order in (files, dict(reversed(files.items()))):
            with tempfile.TemporaryDirectory() as folder:
                vectors.write(Path(folder), order)
                seen.append([(path.relative_to(folder).as_posix(), path.read_bytes(), path.stat().st_mtime_ns)
                             for path in sorted(Path(folder).rglob("*.bin"), key=lambda path: path.stat().st_mtime_ns)])
        self.assertEqual(seen[0], seen[1])
        self.assertEqual([name for name, _, _ in seen[0]], sorted(files))
        self.assertEqual(len({when for _, _, when in seen[0]}), len(files))

if __name__ == "__main__":
    unittest.main()
