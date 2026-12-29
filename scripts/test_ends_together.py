"""Whoever ends only WrcRecomp.exe, for example in the Task Manager, ends the setup or the game behind it too. On Windows the part of WrcRecomp.cs that
does this is compiled into a small program of its own."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

SOURCE = (Path(__file__).resolve().parent / "WrcRecomp.cs").read_text(encoding="utf-8-sig")
PROGRAM = """using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
internal static class Program {
%s
    private static void Main(string[] args) {
        if (args.Length == 2) {
            if (args[1] != "loose") TieTogether();
            var child = Process.Start(new ProcessStartInfo(System.Reflection.Assembly.GetExecutingAssembly().Location, "child") {UseShellExecute = false});
            File.WriteAllText(args[0], child.Id + "\\n");
            if (args[1] == "done") EndTogether(false);  // as after a game that has ended by itself
            if (args[1] == "done" || args[1] == "kept") return;
        }
        System.Threading.Thread.Sleep(60000);
    }
}"""


class EndsTogether(unittest.TestCase):
    def test_tied_before_anything_is_started(self):
        run = SOURCE[SOURCE.index("private static int Run("):]
        self.assertLess(run.index("TieTogether();"), run.index("RunProcess("))
        self.assertGreater(run.index("TieTogether();"), run.index("InstallSupport(data)"))

    def test_an_editor_stays_open_after_the_game(self):
        run = SOURCE[SOURCE.index("private static int RunProcess("):]
        self.assertLess(run.index("process.WaitForExit();"), run.index("EndTogether(false);"))
        self.assertLess(run.index("EndTogether(false);"), run.index("return process.ExitCode;"))
        self.assertEqual(SOURCE.count("= RunProcess(") + SOURCE.count("return RunProcess(") + SOURCE.count("(RunProcess("), 2)  # each start of the EXE uses one of them

    @unittest.skipUnless(os.name == "nt", "job objects of Windows")
    def test_what_it_started_ends_with_it(self):
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        block = SOURCE[SOURCE.index("    [DllImport(\"kernel32.dll\", CharSet = CharSet.Unicode)]\n    private static extern IntPtr CreateJobObject".replace("\n", "\r\n" if "\r\n" in SOURCE else "\n")):
                       SOURCE.index("    [STAThread]")]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            folder = Path(folder)
            (folder / "program.cs").write_text(PROGRAM % block, encoding="utf-8")
            compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            subprocess.run([compiler, "/nologo", f"/out:{folder / 'program.exe'}", folder / "program.cs"], check=True, stdin=subprocess.DEVNULL)
            # loose shows that the test can see a program that goes on, kept that letting go is needed: tied and kept end the child, done leaves it
            for how, ends in (("tied", True), ("loose", False), ("kept", True), ("done", False)):
                note = folder / how
                first = subprocess.Popen([folder / "program.exe", note, how], stdin=subprocess.DEVNULL)
                end = time.monotonic() + 60
                while not (note.is_file() and note.read_text().endswith("\n")):
                    self.assertLess(time.monotonic(), end)
                    time.sleep(0.1)
                child = kernel.OpenProcess(0x100001, False, int(note.read_text()))
                if how in ("kept", "done"):
                    first.wait(60)
                first.kill()
                first.wait()
                self.assertEqual(not child or kernel.WaitForSingleObject(child, 5000) == 0, ends, how)  # no handle: it had ended before
                kernel.TerminateProcess(child, 1)


if __name__ == "__main__":
    unittest.main()
