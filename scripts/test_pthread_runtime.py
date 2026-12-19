"""Check loader repair with a private toolchain and a cached runner."""
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch


repair = runpy.run_path(str(Path(__file__).with_name("Run-PreparedWindows.py")))["ensure_pthread_runtime"]


class RuntimeTests(unittest.TestCase):
    def test_missing_empty_and_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            compiler = Path(folder) / "portable" / "bin" / "clang++.exe"
            runner = Path(folder) / "[Region] test" / "ps2run.exe"
            compiler.parent.mkdir(parents=True)
            runner.parent.mkdir()
            source = compiler.with_name("libwinpthread-1.dll")
            target = runner.with_name(source.name)
            source.write_bytes(b"fixture")
            repair(compiler, runner)
            self.assertEqual(target.read_bytes(), source.read_bytes())
            target.write_bytes(b"")
            repair(compiler, runner)
            self.assertEqual(target.read_bytes(), source.read_bytes())
            original = target.stat().st_mtime_ns
            source.unlink()
            repair(compiler, runner)
            self.assertEqual(target.stat().st_mtime_ns, original)

    def test_transient_and_permanent_errors(self):
        stage = Mock(side_effect=[PermissionError(), PermissionError(), None, FileNotFoundError()])
        with patch.dict(repair.__globals__, {"stage_pthread_runtime": stage}), patch("time.sleep") as wait:
            repair(None, None)
            self.assertEqual(stage.call_count, 3)
            self.assertEqual(wait.call_count, 2)
            with self.assertRaises(FileNotFoundError):
                repair(None, None)
            self.assertEqual(wait.call_count, 2)

    def test_no_runtime_in_toolchain(self):
        with tempfile.TemporaryDirectory() as folder:
            compiler = Path(folder) / "bin" / "clang++.exe"
            runner = Path(folder) / "ps2run.exe"
            with self.assertRaisesRegex(OSError, "libwinpthread"):
                repair(compiler, runner)
            self.assertFalse(runner.with_name("libwinpthread-1.dll").exists())


if __name__ == "__main__":
    unittest.main()
