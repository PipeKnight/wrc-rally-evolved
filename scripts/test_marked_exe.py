"""Windows marks a program that a browser saved. .NET then refuses to load it by its path, and the setup, which takes its tool check out of the EXE, ended
with "An attempt was made to load an assembly from a network location". Taken as bytes, the same program has no such mark."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

SCRIPTS = Path(__file__).resolve().parent


class MarkedExeTests(unittest.TestCase):
    def test_the_exe_is_taken_as_bytes(self):
        text = (SCRIPTS / "VerifiedTools.ps1").read_text(encoding="utf-8-sig")
        self.assertNotRegex(text, r"\]::(Unsafe)?Load(File|From)\(")
        self.assertIn("[Reflection.Assembly]::Load([IO.File]::ReadAllBytes(", text)

    @unittest.skipUnless(os.name == "nt", "the mark of downloaded files is one of Windows")
    def test_a_downloaded_exe_can_set_up_the_game(self):
        with tempfile.TemporaryDirectory(prefix="marked ", ignore_cleanup_errors=True) as folder:
            folder = Path(folder)
            compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            subprocess.run([compiler, "/nologo", "/target:library", f"/out:{folder / 'game.exe'}", SCRIPTS / "ToolIntegrity.cs"], check=True, stdin=subprocess.DEVNULL)
            with open(f"{folder / 'game.exe'}:Zone.Identifier", "w") as mark:
                mark.write("[ZoneTransfer]\nZoneId=3\n")
            shutil.copy(SCRIPTS / "VerifiedTools.ps1", folder)
            (folder / "portable.ps1").write_text("# not the pinned one\n")
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}  # the one of PowerShell 7 is of no use to 5.1

            def said(command):
                return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-Command", f"try {{ {command} }} catch {{ $_.Exception.GetBaseException().Message }}"],
                                      cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
            exe = str(folder / "game.exe").replace("'", "''")
            self.assertIn("network location", said(f"[void][Reflection.Assembly]::LoadFile('{exe}'); 'loaded'"))  # so Windows does look at the mark
            # The tool check comes out of the EXE and does its work: it finds that this installer is not the pinned one.
            self.assertIn("Portable installer integrity check failed", said(f". .\\VerifiedTools.ps1; Initialize-VerifiedTools '{folder / 'tools'}' '{folder / 'portable.ps1'}' '{exe}'"))

    @unittest.skipUnless(os.name == "nt", "Windows does not move a folder with an open file")
    def test_a_tool_folder_that_is_held_for_a_moment_is_moved(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            folder = Path(folder)
            (folder / "new").mkdir()
            (folder / "new/clang.exe").write_text("x")
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
            script = str(SCRIPTS / "VerifiedTools.ps1").replace("'", "''")
            with open(folder / "new/clang.exe"):
                process = subprocess.Popen([shell, "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-Command", f"$ErrorActionPreference = 'Stop'; . '{script}'; 'ready'; Move-ToolFolder new old; 'moved'"],
                                           cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                self.assertEqual(process.stdout.readline().strip(), "ready")
                time.sleep(2)
                self.assertTrue((folder / "new").exists())
            self.assertIn("moved", process.communicate(timeout=60)[0])
            self.assertTrue((folder / "old/clang.exe").is_file())


if __name__ == "__main__":
    unittest.main()
