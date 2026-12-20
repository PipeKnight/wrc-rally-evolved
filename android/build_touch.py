"""Build the freestanding touch module for two Android ABIs without a sysroot."""
import argparse
from pathlib import Path
import struct
import subprocess as sp
import tempfile

SOURCE = Path(__file__).with_name("touch.c")
ABIS = {"arm64-v8a": ("aarch64", 183), "x86_64": ("x86_64", 62)}


def verify(path, machine):
    raw = path.read_bytes()
    if raw[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<HH", raw, 16) != (3, machine):
        raise ValueError("Expected a little-endian 64-bit ELF shared library for this ABI")
    offset, = struct.unpack_from("<Q", raw, 32)
    size, count = struct.unpack_from("<HH", raw, 54)
    loads = 0
    for i in range(count):
        kind, flags, off, addr, _, _, _, align = struct.unpack_from("<IIQQQQQQ", raw, offset+i*size)
        if kind == 1:
            loads += 1
            if align < 16384 or (off-addr) % 16384 or flags & 3 == 3:
                raise ValueError("Invalid load segment")
    if not loads:
        raise ValueError("No load segments")
    return loads


def build(llvm, out):
    ext = ".exe" if (llvm/"clang.exe").exists() else ""
    for abi, (arch, machine) in ABIS.items():
        dest = out/abi
        dest.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=dest) as work:
            obj = Path(work)/"pad.o"
            lib = Path(work)/"libps2touch.so"
            sp.run([llvm/("clang"+ext), "--target="+arch+"-linux-android28",
                    "-Wall", "-Wextra", "-Werror", "-fPIC", "-ffreestanding", "-fvisibility=hidden",
                    "-O2", "-c", SOURCE, "-o", obj], check=True)
            sp.run([llvm/("ld.lld"+ext), "-shared", "--no-undefined", "-soname", lib.name,
                    "-z", "max-page-size=16384", "-z", "noexecstack", obj, "-o", lib], check=True)
            print(abi, verify(lib, machine), "aligned segments")
            lib.replace(dest/lib.name)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("llvm_bin", type=Path)
    cli.add_argument("out", type=Path)
    opts = cli.parse_args()
    build(opts.llvm_bin.resolve(), opts.out.resolve())
