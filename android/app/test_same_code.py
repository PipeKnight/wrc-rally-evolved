"""py -m unittest test_same_code, in this folder. Made-up programs only."""
import struct
import unittest
from same_code import compare


def elf(code, text, entry=0x100000, extra=0):
    body = code + text
    head = b"\x7fELF\x01\x01\x01".ljust(16, b"\0") + struct.pack("<HHIIIIIHHHHHH", 2, 8, 1, entry, 52, 0, 0, 52, 32, 1, 0, 0, 0)
    return head + struct.pack("<8I", 1, 84, 0x100000, 0x100000, len(body), len(body) + extra, 7, 16) + body


UNITS = [(0x100000, 64)]


class Test(unittest.TestCase):
    def test_texts(self): self.assertTrue(compare(elf(b"a" * 64, b"Rolling"), elf(b"a" * 64, b"KATOK  "), UNITS)[0])
    def test_same(self): self.assertTrue(compare(elf(b"a" * 64, b"x"), elf(b"a" * 64, b"x"), UNITS)[0])
    def test_code(self): self.assertFalse(compare(elf(b"a" * 64, b"x"), elf(b"a" * 63 + b"b", b"x"), UNITS)[0])
    def test_length(self): self.assertFalse(compare(elf(b"a" * 64, b"x"), elf(b"a" * 64, b"xy"), UNITS)[0])
    def test_memory(self): self.assertFalse(compare(elf(b"a" * 64, b"x"), elf(b"a" * 64, b"x", extra=4), UNITS)[0])
    def test_entry(self): self.assertFalse(compare(elf(b"a" * 64, b"x"), elf(b"a" * 64, b"x", entry=0x100008), UNITS)[0])
    def test_no_program(self): self.assertRaises(ValueError, compare, b"MZ", b"MZ", UNITS)


if __name__ == "__main__":
    unittest.main()
