"""Check the EE cache policy selected by direct Windows launches."""
import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


launch = runpy.run_path(str(Path(__file__).with_name("Run-PreparedWindows.py")))


class InteractiveCacheTests(unittest.TestCase):
    def run_profile(self, marker=None, override=None, serial="SCES-53247"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(SetupDirectory=root, DataDirectory=root, RenderScale="auto",
                                   ControllerLayout=None, WindowSize=None, Fullscreen=False,
                                   Widescreen=False, Headless=False, NoSave=True, FrameLimit=0)
            slot = "local-runner"
            build = root / "build" / f"native-{slot}"
            build.mkdir(parents=True)
            (build / ".wrc-ready").write_text(launch["RUNNER_REVISION"])
            (build / "ps2run.exe").touch()
            (build / "SDL2.dll").touch()
            compiler = root / "portable/llvm-mingw/bin/clang++.exe"
            compiler.parent.mkdir(parents=True)
            compiler.touch()
            cache = root / "cache" / launch["BACKEND_REVISION"] / slot
            cache.mkdir(parents=True)
            if marker:
                (cache / f".easy-setup-monte-carlo-v1-{marker}").touch()
            identity = dict(serial=serial, version="2.00", video="PAL")
            initial = {} if override is None else {"PS2_EE_INTERACTIVE": override}
            with patch.dict(os.environ, initial, clear=True), patch.object(
                    subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run, patch("builtins.print"):
                self.assertEqual(launch["launch"](args, root / "game.iso", root, identity, slot), 0)
                return run.call_args.kwargs["env"].get("PS2_EE_INTERACTIVE")

    def test_only_matching_stage_cache_enables_interactive_fallback(self):
        self.assertEqual(self.run_profile("2.00"), "1")
        self.assertIsNone(self.run_profile())
        self.assertIsNone(self.run_profile("1.01"))
        self.assertIsNone(self.run_profile("2.00", serial="OTHER"))

    def test_diagnostic_opt_out(self):
        self.assertEqual(self.run_profile("2.00", override="0"), "0")


if __name__ == "__main__":
    unittest.main()
