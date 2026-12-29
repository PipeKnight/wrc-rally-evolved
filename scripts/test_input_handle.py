"""The game starts although the launcher left an input that Windows refuses to duplicate (WinError 50, "The request is not supported")."""
import ast
import contextlib
import io
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent


def unnamed_inputs(files):
    """Starts that redirect or capture output and do not say what the input is."""
    found = []
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") == "subprocess"):
                continue
            names = {word.arg for word in node.keywords}
            redirects = node.func.attr == "check_output" or names & {"stdout", "stderr", "capture_output"}
            if redirects and not names & {"stdin", "input"}:
                found.append(f"{file.name}:{node.lineno}")
    return found


def with_stale_input(call):
    """Runs `call` with a standard input as a launcher without a console can leave it: a number that Windows refuses to duplicate (error 50)."""
    import _winapi
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32")
    kernel.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
    kernel.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel.GetStdHandle.restype = wintypes.HANDLE
    me = _winapi.GetCurrentProcess()
    for handle in range(4, 4000, 4):
        try:
            _winapi.CloseHandle(_winapi.DuplicateHandle(me, handle, me, 0, 1, _winapi.DUPLICATE_SAME_ACCESS))
        except OSError as error:
            if error.winerror == 50:
                break
    else:
        raise RuntimeError("this process has no such handle")
    before = kernel.GetStdHandle(0xFFFFFFF6)
    kernel.SetStdHandle(0xFFFFFFF6, handle)
    try:
        return call()
    finally:
        kernel.SetStdHandle(0xFFFFFFF6, before)


class InputHandleTests(unittest.TestCase):
    def launch(self, folder):
        """The start of the game as RecompLauncher uses it, with a small program of Windows in the game's place."""
        module = runpy.run_path(str(SCRIPTS / "Run-PreparedWindows.py"))
        build = folder / "build/native-slot"
        build.mkdir(parents=True)
        (build / ".wrc-ready").write_text(module["RUNNER_REVISION"])
        for name in "SDL2.dll", "dxcompiler.dll", "dxil.dll":
            (build / name).write_bytes(b"fixture")
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32/where.exe", build / "ps2run.exe")
        compiler = folder / "portable/llvm-mingw/bin/clang++.exe"
        compiler.parent.mkdir(parents=True)
        compiler.touch()
        compiler.with_name("libwinpthread-1.dll").write_bytes(b"fixture")
        args = SimpleNamespace(SetupDirectory=folder, DataDirectory=folder, RenderScale="1", WindowSize=None, Fullscreen=False, VSync="auto", Headless=True,
                               Presentation="standard", ControllerLayout=None, NoSave=True, FrameLimit=0, Widescreen=False, WideCamera=False)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return module["launch"](args, folder / "game.iso", folder, dict(serial="TEST-00000", version="1.00", video="PAL"), "slot")

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_the_game_starts_with_an_unusable_input(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn(with_stale_input(lambda: self.launch(Path(folder))), (0, 3))  # 3: it ran and did not like its arguments
            self.assertEqual(len(list(Path(folder, "logs").glob("*.stderr.log"))), 1)

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_the_same_start_without_a_named_input_fails(self):
        run = subprocess.run

        def unnamed(*command, **options):
            options.pop("stdin")
            return run(*command, **options)
        with tempfile.TemporaryDirectory() as folder, patch.object(subprocess, "run", unnamed), self.assertRaises(OSError) as caught:
            with_stale_input(lambda: self.launch(Path(folder)))
        self.assertEqual(caught.exception.winerror, 50)

    def test_every_start_names_its_input(self):
        self.assertEqual(unnamed_inputs(file for file in sorted(SCRIPTS.glob("*.py")) if not file.name.startswith("test_")), [])


if __name__ == "__main__":
    unittest.main()
