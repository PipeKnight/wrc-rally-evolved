"""The last lines of a failed setup name the reason, the first error of the build and a program that was stopped. The same is in a new .log."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent
HARNESS = r"""
using System;
static class Test {
    static int Main(string[] a) {
        if (a[0] == "code") { Console.Write(SetupError.Stopped(Int32.Parse(a[1]), "tool.exe")); return 0; }
        var lines = SetupError.Lines(a[0], a[1], DateTime.UtcNow.AddSeconds(Int32.Parse(a[2])), 3);
        SetupError.Write(a[1], "WRC 1.0", lines);
        Console.OutputEncoding = System.Text.Encoding.UTF8;
        foreach (string line in lines) Console.WriteLine(line);
        return 0;
    }
}
"""


class SetupErrorTests(unittest.TestCase):
    def test_the_launcher_ends_with_it(self):
        text = (SCRIPTS / "WrcRecomp.cs").read_text(encoding="utf-8-sig")
        self.assertIn("SetupError.Lines(", text)
        self.assertIn("SetupError.cs", (SCRIPTS / "New-WindowsPreview.ps1").read_text(encoding="utf-8-sig"))


@unittest.skipUnless(os.name == "nt", "the Windows EXE")
class SetupErrorOnWindowsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.space = tempfile.TemporaryDirectory(prefix="Jos\u00e9 \u0141 ", ignore_cleanup_errors=True)  # a name that no single old code page holds
        cls.folder = Path(cls.space.name)
        cls.program = cls.folder / "harness.exe"
        source = cls.folder / "harness.cs"
        source.write_text(HARNESS)
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([compiler, "/nologo", f"/out:{cls.program}", SCRIPTS / "SetupError.cs", source], check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):
        cls.space.cleanup()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=self.folder))
        self.setup, self.logs = self.work / "setup", self.work / "logs"
        self.logs.mkdir()
        self.runner = self.setup / "backend-abc/build/native-game/ps2run.exe"
        self.runner.parent.mkdir(parents=True)

    def said(self, since=-60):
        out = subprocess.run([self.program, self.setup, self.logs, str(since)], stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout.decode("utf-8").splitlines()
        self.assertEqual((self.logs / "setup-error.log").read_text(encoding="utf-8").splitlines()[2:2 + len(out)], out)
        return out

    def launch(self, reason):
        (self.logs / "last-launch-error.txt").write_text(f"time\nPrepare\n{reason}\nat line 1\n", encoding="utf-8")

    def test_reason_and_first_error(self):
        self.launch("Native runner build failed.")
        (self.logs / "last-build-error.txt").write_text("Build exit code 1\nx.cpp:1: error: \u00f1\nlast line\n", encoding="utf-8")
        self.assertEqual(self.said(), ["The setup stopped: Native runner build failed.", "The first error of the build: x.cpp:1: error: \u00f1"])
        self.assertIn("last line", (self.logs / "setup-error.log").read_text(encoding="utf-8"))

    def test_an_old_reason_is_not_told_again(self):
        self.launch("of last week")
        self.assertEqual(self.said(since=3600), ["The setup stopped: it ended with code 3 before it could write down a reason."])

    def test_a_program_that_may_not_start_is_named(self):
        self.launch("Native runner build failed.")
        shutil.copyfile(self.program, self.runner)
        self.assertEqual(len(self.said()), 1)  # it may start
        subprocess.run(["icacls", self.runner, "/deny", "*S-1-1-0:(X)"], check=True, stdin=subprocess.DEVNULL, capture_output=True)
        lines = self.said()
        self.assertEqual(len(lines), 2)
        self.assertIn(r"Windows refused to start backend-abc\build\native-game\ps2run.exe (error 5", lines[1])

    def test_a_program_that_was_removed(self):
        self.launch("Native runner build failed.")
        (self.logs / "last-build-error.txt").write_text("Build exit code 0\n\nlast line\n")
        self.assertIn("ps2run.exe is gone", self.said()[-1])

    def test_words_for_security_programs(self):
        def words(code):
            return subprocess.run([self.program, "code", str(code)], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True).stdout
        self.assertIn("virus scanner on this computer stopped tool.exe", words(225))
        self.assertIn("Smart App Control, stopped tool.exe (Windows error 4551)", words(4551))
        self.assertEqual(words(2), "")
        for code in (5, 225, 1260, 4551):
            self.assertNotRegex(words(code).lower(), "disable|turn off|switch off|exception")


if __name__ == "__main__":
    unittest.main()
