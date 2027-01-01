import contextlib
import importlib.util
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("stage", Path(__file__).with_name("Warm-Stage.py"))
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class StageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.args = SimpleNamespace(cache=self.root, serial="SCES-53247", version="2.00",
                                    compiler="cc", disc="disc", progress=True,
                                    runner=self.root / "backend/build/native-game/ps2run")
        self.args.runner.parent.mkdir(parents=True)
        self.args.runner.write_bytes(b"runner")

    def simulate(self, command, work, env, log, progress):
        self.assertEqual(env["PS2_THREADS"], "0")
        self.assertEqual(env["PS2_VU_LIVE_DRAIN"], "1")
        for kind in ("ee", "vu"):
            (work / kind).mkdir()
            (work / kind / ("12345678-unit" + (".dll" if os.name == "nt" else ".so"))).write_bytes(b"exe")
        (work / "ee/12345678-whole-unit.mark").touch()
        log.write_text("[iop-tty] Init Level\nstopped after 15000 frames\n")

    @unittest.skipUnless(os.name == "nt", "Windows cache preparation")
    def test_no_raster_only_for_automatic_private_warmup(self):
        for api in ("", "dx12", "vulkan"):
            with self.subTest(api=api), patch.dict(os.environ, PS2_GPU_BACKEND=api):
                self.args.cache = self.root / ("cache-" + (api or "default"))
                with patch.object(stage, "run_bounded", side_effect=self.simulate) as run:
                    stage.warm(self.args)
                command, work, env, *_ = run.call_args.args
                self.assertNotIn("--window", command)
                self.assertNotIn("--frames-dir", command)
                self.assertEqual(command[command.index("--frames") + 1], "15000")
                if api:
                    self.assertEqual(env["PS2_GPU_BACKEND"], api)
                    self.assertNotIn("PS2_GS", env)
                    self.assertNotIn("PS2_WRC_CACHE_ONLY", env)
                else:
                    self.assertEqual(env["PS2_GS"], "software")
                    self.assertEqual(env["PS2_WRC_CACHE_ONLY"], "1")
                self.assertNotIn("PS2_WRC_CACHE_ONLY", os.environ)

    def test_interrupted_repair_preserves_manual_driver_and_clears_marker(self):
        with patch.object(stage, "run_bounded", side_effect=self.simulate):
            stage.warm(self.args)
        cache = self.args.cache
        marker, = cache.glob(".easy-setup-*")
        next((cache / "vu").glob("*")).write_bytes(b"")
        with patch.dict(os.environ, PS2_GPU_BACKEND="vulkan"):
            with patch.object(stage, "run_bounded", side_effect=OSError("test failure")) as run:
                with self.assertRaises(OSError):
                    stage.warm(self.args)
                self.assertEqual(run.call_args.args[2]["PS2_GPU_BACKEND"], "vulkan")
        self.assertFalse(marker.exists())
        with patch.object(stage, "run_bounded", side_effect=self.simulate) as run:
            stage.warm(self.args)
            stage.warm(self.args)
            self.assertEqual(run.call_count, 1)
        self.assertTrue(marker.exists())

    def test_first_module_build_counts_as_progress_before_linking(self):
        src = self.root / "ee/work-1234/src"
        src.mkdir(parents=True)
        (src / "unit.o.tmp").touch()
        self.assertEqual(stage.build_counts(self.root), (0, 0))
        (src / "unit.o").touch()
        self.assertEqual(stage.build_counts(self.root), (0, 1))
        (src / "unit2.obj").touch()
        (self.root / "ee/12345678-unit.dll").touch()
        self.assertEqual(stage.build_counts(self.root), (1, 2))

    def test_the_bar_moves_with_finished_work_and_never_back(self):
        with patch.object(stage, "shown", 0.75):
            steps = [float(stage.share(done).split()[1]) for done in (0, 50, 200, 100, 700, 100000)]
        self.assertEqual(steps, sorted(steps))
        self.assertEqual((steps[0], steps[2], steps[3], steps[-1]), (0.75, 0.85, 0.85, 0.98))

    def test_progress_distinguishes_worker_drain_and_shutdown(self):
        stopped = b"[ee] stopped after 15000 frames, frame limit reached"
        self.assertEqual(stage.setup_phase(b"[iop-tty] Init Level"), "Preparing Monte Carlo caches")
        self.assertEqual(stage.setup_phase(stopped), "Finishing the last VU batch")
        finished = stopped + b"\n[vu-live] final compiler batch finished in 121 ms"
        self.assertEqual(stage.setup_phase(finished), "Closing the setup runner")

    def test_slow_drain_replays_once_with_private_cache(self):
        def slow(command, work, env, log, progress):
            if (work / "retry").is_dir():
                self.assertEqual(command[command.index("--game-dir") + 1], str(work / "retry"))
                self.assertTrue(list((work / "vu").glob("12345678-unit.*")))
                self.assertFalse(list(self.root.glob(".easy-setup-*")))
                log.write_text("[iop-tty] Init Level\nstopped after 15000 frames\n")
                return
            self.simulate(command, work, env, log, progress)
            raise subprocess.TimeoutExpired("runner", 1202)

        with patch.object(stage, "run_bounded", side_effect=slow) as run:
            stage.warm(self.args)
            self.assertEqual(run.call_count, 2)
        self.assertTrue(list(self.root.glob(".easy-setup-*")))

    def test_failed_retry_keeps_cache_unpublished(self):
        def stuck(command, work, env, log, progress):
            if not (work / "retry").exists():
                self.simulate(command, work, env, log, progress)
            raise subprocess.TimeoutExpired("runner", 1202)

        with patch.object(stage, "run_bounded", side_effect=stuck) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                stage.warm(self.args)
            self.assertEqual(run.call_count, 2)
        self.assertFalse(list(self.root.glob(".easy-setup-*")))

    @unittest.skipUnless(os.name == "nt", "Windows graphics driver recovery")
    def test_driver_fault_uses_fresh_cache_on_vulkan(self):
        self._check_driver_retry("[gpu] NVIDIA on Direct3D 12\n[crash] at: nvwgf2umx.dll+0x80EC56\n")

    @unittest.skipUnless(os.name == "nt", "Windows graphics driver recovery")
    def test_nvidia_fault_before_adapter_log(self):
        self._check_driver_retry("[crash] at: nvwgf2umx.dll+0x80EC56\n[crash] game: not started yet\n")

    def test_no_retry_for_explicit_api_or_unrelated_failure(self):
        early = "[crash] at: nvwgf2umx.dll+0x80EC56\n[crash] game: not started yet\n"

        def fail(command, work, env, log, progress):
            log.write_text(message)
            raise subprocess.CalledProcessError(1, "runner")

        for api, message in (("dx12", early), ("vulkan", early), ("", "[gpu] NVIDIA on Vulkan\n" + early),
                             ("", early.replace("nvwgf2umx", "other")), ("", early.splitlines()[0])):
            with self.subTest(api=api, message=message), patch.dict(os.environ, PS2_GPU_BACKEND=api):
                with patch.object(stage, "run_bounded", side_effect=fail) as run:
                    with self.assertRaises(subprocess.CalledProcessError):
                        stage.warm(self.args)
                    self.assertEqual(run.call_count, 1)
                    self.assertFalse((self.root / ".prefer-vulkan").exists())

    def _check_driver_retry(self, failure):
        def driver(command, work, env, log, progress):
            if work.name == "retry":
                self.assertEqual(env["PS2_GPU_BACKEND"], "vulkan")
                self.assertNotIn("PS2_WRC_CACHE_ONLY", env)
                self.assertNotIn("PS2_GS", env)
                self.assertEqual(env["PS2_EE_LIVE"], str(work / "ee"))
                self.assertEqual(env["PS2_VU_LIVE"], str(work / "vu"))
                self.simulate(command, work, env, log, progress)
                log.write_text("[gpu] adapter on Vulkan\n" + log.read_text())
                return
            (work / "ee").mkdir()
            (work / "ee/87654321-failed.dll").write_bytes(b"partial")
            log.write_text(failure)
            raise subprocess.CalledProcessError(1, "runner")

        with patch.dict(os.environ, PS2_GPU_BACKEND=""), patch.object(stage, "run_bounded", side_effect=driver) as run:
            stage.warm(self.args)
            self.assertEqual(run.call_count, 2)
        self.assertFalse((self.root / "ee/87654321-failed.dll").exists())
        self.assertTrue(list(self.root.glob(".easy-setup-*")))

        self.assertTrue((self.root / ".prefer-vulkan").exists())

    def test_warm_and_repair_incomplete_cache(self):
        with patch.object(stage, "run_bounded", side_effect=self.simulate) as run:
            stage.warm(self.args)
            stage.warm(self.args)
            self.assertEqual(run.call_count, 1)
            library = next((self.root / "ee").glob("*-unit.*"))
            library.write_bytes(b"")
            stage.warm(self.args)
            self.assertEqual(library.read_bytes(), b"exe")
            self.assertEqual(run.call_count, 2)

    def test_every_script_looks_for_the_same_marker(self):
        scripts = Path(__file__).parent
        found = {name: set(re.findall(r"easy-setup-monte-carlo-v\d+", (scripts / name).read_text(encoding="utf-8")))
                 for name in ("Warm-Stage.py", "AppRun", "Run-Windows.ps1", "Run-PreparedWindows.py")}
        self.assertEqual(len(set.union(*found.values())), 1, found)
        self.assertTrue(all(found.values()), found)

    def test_no_vector_cache_when_the_programs_are_built_in(self):
        def simulate(command, work, env, log, progress):
            self.simulate(command, work, env, log, progress)
            for file in (work / "vu").glob("*"):
                file.unlink()

        with patch.object(stage, "run_bounded", side_effect=simulate) as run:
            with self.assertRaises(OSError):  # not built in: a run without vector programs is no warm-up
                stage.warm(self.args)
            game = self.root / "backend/games/game"
            (game / "vu1").mkdir(parents=True)
            (game / ".vector-programs").touch()
            with self.assertRaises(OSError):  # a version of the game that is not known has no files
                stage.warm(self.args)
            (game / "vu1/0000000000000400_00F8.bin").touch()
            stage.warm(self.args)
            stage.warm(self.args)
            self.assertEqual(run.call_count, 3)
            (game / ".vector-programs").unlink()  # built without them later
            with self.assertRaises(OSError):
                stage.warm(self.args)

    def test_locked_source_and_stale_target_of_equal_size(self):
        source, target = self.root / "a.dll", self.root / "b.dll"
        source.write_bytes(b"new")
        target.write_bytes(b"old")
        replace = Path.replace
        failures = [PermissionError("busy"), PermissionError("busy")]
        def busy(path, destination):
            self.assertNotEqual(path, source)
            self.assertEqual(target.read_bytes(), b"old")
            if failures:
                raise failures.pop()
            return replace(path, destination)
        with patch.object(stage.time, "sleep", wraps=stage.time.sleep) as sleep, patch.object(Path, "replace", busy):
            stage.publish(source, target)
        self.assertFalse(failures)
        self.assertEqual([call.args[0] for call in sleep.call_args_list[:2]], [0.05, 0.1])
        self.assertEqual(source.read_bytes(), target.read_bytes())
        self.assertFalse(list(self.root.glob("*.part")))

    def test_failed_publish_preserves_previous_dll(self):
        source, target = self.root / "a.dll", self.root / "b.dll"
        source.write_bytes(b"next")
        target.write_bytes(b"old")
        with patch.object(stage.time, "sleep"), patch.object(Path, "replace", side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                stage.publish(source, target)
        self.assertEqual(target.read_bytes(), b"old")
        self.assertFalse(list(self.root.glob("*.part")))

    def test_cleanup_does_not_hide_primary_error(self):
        with patch.object(stage.time, "sleep"), patch.object(stage.shutil, "rmtree", side_effect=PermissionError()), \
                contextlib.redirect_stderr(io.StringIO()), \
                patch.object(stage, "run_bounded", side_effect=subprocess.TimeoutExpired("runner", 240)):
            with self.assertRaises(subprocess.TimeoutExpired):
                stage.warm(self.args)
        self.assertFalse(list(self.root.glob(".easy-setup-*")))


class Ending(unittest.TestCase):
    def test_the_hidden_game_ends_with_the_setup(self):
        part = "import time;print('up',flush=True);time.sleep(60)"
        setup = f"""import importlib.util as u, sys
from pathlib import Path
s = u.spec_from_file_location('stage', {str(Path(__file__).with_name('Warm-Stage.py'))!r}); m = u.module_from_spec(s); s.loader.exec_module(m)
m.run_bounded([sys.executable, '-c', {part!r}], Path(sys.argv[1]), None, Path(sys.argv[1]) / 'log')"""
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "log"
            process = subprocess.Popen([sys.executable, "-c", setup, folder], stdin=subprocess.DEVNULL)
            start = time.monotonic()
            while not (log.is_file() and b"up" in log.read_bytes()) and time.monotonic() - start < 30:
                time.sleep(0.1)
            self.assertIn(b"up", log.read_bytes())
            process.kill()  # no handler of the script can answer to this
            process.wait()
            if os.name == "nt":
                time.sleep(3)
                log.unlink()  # works only when the hidden game no longer holds it
                return
            start = time.monotonic()
            while subprocess.run(["pgrep", "-f", "time.sleep.60."], capture_output=True).stdout and time.monotonic() - start < 10:
                time.sleep(0.2)
            self.assertLess(time.monotonic() - start, 10)


class PatienceTests(unittest.TestCase):
    def test_looks_are_counted_and_not_the_clock(self):
        """The computer slept between two looks, so the clock jumped by hours. Only looks without anything new end the run."""
        with tempfile.TemporaryDirectory() as folder:
            log, looks = Path(folder) / "log", []

            def look(process, shell, seconds):
                looks.append(seconds)
                if len(looks) < 5:
                    with log.open("ab") as file:
                        file.write(b"one more line\n")
                raise subprocess.TimeoutExpired("runner", seconds)
            clock = iter(range(0, 10 ** 9, 10 ** 5))
            with patch.object(stage, "wait_with_shell", look), patch.object(stage, "STILL", 3), patch.object(stage.time, "monotonic", lambda: next(clock)), \
                    patch("sys.stdout"), self.assertRaises(subprocess.TimeoutExpired):
                stage.run_bounded([sys.executable, "-c", "import time; time.sleep(60)"], Path(folder), dict(os.environ), log)
            self.assertEqual(len(looks), 7)  # the last news came at the fourth look

    def looks_until(self, line, end):
        """How many looks a made-up game gets: line(number) is what it writes before that look, at look `end` it is ready."""
        with tempfile.TemporaryDirectory() as folder:
            log, looks = Path(folder) / "log", []

            def look(process, shell, seconds):
                looks.append(seconds)
                with log.open("ab") as file:
                    file.write(line(len(looks)))
                if len(looks) >= end:
                    process.kill() if os.name == "nt" else os.killpg(process.pid, signal.SIGKILL)  # the game behind the watcher, too
                    process.wait()
                    return 0
                raise subprocess.TimeoutExpired("runner", seconds)
            with patch.object(stage, "wait_with_shell", look), patch("sys.stdout"):
                try:
                    stage.run_bounded([sys.executable, "-c", "import time; time.sleep(60)"], Path(folder), dict(os.environ), log)
                    return len(looks), "ready"
                except subprocess.TimeoutExpired:
                    return len(looks), "stopped"

    def test_only_a_standstill_ends_the_run(self):
        """A line of the log every forty minutes, for ten hours; then a game that says nothing any more; then one that has played to its end and hangs."""
        self.assertEqual(self.looks_until(lambda n: b"" if n % 120 else b"a line\n", 1800), (1800, "ready"))
        self.assertEqual(self.looks_until(lambda n: b"a line\n" if n <= 200 else b"", 1800), (200 + 180, "stopped"))
        self.assertEqual(self.looks_until(lambda n: b"[ee] stopped after 15000 frames, 5 cycles\n" if n == 200 else b"", 1800), (180 + 1, "stopped"))
        self.assertEqual(self.looks_until(lambda n: b"[ee] stopped after 15000 frames, 5 cycles\n" if n == 20 else b"", 1800), (20 + 30, "stopped"))


if __name__ == "__main__":
    unittest.main()
