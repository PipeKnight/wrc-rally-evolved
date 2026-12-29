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


class DriverRecoveryTests(unittest.TestCase):
    def test_driver_fault_before_adapter_selection(self):
        crash = b"[crash] at: nvwgf2umx.dll+0x80EC56\r\n[crash] game: not started yet\r\n"
        early = launch["early_driver_failure"]
        self.assertTrue(early(b"[env] PS2_EE_INTERACTIVE=1", crash))
        self.assertFalse(early(b"[env] PS2_GPU_BACKEND=vulkan", crash))
        self.assertFalse(early(b"[gpu] graphics API: Vulkan", crash))
        self.assertFalse(early(b"", crash.replace(b"not started yet", b"frame 42")))
        self.assertFalse(early(b"", crash.replace(b"nvwgf2umx", b"other")))

    def test_driver_signature_and_newer_sessions(self):
        dx = b"[gpu] graphics API: Direct3D 12 (default)\r\n"
        vk = b"[gpu] graphics API: Vulkan\n"
        crash = b"[crash] at: nvwgf2umx.dll+0x80EC56\r\n"
        stop = b"[ee] stopped after 200 frames, frame limit reached\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recover = launch["recover_graphics"]
            original = root / "runner-00.stderr.log"
            for sample in (crash, vk + crash, dx + stop, dx + crash.replace(b"nvwgf2umx", b"other")):
                original.write_bytes(sample)
                self.assertFalse(recover(root))
            original.write_bytes(dx + b"noise\n" * 25000 + stop + crash)
            self.assertTrue(recover(root))
            recent = root / "runner-01.stderr.log"
            for sample in (vk, vk + stop + crash, dx + stop):
                recent.write_bytes(sample)
                self.assertFalse(recover(root))
            for n in range(1, 9):
                (root / f"runner-{n:02}.stderr.log").write_bytes(vk + stop)
                self.assertEqual(recover(root), n < 8)


class InteractiveCacheTests(unittest.TestCase):
    def run_profile(self, marker=None, override=None, serial="SCES-53247", headless=False, drain=None,
                    scale="auto", size=None, fullscreen=False, backend=None, driver_crash=False,
                    start=None, expected=0):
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
            for name in "SDL2.dll", "dxcompiler.dll", "dxil.dll":
                (build / name).write_bytes(b"fixture")
            compiler = root / "portable/llvm-mingw/bin/clang++.exe"
            compiler.parent.mkdir(parents=True)
            compiler.touch()
            compiler.with_name("libwinpthread-1.dll").write_bytes(b"fixture")
            cache = root / "cache" / launch["BACKEND_REVISION"] / slot
            cache.mkdir(parents=True)
            if marker:
                (cache / f".easy-setup-monte-carlo-v2-{marker}").touch()
            identity = dict(serial=serial, version="2.00", video="PAL")
            initial = {} if override is None else {"PS2_EE_INTERACTIVE": override}
            if backend:
                initial["PS2_GPU_BACKEND"] = backend
            if driver_crash:
                (root / "logs").mkdir()
                (root / "logs/runner-01.stderr.log").write_bytes(
                    b"[gpu] graphics API: Direct3D 12\n[crash] at: nvwgf2umx.dll+0x80EC56\n")
            if drain is not None:
                initial["PS2_VU_LIVE_DRAIN"] = drain
            with patch.dict(os.environ, initial, clear=True), patch.object(
                    subprocess, "run", side_effect=start, return_value=SimpleNamespace(returncode=0)) as run, patch("builtins.print"):
                self.assertEqual(launch["launch"](args, root / "game.iso", root, identity, slot), expected)
                self.env = run.call_args.kwargs["env"]
                return self.env.get("PS2_EE_INTERACTIVE")

    def test_only_one_retry_before_game_start(self):
        early = b"[crash] at: nvwgf2umx.dll+0x80EC56\r\n[crash] game: not started yet\r\n"
        for backend, message, fail_again, apis, expected in (
                (None, early, False, [None, "vulkan"], 0),
                (None, early, True, [None, "vulkan"], 3),
                ("dx12", early, False, ["dx12"], 3),
                (None, early.replace(b"not started yet", b"frame 42"), False, [None], 3)):
            calls = []

            def start(command, env, stderr, **kwargs):
                calls.append(env.get("PS2_GPU_BACKEND"))
                if len(calls) == 1 or fail_again:
                    stderr.write(message)
                    return SimpleNamespace(returncode=0xc0000005)
                return SimpleNamespace(returncode=0)

            with self.subTest(backend=backend, message=message, fail_again=fail_again):
                self.run_profile(backend=backend, start=start, expected=expected)
                self.assertEqual(calls, apis)

    def test_driver_recovery_respects_override(self):
        self.run_profile(driver_crash=True)
        self.assertEqual(self.env["PS2_GPU_BACKEND"], "vulkan")
        self.run_profile(driver_crash=True, backend="dx12")
        self.assertEqual(self.env["PS2_GPU_BACKEND"], "dx12")
        self.run_profile()
        self.assertNotIn("PS2_GPU_BACKEND", self.env)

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
