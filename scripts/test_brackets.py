"""Square brackets in the folder's path, as in "Games [PS2]": does CMake still know its compilers there, and does the achievements library find its files?

Uses the CMake of this computer, copied into such a folder, and compiles nothing."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CMAKE = shutil.which("cmake")


def ask(cmake, script, *more):
    run = subprocess.run([cmake, *more, "-P", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", check=False)
    return run.returncode, run.stdout.strip()


@unittest.skipUnless(CMAKE, "needs CMake")
class Brackets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name).resolve() / "Games [PS2] \u0141"
        self.top.mkdir()

    def script(self, text):
        file = self.top.parent / "ask.cmake"
        file.write_text(text, encoding="utf-8")
        return file

    @unittest.skipIf(os.name == "nt", "on Windows the tools and the build lie outside of such folders (BuildDirectory in WrcRecomp.cs)")
    def test_cmake_knows_its_compilers(self):
        code, said = ask(CMAKE, self.script('message("${CMAKE_COMMAND}|${CMAKE_ROOT}")\n'))
        self.assertEqual(code, 0, said)
        command, root = map(Path, said.split("|"))
        copy = self.top / "cmake"
        shutil.copytree(root / "Modules", copy / "share" / root.name / "Modules")
        (copy / "bin").mkdir()
        shutil.copy(command, copy / "bin")
        if not root.name.startswith("cmake-"):
            self.skipTest(f"this CMake keeps its files in {root.name}")
        count = self.script("include(CMakeCompilerIdDetection)\ncompiler_id_detection(text CXX ID_STRING)\n"
                            'string(REGEX MATCHALL "COMPILER_ID \\"[A-Za-z]+\\"" all "${text}")\nmessage("${CMAKE_ROOT}|${all}")\n')
        code, before = ask(copy / "bin" / command.name, count)
        self.assertEqual(code, 0, before)
        self.assertIn("[PS2]", before.split("|")[0])  # it did use the copy
        self.assertNotIn("Clang", before.split("|")[1], "CMake itself can do it now: the repair is not needed any more")
        command_line = ["bash", "-euc", 'source "$TEST_SOURCE"; linux_sdk_brackets "$TEST_CMAKE" repair; linux_sdk_brackets "$TEST_CMAKE"']
        source = ROOT / "scripts" / "LinuxPortableTools.sh"
        run = subprocess.run(command_line, env={**os.environ, "TEST_SOURCE": str(source), "TEST_CMAKE": str(copy)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        self.assertEqual(run.returncode, 0, run.stdout)
        code, after = ask(copy / "bin" / command.name, count)
        self.assertEqual(code, 0, after)
        self.assertIn('"Clang"', after.split("|")[1])

    def test_the_achievements_library_finds_its_files(self):
        patch, = (ROOT / "patches").glob("*-brackets.patch")
        lines = [line[1:] for line in patch.read_text(encoding="utf-8").split("\n") if line.startswith("+") and not line.startswith("+++")]
        for folder in ("api", "client", "runtime", "util", "hash"):
            (self.top / "src" / folder).mkdir(parents=True)
            (self.top / "src" / folder / f"{folder}.c").touch()
        text = "\n".join(lines) + '\nmessage("${files}")\n'
        code, said = ask(CMAKE, self.script(text), f"-Dsrc={self.top.as_posix()}")
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(re.findall(r"(\w+)\.c\b", said)), ["api", "client", "hash", "runtime", "util"])


if __name__ == "__main__":
    unittest.main()
