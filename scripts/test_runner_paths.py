"""Run the production Windows process launcher against a stand-in without a disc."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(os.name == "nt", "Windows PowerShell regression")
class RunnerPathTests(unittest.TestCase):
    def test_literal_directories_and_concurrent_logs(self):
        script = Path(__file__).with_name("Run-Windows.ps1").read_text(encoding="utf-8-sig")
        start = script.index("    $argLine = $runnerArgs")
        end = script.index("\n    }", script.index('throw "The runner stopped with exit code', start))
        launch = script[start:end + 6]
        shell = shutil.which("powershell.exe")
        self.assertIsNotNone(shell)
        for code in (0, 37):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                player = Path(tmp).resolve() / "Games [PS2]" / "Player [01]"
                logs = player / "logs"
                logs.mkdir(parents=True)
                probe = player / "runner [probe].py"
                probe.write_text(
                    "import pathlib, sys\n"
                    "assert pathlib.Path.cwd() == pathlib.Path(__file__).parent\n"
                    "assert sys.argv[1] == 'disc [1].iso'\n"
                    "sys.stdout.buffer.write(b'x' * 131072)\n"
                    "sys.stderr.buffer.write(b'y' * 131072 + b'\\n')\n"
                    "sys.exit(int(sys.argv[2]))\n",
                    encoding="utf-8",
                )
                command = """
$ErrorActionPreference = 'Stop'
$runner = $env:TEST_RUNNER
$player = $env:TEST_PLAYER
$logs = Join-Path $player 'logs'
$started = 'probe'
$log = Join-Path $logs 'runner-probe.stderr.log'
$runnerArgs = @('-I', (Join-Path $player 'runner [probe].py'), 'disc [1].iso', $env:TEST_CODE)
""" + launch
                result = subprocess.run(
                    [shell, "-NoProfile", "-NonInteractive", "-Command", command],
                    env=dict(os.environ, TEST_RUNNER=sys.executable, TEST_PLAYER=str(player), TEST_CODE=str(code)),
                    capture_output=True, timeout=60,
                )
                self.assertEqual(result.returncode == 0, code == 0, result.stderr[-500:])
                if code:
                    self.assertIn(b"exit code 37", result.stderr)
                self.assertEqual((logs / "runner-probe.stdout.log").read_bytes(), b"x" * 131072)
                self.assertEqual((logs / "runner-probe.stderr.log").read_bytes(), b"y" * 131072 + b"\n")
