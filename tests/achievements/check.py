"""Test the client from the mounted package without game files or an account."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zipfile


def fixture(path):
    # Minimal ISO9660 directory for the PS2 hash reader.
    data = bytearray(32 * 2048)

    def record(sector, size, name, directory=False):
        length = 33 + len(name) + (len(name) % 2 == 0)
        row = bytearray(length)
        row[0] = length
        for offset, value in [(2, sector), (10, size)]:
            row[offset:offset+8] = struct.pack("<I", value) + struct.pack(">I", value)
        row[25] = 2 if directory else 0
        row[28:33] = bytes([1, 0, 0, 1, len(name)])
        row[33:33+len(name)] = name
        return row

    def put(sector, payload, offset=0):
        pos = sector * 2048 + offset
        data[pos:pos+len(payload)] = payload

    root = record(20, 2048, b"\0", True)
    conf = b"BOOT2 = cdrom0:\\TEST_123.45;1\r\n"
    dummy = b"\x7fELF" + bytes(2044)
    put(16, b"\x01CD001\x01")
    put(16, b"\0\x08\x08\0", 128)
    put(16, root, 156)
    put(17, b"\xffCD001\x01")
    put(20, root + record(20, 2048, b"\1", True) +
        record(21, len(conf), b"SYSTEM.CNF;1") + record(22, len(dummy), b"TEST_123.45;1"))
    put(21, conf)
    put(22, dummy)
    path.write_bytes(data)


def check(support):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        with zipfile.ZipFile(support / "backend.zip") as archive:
            header, = [name for name in archive.namelist() if name.endswith("/runtime/include/ps2/system.hpp")]
            prefix = header.split("runtime/include/")[0]
            for name in archive.namelist():
                if name.startswith(prefix + "runtime/include/"):
                    archive.extract(name, work)
        source = work / prefix
        patch, = (support / "patches").glob("*-achievements.patch")
        subprocess.run(["git", "apply", "--no-index", "--include=host/ra*",
                        "--include=host/achievements_memory.hpp", "--include=runtime/include/ps2/system.hpp",
                        str(patch)], cwd=source, env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(work)), check=True)
        fixture(work / "fixture.iso")
        build = work / "build"
        subprocess.run(["cmake", "-S", str(Path(__file__).resolve().parent), "-B", build,
                        "-G", "Ninja", "-DBACKEND=" + str(source), "-DCMAKE_BUILD_TYPE=Debug"], check=True)
        subprocess.run(["cmake", "--build", build, "-j3"], check=True)
        subprocess.run(["ctest", "--test-dir", build, "--output-on-failure", "--timeout", "45"], check=True)


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())