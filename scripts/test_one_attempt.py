"""A preparation step that failed or was cut off is tried again by a setup only. Every start of the game goes on without it."""
import contextlib
import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(re.sub(r"\W", "_", name), SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def opening():
    """The step that plays the start of the game unseen: call it, and what it runs."""
    if (SCRIPTS / "Warm-Stage.py").is_file():
        step = load("Warm-Stage.py")
        known = getattr(step, "SETUP_INPUT", getattr(step, "SETUP_RUNS", None))
        serial, version = next(iter(known)) if known else ("SCES-53247", "2.00")
        return lambda args: step.warm(SimpleNamespace(**vars(args), serial=serial, version=version)), mock.patch.object(step, "run_bounded")
    if (SCRIPTS / "Warm-Hockenheim.py").is_file():
        step = load("Warm-Hockenheim.py")
        return step.warm, mock.patch.object(step, "run_setup")
    with mock.patch.dict(sys.modules, {} if sys.platform == "win32" else {"msvcrt": mock.Mock()}):
        step = load("Run-PreparedWindows.py")
    return lambda args: step.warm_intro_vu(args.disc, args.compiler, args.runner, args.cache, args.progress), mock.patch.object(step.subprocess, "run")


class OneAttemptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.runner = root / "ps2run"
        self.runner.write_bytes(b"runner")
        self.args = SimpleNamespace(cache=root / "cache", disc=root / "disc.iso", compiler=Path("clang++"), runner=self.runner, program=None, progress=False)
        for context in (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()),
                        mock.patch.object(subprocess, "CREATE_NO_WINDOW", getattr(subprocess, "CREATE_NO_WINDOW", 0), create=True)):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)

    def attempt(self, call, *values):
        """A start or a setup. What ends it is made up below and must not end the test."""
        with contextlib.suppress(SystemExit, OSError):
            call(*values)

    def test_the_opening_is_not_tried_again_before_a_start(self):
        for how, error in (("cut off", SystemExit(143)), ("failed", OSError("made up"))):
            with self.subTest(how):
                self.runner.write_bytes(how.encode())  # another version
                call, patch = opening()
                with patch as run:
                    run.side_effect = error
                    self.attempt(call, self.args)
                    self.assertEqual(run.call_count, 1)
                    for _ in range(2):  # two starts of the game
                        self.attempt(call, self.args)
                    self.assertEqual(run.call_count, 1)
                    self.attempt(call, SimpleNamespace(**{**vars(self.args), "progress": True}))  # a new setup
                    self.assertEqual(run.call_count, 2)

    def test_the_graphics_card_is_not_tried_again_before_a_start(self):
        step = load("Warm-Card.py")
        command = ["Warm-Card.py", "--runner", str(self.runner), "--disc", "disc.iso", "--cache", str(self.args.cache), "--compiler", "clang++", "--revision", "one", "--version", "2.00", "--video", "PAL"]
        with mock.patch.object(step, "warm", side_effect=SystemExit(143)) as run, mock.patch.dict("os.environ", {"PS2_GS": ""}):
            with mock.patch.object(sys, "argv", command):
                for _ in range(3):  # cut off, then two starts
                    self.attempt(step.main)
                self.assertEqual(run.call_count, 1)
            with mock.patch.object(sys, "argv", [*command, "--progress"]):
                self.attempt(step.main)
            self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
