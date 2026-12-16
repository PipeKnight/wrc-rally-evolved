"""Exercise the prepared launcher without a disc, compiler or controller."""

import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


runner = runpy.run_path(str(Path(__file__).with_name("Run-PreparedWindows.py")))


class CameraLauncherTests(unittest.TestCase):
    def invoke(self, wide, legacy):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            build = root / "build" / "native-test"
            build.mkdir(parents=True)
            (build / ".wrc-ready").write_text(runner["RUNNER_REVISION"], encoding="utf-8")
            compiler = root / "portable" / "llvm-mingw" / "bin" / "clang++.exe"
            compiler.parent.mkdir(parents=True)
            for path in (build / "ps2run.exe", build / "SDL2.dll", compiler):
                path.touch()
            args = SimpleNamespace(ToolsDirectory=None, SetupDirectory=root, DataDirectory=root / "player",
                                   WindowSize="3440x1440", Widescreen=legacy, WideCamera=wide,
                                   Fullscreen=False, Headless=False, NoSave=True, FrameLimit=0,
                                   RenderScale="2", ControllerLayout=None, VSync="auto")
            identity = dict(serial="TEST", version="1", video="NTSC")
            with patch.dict(os.environ, {}, clear=True), patch.object(subprocess, "run") as process, \
                    patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                    contextlib.redirect_stdout(io.StringIO()):
                process.return_value.returncode = 0
                runner["launch"](args, root / "local.iso", root, identity, "test")
            return process.call_args.args[0], process.call_args.kwargs["env"]

    def test_expanded_camera_keeps_render_scale_independent(self):
        command, env = self.invoke(True, False)
        self.assertIn("--widescreen", command)
        self.assertEqual(env["PS2_WIDE_CAMERA"], "1")
        self.assertEqual(env["PS2_SCALE"], "2")
        self.assertEqual(env["PS2_WINDOW_SIZE"], "3440x1440")

    def test_output_size_and_legacy_flag_do_not_opt_in(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                command, env = self.invoke(False, legacy)
                self.assertEqual("--widescreen" in command, legacy)
                self.assertNotIn("PS2_WIDE_CAMERA", env)

    def test_report_recognizes_only_expected_aspect_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "video.log"
            log.write_text("[video] surface 1680x720, viewport 1680.00x720.00 at 0.00,0.00, aspect wide-camera\n"
                           "[video] surface 1680x720, viewport 960.00x720.00 at 0.00,0.00, aspect private\n")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                runner["report_video"](log, None)
            self.assertIn("viewport=1680.00x720.00/wide-camera", output.getvalue())
            self.assertNotIn("private", output.getvalue())
