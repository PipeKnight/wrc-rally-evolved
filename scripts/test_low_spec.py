"""Verify the settings the prepared launcher passes to a disposable runner."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class LowSpecTests(unittest.TestCase):
    def launch(self, scale, size=None, fullscreen=False, headless=False):
        module = runpy.run_path(str(Path(__file__).with_name("Run-PreparedWindows.py")))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            slot = "local-runner"
            build = folder / "build" / f"native-{slot}"
            build.mkdir(parents=True)
            (build / ".wrc-ready").write_text(module["RUNNER_REVISION"])
            (build / "ps2run.exe").touch()
            for name in "SDL2.dll", "dxcompiler.dll", "dxil.dll":
                (build / name).write_bytes(b"fixture")
            compiler = folder / "portable/llvm-mingw/bin/clang++.exe"
            compiler.parent.mkdir(parents=True)
            compiler.touch()
            compiler.with_name("libwinpthread-1.dll").write_bytes(b"fixture")
            args = SimpleNamespace(SetupDirectory=folder, DataDirectory=folder, ToolsDirectory=None,
                                   RenderScale=scale, WindowSize=size, Fullscreen=fullscreen, VSync="auto",
                                   Headless=headless, Presentation="standard", ControllerLayout=None,
                                   NoSave=True, FrameLimit=0, Widescreen=False, WideCamera=False)
            identity = dict(serial="TEST-00000", version="1.00", video="NTSC")
            with patch.dict(os.environ, {}, clear=True), patch("builtins.print"), patch.object(
                    subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
                self.assertEqual(module["launch"](args, folder / "game.iso", folder, identity, slot), 0)
                return run.call_args.kwargs["env"]

    def test_worker_budget(self):
        for scale in ("low-spec", "low-spec-single"):
            env = self.launch(scale)
            self.assertEqual(env["PS2_WINDOW_SIZE"], "640x480")
            for key in ("PS2_AUTO_SCALE", "PS2_HW_CHECK_THREADS"):
                self.assertEqual(env[key], "0")
            for key in ("PS2_SCALE", "PS2_NO_VU_THREAD", "PS2_VU_LIVE_JOBS", "PS2_EE_LIVE_JOBS"):
                self.assertEqual(env[key], "1")
            self.assertEqual(env.get("PS2_ONE_THREAD"), "1" if scale.endswith("-single") else None)

    def test_other_modes(self):
        self.assertEqual(self.launch("low-spec-single", size="960x720")["PS2_WINDOW_SIZE"], "960x720")
        self.assertNotIn("PS2_WINDOW_SIZE", self.launch("low-spec-single", fullscreen=True))
        self.assertNotIn("PS2_ONE_THREAD", self.launch("low-spec-single", headless=True))
        for scale in ("auto", "1", "2", "3", "4", "6", "8"):
            env = self.launch(scale)
            for key in ("PS2_NO_VU_THREAD", "PS2_ONE_THREAD", "PS2_HW_CHECK_THREADS"):
                self.assertNotIn(key, env)
            self.assertEqual(env["PS2_SCALE"], "2" if scale == "auto" else scale)
