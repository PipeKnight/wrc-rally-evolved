"""What Tidy-Build.py deletes after a finished setup, with a made-up build."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tidy_build", ROOT / "scripts/Tidy-Build.py")
tidy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tidy)

GAME = "wrc-sces-53247-0001"
NATIVE = f"build/native-{GAME}"
GOES = ("build/tools/build.ninja", "build/cxx_flags/a/ok", "build/runtime-native-2796267222/libps2runtime.a", f"generated/{GAME}/ee_1.cpp",
        "third_party/wgpu-native/lib/libwgpu_native.a", "third_party/sdl2/lib/libSDL2.dll.a", f"{NATIVE}/CMakeFiles/a.obj", f"{NATIVE}/CMakeCache.txt",
        f"{NATIVE}/build.ninja", f"{NATIVE}/.ninja_deps", f"{NATIVE}/.port-config", f"{NATIVE}/libps2game.a", f"{NATIVE}/eerecomp.exe", f"{NATIVE}/vurecomp",
        f"{NATIVE}/rcheevos-1376722fa59c223a7e7e79edc978e1c5fb6f74aa/a.c", f"{NATIVE}/hw_sync_wgsl.cpp", f"{NATIVE}/live_hdr_vu_ops.cpp")
STAYS = ("scripts/port.sh", "scripts/portable.ps1", "CMakeLists.txt", "host/window.cpp", "runtime/src/system.cpp", "third_party/dxc/LICENSE-MS.txt",
         "third_party/wgpu-native/wgpu-native-meta/a", f"{NATIVE}/ps2run.exe", f"{NATIVE}/ps2run", f"{NATIVE}/SDL2.dll", f"{NATIVE}/dxcompiler.dll", f"{NATIVE}/.wrc-ready",
         f"{NATIVE}/something of the player.txt", f"games/{GAME}/disc/SCES_532.47", f"games/{GAME}/vu1/a.bin", f"games/{GAME}/.vector-programs",
         "generated/another-game/ee_1.cpp", "build/native-another-game/build.ninja")


class TidyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="tidy [1] \u0141 ")
        self.addCleanup(folder.cleanup)
        self.top = Path(folder.name).resolve()
        self.backend = self.top / "setup/backend-0123456789ab"
        for name in (*GOES, *STAYS):
            self.make(name)
        self.runner = self.backend / NATIVE / "ps2run.exe"
        self.said = io.StringIO()
        redirect = contextlib.redirect_stdout(self.said)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def make(self, name):
        file = self.backend / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name)

    def files(self):
        return {f.relative_to(self.backend).as_posix() for f in self.backend.rglob("*") if f.is_file()}

    def tidy(self, check):
        return tidy.tidy(self.backend, GAME, self.runner, check)

    def test_the_builds_own_files_go_when_the_game_runs_without_them(self):
        seen = []
        self.assertTrue(self.tidy(lambda: seen.append({name for name in GOES if (self.backend / name).exists()}) or True))
        self.assertEqual(seen, [set()])  # they were away while the game started
        self.assertEqual(self.files(), set(STAYS))
        self.assertIsNone(self.tidy(lambda: self.fail("started again")))

    def test_they_come_back_when_the_game_needs_them_and_it_is_not_tried_at_every_start(self):
        self.assertFalse(self.tidy(lambda: False))
        self.assertEqual(self.files(), {*GOES, *STAYS, f"{NATIVE}/.build-files-needed"})
        self.assertTrue(all((self.backend / name).read_text() == name for name in GOES))
        self.assertIsNone(self.tidy(lambda: self.fail("started again")))
        self.runner.write_text("a new build")
        self.assertTrue(self.tidy(lambda: True))

    def test_an_interrupted_run_goes_on(self):
        def stop():
            raise KeyboardInterrupt
        self.assertRaises(KeyboardInterrupt, self.tidy, stop)
        self.assertTrue((self.backend / STAYS[0]).is_file() and self.runner.is_file())
        self.assertTrue(self.tidy(lambda: True))
        self.assertEqual(self.files(), set(STAYS))

    def test_a_file_in_use_leaves_everything_as_it_was(self):
        real = Path.rename

        def rename(path, target):
            if path.name == "libps2game.a" and ".spare" in Path(target).parts:
                raise PermissionError
            return real(path, target)
        with mock.patch.object(Path, "rename", rename):
            self.assertIsNone(self.tidy(lambda: self.fail("started without a complete clean-up")))
        self.assertEqual(self.files(), {*GOES, *STAYS})
        self.assertTrue(self.tidy(lambda: True))

    def test_only_a_second_name_of_the_disc_image_goes(self):
        disc, link = self.top / "my disc.iso", self.backend / "games" / GAME / "disc.iso"
        disc.write_text("the player's disc")
        os.link(disc, link)
        tidy.forget_disc(self.backend, GAME)
        self.assertFalse(link.exists())
        self.assertEqual(disc.read_text(), "the player's disc")
        os.link(disc, link)
        disc.unlink()  # now the setup's folder has the only one
        tidy.forget_disc(self.backend, GAME)
        self.assertEqual(link.read_text(), "the player's disc")
        self.assertIn("only copy", self.said.getvalue())

    def test_a_program_that_fails_or_is_missing_does_not_count_as_a_start(self):
        end = "import os; assert os.environ['PS2_EE_LIVE']; print('[ee] stopped after 60 frames')"
        self.assertFalse(tidy.starts([str(self.top / "missing")], self.top, "clang++", self.top))
        for code, works in ((end, True), ("print('[ee] stopped after 22 frames')", False), (end + "; raise SystemExit(1)", False)):
            self.assertEqual(tidy.starts([sys.executable, "-c", code], self.top, "clang++", self.top), works, code)

    def test_nothing_goes_before_the_setup_has_compiled_the_game(self):
        arguments = ["Tidy-Build.py", "--disc", str(self.top / "my disc.iso"), "--video", "PAL", "--game", GAME, "--compiler", "clang++"]
        arguments += ["--backend", str(self.backend), "--runner", str(self.runner), "--cache", str(self.top / "cache")]
        with mock.patch.object(sys, "argv", arguments), mock.patch.object(tidy, "starts", return_value=True) as start:
            tidy.main()
            self.assertEqual((start.call_count, self.files()), (0, {*GOES, *STAYS}))
            (self.top / "cache/ee").mkdir(parents=True)
            for name in ("a.so", "a.dll"):
                (self.top / "cache/ee" / name).write_text("compiled")
            tidy.main()
            self.assertEqual((start.call_count, self.files()), (1, set(STAYS)))

    def test_every_setup_calls_it(self):
        for name in ("Run-Windows.ps1", "AppRun", "New-WindowsPreview.ps1", "Package-Linux.sh"):
            self.assertIn("Tidy-Build.py", (ROOT / "scripts" / name).read_text(encoding="utf-8-sig"), name)


if __name__ == "__main__":
    unittest.main()
