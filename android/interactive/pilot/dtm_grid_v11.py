"""Prepare only the private DTM 16-lap grid for TOCA 2's translated Android runtime."""
import argparse
import hashlib
from pathlib import Path
import struct


SOURCE = "c00b4775da7f5f20d6e92aedbe6794d13481f164ebd0ad94ee7170e532fd41a3"
TARGET = "e2e6a02bca1840f0ea5d13b8aad4161b860daf55cbcd40f84d209249db5d51e4"


def convert(data):
    # State versions are local to each backend. Never apply this to another save,
    # including a TOCA 3 v12 or an unmodified upstream v11.
    if hashlib.sha256(data).hexdigest() != SOURCE:
        raise ValueError("expected the original 16-lap DTM checkpoint at field 8000")
    vu = data.rindex(b"vu".ljust(8, b"\0"), 33554432) + 8
    if data[vu:vu + 4] != bytes(4):
        raise ValueError("the translated RD2 vector-2.patch cannot restore a pending VU0 wait")
    out = bytearray(data[:8] + struct.pack("<I", 11) + data[12:vu] + data[vu + 4:])

    # The pilot saved buffered block flags and early envelopes. RD2 reconstructs
    # the flags from SPU2 RAM and has no register preview. Check both assumptions.
    ram = out.rindex(b"spu2".ljust(8, b"\0")) + 12
    start = ram + 2 * 1024 * 1024
    for core in range(2):
        flags = start + 24 * 188  # Voice[24], two block indices at offset 40
        expected = bytes(
            out[ram + 2 * (block & 0xfffff) + 1] & 1
            for voice in range(24)
            for block in struct.unpack_from("<II", out, start + voice * 188 + 40)
        )
        if out[flags:flags + 48] != expected:
            raise ValueError(f"core {core}: buffered flags differ from sound RAM")
        del out[flags:flags + 48]
        transfers = flags + 12 + 16 + 1 + 2048 + 8
        count, = struct.unpack_from("<I", out, transfers)
        early = transfers + 4 + count * 12 + 1024  # DMA queue and registers
        if any(out[early + 20:early + 24 * 21:21]):
            raise ValueError(f"core {core}: an early envelope is active")
        del out[early:early + 24 * 21]
        start = early
    if out[start + 15:start + 23] != b"iopio\0\0\0" or hashlib.sha256(out).hexdigest() != TARGET:
        raise ValueError("unexpected converted checkpoint layout")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = convert(args.original.read_bytes())
    with args.output.open("xb") as file:
        file.write(result)
    if args.output.read_bytes() != result:
        raise IOError("checkpoint write failed")
    print(f"{TARGET}  {args.output.name} ({len(result)} bytes)")
