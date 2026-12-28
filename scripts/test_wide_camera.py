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
    def invoke(self, wide, legacy, video="NTSC", scale="2"):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            build = root / "build" / "native-test"
            build.mkdir(parents=True)
            (build / ".wrc-ready").write_text(runner["RUNNER_REVISION"], encoding="utf-8")
            compiler = root / "portable" / "llvm-mingw" / "bin" / "clang++.exe"
            compiler.parent.mkdir(parents=True)
            for path in (build / "ps2run.exe", build / "SDL2.dll", build / "dxcompiler.dll", build / "dxil.dll", compiler):
                path.write_bytes(b"fixture")
            compiler.with_name("libwinpthread-1.dll").write_bytes(b"fixture")
            args = SimpleNamespace(ToolsDirectory=None, SetupDirectory=root, DataDirectory=root / "player",
                                   WindowSize="3440x1440", Widescreen=legacy, WideCamera=wide,
                                   Fullscreen=False, Headless=False, NoSave=True, FrameLimit=0,
                                   RenderScale=scale, ControllerLayout=None, VSync="auto")
            identity = dict(serial="TEST", version="1", video=video)
            with patch.dict(os.environ, {}, clear=True), patch.object(subprocess, "run") as process, \
                    patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                    contextlib.redirect_stdout(io.StringIO()):
                process.return_value.returncode = 0
                runner["launch"](args, root / "local.iso", root, identity, "test")
            return process.call_args.args[0], process.call_args.kwargs["env"]

    def test_scale_does_not_change_guest_clock(self):
        for video, timing in (("NTSC", "--ntsc"), ("PAL", "--pal")):
            for option in ("1", "2", "3", "4", "auto"):
                with self.subTest(video=video, option=option):
                    cmd, env = self.invoke(True, False, video, option)
                    self.assertIn(timing, cmd)
                    self.assertNotIn("--pal" if timing == "--ntsc" else "--ntsc", cmd)
                    self.assertEqual(env["PS2_SCALE"], "2" if option == "auto" else option)
                    self.assertEqual(env["PS2_AUTO_SCALE"], "1" if option == "auto" else "0")

    def test_optional_poll_and_tempo_diagnostics(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "video.log"
            log.write_bytes(b"[hitch] SDL_PollEvent took 120.2 ms (it returned nothing, event type 0x0)\n"
                            b"[hitch] SDL_PollEvent took 555.0 ms (it returned nothing, event type 0x0) private\n"
                            b"[audio] stretching: 29.93 s of game sound played as 30.70 s, 5.06 s of that stretched "
                            b"(slowest tempo x5.00; 0.00 s at the limit of x8.0, where it runs dry like without stretching)\n")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                runner["report_video"](log, None)
            self.assertEqual(output.getvalue(), "[report] sampled-poll-ms=120.2 audio-stretched-s=5.06\n")

    def test_refresh_samples_by_observed_scale(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "video.log"
            log.write_bytes(b"[video] cadence 50Hz 2x 1024x1024 32.0\n"
                            b"[video] cadence 50Hz 2x 1024x1024 30.0\n"
                            b"[video] cadence 50Hz 2x 1024x1024 12.0\n"
                            b"[video] cadence 50Hz 1x 512x448 11.0\n"
                            b"[video] cadence 50Hz 1x 512x512 49.9\r\n"
                            b"[video] cadence 50Hz 1x 512x512 0.1 private\n"
                            b"[video] cadence 90Hz 4x 2048x2048 60.0\n")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                runner["report_video"](log, "auto")
            self.assertEqual(output.getvalue(), "[report] requested-scale=auto "
                             "refresh-1x=512x512/49.9of50Hz/n=1 "
                             "refresh-2x=1024x1024/30.0of50Hz/n=3 sampled-low-2x=12.0\n")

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
