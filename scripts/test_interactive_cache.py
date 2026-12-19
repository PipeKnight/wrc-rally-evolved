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
    def run_profile(self, marker=None, override=None, serial="SCES-53247", headless=False, drain=None, scale="auto", size=None, fullscreen=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(SetupDirectory=root, DataDirectory=root, RenderScale=scale,
                                   ControllerLayout=None, WindowSize=size, Fullscreen=fullscreen,
                                   Widescreen=False, Headless=headless, NoSave=True, FrameLimit=0)
            slot = "local-runner"
            build = root / "build" / f"native-{slot}"
            build.mkdir(parents=True)
            (build / ".wrc-ready").write_text(launch["RUNNER_REVISION"])
            (build / "ps2run.exe").touch()
            (build / "SDL2.dll").touch()
            compiler = root / "portable/llvm-mingw/bin/clang++.exe"
            compiler.parent.mkdir(parents=True)
            compiler.touch()
            compiler.with_name("libwinpthread-1.dll").write_bytes(b"fixture")
            cache = root / "cache" / launch["BACKEND_REVISION"] / slot
            cache.mkdir(parents=True)
            if marker:
                (cache / f".easy-setup-monte-carlo-v1-{marker}").touch()
            identity = dict(serial=serial, version="2.00", video="PAL")
            initial = {} if override is None else {"PS2_EE_INTERACTIVE": override}
            if drain is not None:
                initial["PS2_VU_LIVE_DRAIN"] = drain
            with patch.dict(os.environ, initial, clear=True), patch.object(
                    subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run, patch("builtins.print"):
                self.assertEqual(launch["launch"](args, root / "game.iso", root, identity, slot), 0)
                self.env = run.call_args.kwargs["env"]
                return self.env.get("PS2_EE_INTERACTIVE")

    def test_low_spec_limits_and_window_precedence(self):
        for size, fullscreen, expected in [(None, False, "640x480"), ("960x720", False, "960x720"), (None, True, None)]:
            self.run_profile("2.00", scale="low-spec", size=size, fullscreen=fullscreen)
            self.assertEqual(self.env.get("PS2_WINDOW_SIZE"), expected)
            self.assertEqual(self.env["PS2_AUTO_SCALE"], "0")
            self.assertEqual(self.env["PS2_HW_CHECK_THREADS"], "0")
            for key in ("PS2_SCALE", "PS2_NO_VU_THREAD", "PS2_VU_LIVE_JOBS", "PS2_EE_LIVE_JOBS"):
                self.assertEqual(self.env[key], "1")
        self.run_profile(scale="1")
        self.assertNotIn("PS2_HW_CHECK_THREADS", self.env)

    def test_only_prepared_headless_runs_wait_for_last_batch(self):
        for marker, headless, override, expected in (
                ("2.00", True, None, "1"), ("2.00", False, None, None),
                ("1.01", True, None, None), ("2.00", True, "0", "0")):
            with self.subTest(marker=marker, headless=headless, override=override):
                self.run_profile(marker, headless=headless, drain=override)
                self.assertEqual(self.env.get("PS2_VU_LIVE_DRAIN"), expected)

    def test_only_matching_stage_cache_enables_interactive_fallback(self):
        self.assertEqual(self.run_profile("2.00"), "1")
        self.assertIsNone(self.run_profile())
        self.assertIsNone(self.run_profile("1.01"))
        self.assertIsNone(self.run_profile("2.00", serial="OTHER"))

    def test_diagnostic_opt_out(self):
        self.assertEqual(self.run_profile("2.00", override="0"), "0")


if __name__ == "__main__":
    unittest.main()
