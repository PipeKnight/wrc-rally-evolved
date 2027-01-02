"""The table of vector programs, and how they are put together, with made-up code."""

import hashlib
import importlib.util
import io
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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


    def test_search_in_an_unknown_edition(self):
        nothing, end, jump = (0x8000033C, 0x2FF), (0x8000033C, 0x400002FF), (0x40000010, 0x2FF)
        def made(*pairs):
            return b"".join(struct.pack("<II", *pair) for pair in pairs)
        base = made(*[nothing] * 31)
        code = made((1, 2), end, nothing, (3, 4), jump, (5, 6), nothing, nothing, (7, 8), (9, 0x80000000), *[nothing] * 300)
        memory = bytearray(0x4000)
        for at, data in ((0x104, upload(0, base)), (0x40C, upload(248, code)), (0x2004, upload(800, code)), (0x3004, upload(0, b"\x11" * 64))):
            memory[at:at + len(data)] = data
        files = vectors.programs(bytes(memory) + bytes(0x480000))
        #  0: the block at the start; 248: the head; +3: behind the end; +6: behind the jump; +8: the first instruction there that does something
        self.assertEqual({name[-8:-4] for name in files}, {"0000"} | {f"{248 + n * 8:04X}" for n in (0, 3, 6, 8)})
        self.assertEqual(set(files.values()), {(base + code).ljust(16384, b"\0")})

    def test_data_does_not_hide_the_module_behind_it(self):
        nothing = struct.pack("<II", 0x8000033C, 0x2FF)
        base, code = nothing * 31, struct.pack("<II", 1, 2) + nothing * 40
        memory = bytearray(0x4000)
        memory[0x104:0x104 + len(upload(0, base))] = upload(0, base)
        memory[0x40C:0x40C + len(upload(248, code))] = upload(248, code)
        memory[0x404:0x408] = struct.pack("<I", 0x4A100000)  # looks like an upload of 16 instructions, but the real one lies inside
        self.assertEqual({image for image in vectors.search(bytes(memory)).values()}, {(base + code).ljust(16384, b"\0")})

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

    def run_step(self, start, programs=None):
        """main() with start() in place of the game: exit code, output, and whether the stamp was written."""
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder) / "games/made-up"
            game.mkdir(parents=True)
            said, failed = io.StringIO(), io.StringIO()
            arguments = ["Vector-Programs.py", "--disc", str(Path(folder) / "disc.iso"), "--backend", folder, "--game", "made-up"]
            with patch.object(vectors.sys, "argv", arguments), patch.object(vectors.subprocess, "run", start), \
                    patch.object(vectors, "programs", programs or vectors.programs), redirect_stdout(said), redirect_stderr(failed):
                code = vectors.main()
            self.assertEqual(list(game.glob("tmp*")), [])
            self.assertNotIn(folder, said.getvalue() + failed.getvalue())
            return code, said.getvalue(), failed.getvalue(), (game / ".vector-programs").is_file()

    def test_failures_end_with_one_sentence(self):
        def fails(error):
            def start(*_, **__):
                raise error
            return start

        def memory(size):
            return lambda *_, env, **__: Path(env["PS2_DUMP"]).write_bytes(b"\0" * size)

        for name, start, programs in (
                ("exit code", fails(subprocess.CalledProcessError(5, ["C:/Users/someone/ps2run.exe"])), None),
                ("time limit", fails(subprocess.TimeoutExpired(["C:/Users/someone/ps2run.exe"], 300)), None),
                ("no start", fails(PermissionError(13, "denied", "C:/Users/someone/ps2run.exe")), None),
                ("no memory file", lambda *_, **__: None, None),
                ("empty memory file", memory(0), None),
                ("short memory file", memory(0x1000), None),
                ("unexpected data", memory(0x1000), fails(IndexError("C:/Users/someone")))):
            with self.subTest(name):
                code, said, failed, stamped = self.run_step(start, programs)
                self.assertEqual((code, said, stamped), (1, "", False))
                self.assertRegex(failed, r"\AVector programs: [^\n]*compiled while playing \([^\n]*\)\.\n\Z")
                self.assertNotIn("someone", failed)

    def test_success_and_unknown_version(self):
        def start(*_, env, **__):
            Path(env["PS2_DUMP"]).write_bytes(b"\0")

        code, said, failed, stamped = self.run_step(start, lambda _: {"vu1/A_0000.bin": b"a"})
        self.assertEqual((code, failed, stamped), (3, "", True))
        self.assertIn("1 taken from the disc", said)
        code, said, failed, stamped = self.run_step(start, lambda _: {})
        self.assertEqual((code, failed, stamped), (0, "", True))
        self.assertIn("not known", said)

    def test_a_setup_that_is_closed_before_the_build_gets_the_programs_again(self):
        with tempfile.TemporaryDirectory() as folder:
            game = Path(folder) / "games/made-up"
            game.mkdir(parents=True)

            def step(*more):
                arguments = ["Vector-Programs.py", "--backend", folder, "--game", "made-up", *more]
                with patch.object(vectors.sys, "argv", arguments), patch.object(vectors, "programs", lambda _: {"vu1/A_0000.bin": b"a"}), \
                        patch.object(vectors.subprocess, "run", lambda *_, env, **__: Path(env["PS2_DUMP"]).write_bytes(b"\0")), \
                        redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    return vectors.main()

            self.assertEqual(step("--built"), 1)  # nothing was taken yet
            # A folder of 1.0.4 that was closed there: programs and note are in place, the game was never built with them. The note is the checksum
            # of that version's script, so it does not count here, whatever the folder is called.
            (game / ".vector-programs").write_text("e99808c6d7222d353f82b3b057181b501556e31d19d9fb85ff83615cb1445a82", encoding="ascii")
            self.assertEqual(step("--disc", "disc.iso"), 3)
            (game / ".vector-programs").unlink()
            self.assertEqual([step("--disc", "disc.iso") for _ in range(2)], [3, 3])  # closed after the first
            self.assertEqual([step("--built"), step("--disc", "disc.iso")], [0, 0])

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "AppRun is for Linux and macOS")
    def test_the_linux_setup_builds_them_in_after_an_interruption(self):
        """The lines of AppRun around the second build, with a made-up build and a made-up step beside the real order of calls."""
        script = (Path(__file__).parent / "AppRun").read_text(encoding="utf-8")
        first = script[script.index('if (( ! direct )) && [[ -f "$runner.first" ]]'):].split("\n")[0]
        second = script[script.index("    code=0\n    python3 -B"):script.index("    warm_options=()")]
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder)
            (top / "scripts").mkdir()
            (top / "scripts/port.sh").write_bytes(b'#!/usr/bin/env bash\necho build >>calls\nif [[ -n "${CUT:-}" ]]; then echo half >runner; kill -KILL $PPID; fi\necho whole >runner\n')
            (top / "scripts/port.sh").chmod(0o755)
            (top / "Vector-Programs.py").write_bytes(b'import pathlib, sys\ns = pathlib.Path("stamp")\nif "--built" in sys.argv: s.write_text("built")\n'
                                                     b'elif not s.exists() or s.read_text() != "built": s.write_text("waits"); sys.exit(3)\n')
            (top / "runner").write_bytes(b"first\n")
            (top / "runner").chmod(0o755)
            (top / "run.sh").write_bytes(("set -euo pipefail\ndirect=0 mode=play steps= support=. backend=. slot=x disc=d runner=./runner\n" + first + "\ncat runner >>calls\n" + second).encode())
            for cut in ("1", "", ""):
                subprocess.run(["bash", "run.sh"], cwd=folder, env=dict(os.environ, CUT=cut), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            self.assertEqual((top / "calls").read_text().split(), ["first", "build", "first", "build", "whole"])
            self.assertEqual([(top / "runner").read_text(), (top / "stamp").read_text()], ["whole\n", "built"])


if __name__ == "__main__":
    unittest.main()
