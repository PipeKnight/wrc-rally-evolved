"""The setup step that lets the graphics driver compile the shaders: what it starts, when it is left out, and that it never stops a setup."""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("card", ROOT / "scripts/Warm-Card.py")
card = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card)
GAME = "import os,sys;print('[gpu] Test Card (620.1) on Vulkan');print(sorted(k for k in os.environ if k.startswith(('PS2_','SDL_'))),sys.argv)"


class WarmCardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cache = Path(folder.name) / "a folder" / "cache"

    def warm(self, *command, limit=30):
        return card.warm(list(command), self.cache, "clang++", "1.01", limit)

    def main(self, *more, runner="missing", **settings):
        argv = ["Warm-Card.py", "--runner", runner, "--disc", "disc.iso", "--cache", str(self.cache), "--compiler", "clang++",
                "--revision", "r1", "--version", "1.01", "--video", "PAL", *more]
        out = io.StringIO()
        with mock.patch.dict(os.environ, settings), mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.code = card.main()
        return out.getvalue()

    def test_a_working_card(self):
        with mock.patch.dict(os.environ, {"PS2_SCALE": "4", "PS2_GPU_BACKEND": "vulkan", "SDL_VIDEODRIVER": "x11", "DISPLAY": ":7"}):
            self.assertTrue(self.warm(sys.executable, "-c", GAME))
            self.assertEqual(card.environment(self.cache, "clang++", "1.01")["DISPLAY"], ":7")
        text = (self.cache / "easy-setup-card.log").read_text()
        self.assertIn("'--frames', '2'", text)
        self.assertIn("PS2_GPU_BACKEND", text)
        self.assertIn("PS2_PREWARM_STANDARD", text)  # all resolutions, not only the first
        self.assertNotIn("PS2_SCALE", text)
        self.assertEqual([p.name for p in self.cache.iterdir()], ["easy-setup-card.log"])  # its own folder is gone

    def test_no_card_or_a_crash(self):
        self.assertFalse(self.warm(sys.executable, "-c", "print('[gpu] no adapter for the best API')"))
        self.assertFalse(self.warm(sys.executable, "-c", GAME + ";sys.exit(3)"))

    def test_only_a_card_that_a_program_plays(self):
        text = "[gpu] Vulkan has only a software adapter (llvmpipe): not used\\n[gs] WebGPU unavailable, using the software renderer"
        self.assertIsNone(self.warm(sys.executable, "-c", f"print('{text}')"))
        self.assertFalse(self.warm(sys.executable, "-c", GAME + ";print('[gpu] pipeline FAILED')"))
        with mock.patch.object(card, "warm", return_value=None):
            self.assertIn("The processor will draw the picture", self.main("--progress"))

    def test_a_driver_that_never_ends(self):
        start = time.monotonic()
        self.assertFalse(self.warm(sys.executable, "-c", GAME + ";sys.stdout.flush();import time;time.sleep(60)", limit=2))
        self.assertLess(time.monotonic() - start, 30)

    def test_a_failure_is_not_done(self):
        self.assertIn("was not prepared", self.main("--progress"))  # the program is missing
        self.assertEqual(self.code, 1)
        with mock.patch.object(card, "warm", return_value=False) as warm:
            self.assertEqual((self.main(), self.code, warm.call_count), ("", 0, 0))  # no start waits for another attempt
            self.assertIn("progress 0.99", self.main("--progress"))  # a setup always makes one
            self.assertEqual(warm.call_args.args[-1], card.LIMIT)
            (self.cache / ".easy-setup-card").unlink()
            self.assertIn("was not prepared", self.main())  # a start of an installation that has had none makes one
            self.assertEqual(warm.call_args.args[-1], card.LIMIT // 3)  # and waits less than a setup

    def test_done_only_once(self):
        for result in (True, None):  # a card, or none that could be prepared
            with self.subTest(result), mock.patch.object(card, "warm", return_value=result) as warm:
                self.main("--progress")
                self.assertEqual((self.main(), self.code, warm.call_count), ("", 0, 1))

    def test_again_with_the_newer_shader_compiler(self):
        runner = self.cache.parent / "ps2run.exe"
        runner.parent.mkdir()
        with mock.patch.object(card, "warm", return_value=True) as warm, mock.patch.object(card.sys, "platform", "win32"):
            self.main("--progress", runner=str(runner))
            self.main(runner=str(runner))
            self.assertEqual(warm.call_count, 1)
            (runner.parent / "dxcompiler.dll").write_text("here now")
            self.main(runner=str(runner))
            self.main(runner=str(runner))
            self.assertEqual(warm.call_count, 2)

    def test_the_software_renderer_needs_no_card(self):
        self.assertEqual(self.main("--progress", PS2_GS="soft"), "")

    def test_every_launcher_has_the_step(self):
        for name in ("AppRun", "Run-Windows.ps1", "Package-Linux.sh", "New-WindowsPreview.ps1"):
            self.assertIn("Warm-Card.py", (ROOT / "scripts" / name).read_text(encoding="utf-8-sig"), name)


if __name__ == "__main__":
    unittest.main()
