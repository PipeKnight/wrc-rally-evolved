"""Microsoft's shader compiler beside the Windows runner: a failed download is tried again, said, and never stops anything."""
import contextlib
import hashlib
import importlib.util
import io
import runpy
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compiler", ROOT / "scripts/Shader-Compiler.py")
compiler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compiler)


def package(*names):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in names:
            archive.writestr(name, "made up " + name)
    return data.getvalue()


# the real file stores its paths with backslashes
GOOD = package("bin\\x64\\dxcompiler.dll", "bin\\x64\\dxil.dll", "bin\\arm64\\dxil.dll", "inc\\dxcapi.h", "LICENSE-MS.txt")


class ShaderCompilerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.backend = Path(folder.name) / "back [end]"
        self.runner = self.backend / "build/native-made-up/ps2run.exe"
        self.runner.parent.mkdir(parents=True)

    def main(self, answer, sha=hashlib.sha256(GOOD).hexdigest()):
        out = io.StringIO()
        argv = ["Shader-Compiler.py", "--backend", str(self.backend), "--runner", str(self.runner)]
        opened = mock.Mock(side_effect=answer) if isinstance(answer, Exception) else mock.Mock(side_effect=lambda *a, **k: io.BytesIO(answer))
        with mock.patch.object(compiler, "SHA256", sha), mock.patch.object(compiler.urllib.request, "urlopen", opened), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            return compiler.main(), out.getvalue(), opened.call_count

    def beside(self):
        return sorted(path.name for path in self.runner.parent.iterdir())

    def test_a_failed_download_is_said_and_tried_again(self):
        for answer in (OSError("no network"), b"an error page", package("LICENSE-MS.txt")):
            sha = compiler.SHA256 if isinstance(answer, Exception) or answer[:2] != b"PK" else hashlib.sha256(answer).hexdigest()
            code, text, _ = self.main(answer, sha)
            self.assertEqual(code, 1)
            self.assertIn("uses Vulkan until it is there", text)
            self.assertEqual(self.beside(), [])
        code, _, asked = self.main(GOOD)
        self.assertEqual((code, asked), (0, 1))
        self.assertEqual(self.beside(), ["dxcompiler.dll", "dxil.dll"])
        self.assertEqual((self.runner.parent / "dxil.dll").read_text(), "made up bin\\x64\\dxil.dll")
        self.assertTrue((self.backend / "third_party/dxc/LICENSE-MS.txt").is_file())
        self.assertEqual(self.main(OSError()), (0, "", 0))  # nothing to do any more

    def test_files_that_are_there_need_no_download(self):
        stored = self.backend / "third_party/dxc"
        stored.mkdir(parents=True)
        for name in compiler.LIBRARIES:
            (stored / name).write_text("stored")
        (self.runner.parent / "dxil.dll").write_text("")  # an interrupted copy
        self.assertEqual(self.main(OSError())[::2], (0, 0))
        self.assertEqual((self.runner.parent / "dxil.dll").read_text(), "stored")

    def test_a_file_saved_by_hand(self):
        (self.backend / "downloads").mkdir()
        (self.backend / "downloads" / compiler.NAME).write_bytes(GOOD)
        self.assertEqual(self.main(OSError())[::2], (0, 0))
        self.assertEqual(self.beside(), ["dxcompiler.dll", "dxil.dll"])

    def test_the_file_is_the_one_of_the_first_build(self):
        # scripts/fetch_dxc.sh of the pinned sources is not in this repository; the numbers are written here once more on purpose
        self.assertTrue(compiler.URL.endswith("/v1.9.2609/dxc_2026_09_29.zip"))
        self.assertEqual(compiler.SHA256, "ad31b1fc8443175d204f77a611fdb3ef2ec42759bdc2f1167368de24a4a7e7f1")

    def test_a_normal_start_tries_beside_the_game(self):
        fetch = runpy.run_path(str(ROOT / "scripts/Run-PreparedWindows.py"))["fetch_shader_compiler"]
        asked = threading.Event()

        def offline(*args, **options):
            asked.set()
            raise OSError("no network")

        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", offline), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            fetch(self.backend, self.runner)
            self.assertTrue(asked.wait(30))
            for thread in threading.enumerate():
                if thread is not threading.current_thread():
                    thread.join(30)
            self.assertIn("uses Vulkan until it is there", out.getvalue())
            self.assertIn("OSError", out.getvalue())
            for name in compiler.LIBRARIES:
                (self.runner.parent / name).write_text("here")
            asked.clear()
            fetch(self.backend, self.runner)
            self.assertFalse(asked.is_set())

    def test_the_setup_and_a_normal_start_use_it(self):
        for name in ("Run-Windows.ps1", "New-WindowsPreview.ps1", "Run-PreparedWindows.py"):
            self.assertIn("Shader-Compiler.py", (ROOT / "scripts" / name).read_text(encoding="utf-8-sig"), name)


if __name__ == "__main__":
    unittest.main()
