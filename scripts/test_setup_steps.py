"""The download and build scripts of the pinned sources with this version's patches: an interrupted setup, kept downloads and progress lines.

Needs bash, git and the pinned archive as a ZIP in RECOMP_BACKEND_ARCHIVE. Loads nothing from the internet."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = os.environ.get("RECOMP_BACKEND_ARCHIVE")
FILES = ("fetch_lib.sh", "fetch_dxc.sh", "fetch_sdl2.sh", "fetch_wgpu.sh", "setup.sh", "port.sh", "build_units.sh", "runtime.sh")


@unittest.skipUnless(ARCHIVE and shutil.which("bash") and shutil.which("git") and os.name != "nt", "needs the pinned archive, bash and git")
class SetupStepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name) / "setup/backend"
        with zipfile.ZipFile(ARCHIVE) as source:
            source.extractall(cls.folder.name)
        cls.root.parent.mkdir()
        next(Path(cls.folder.name).glob("ps2-native-recomp-*")).rename(cls.root)
        for patch in sorted((ROOT / "patches").glob("*.patch"), key=lambda path: path.name):
            subprocess.run(["git", "apply", "--no-index", "--whitespace=nowarn", str(patch)], cwd=cls.root, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def bash(self, text, **env):
        return subprocess.run(["bash", "-c", text], cwd=self.root, env={**os.environ, **env}, capture_output=True, text=True)

    def fetch(self, content, **env):
        """fetch_lib.sh as the three scripts use it, with a made-up file and a curl that counts its calls."""
        calls = self.root / "calls"
        return self.bash(f"""set -e; here=$PWD; calls={calls}; curl() {{ [ "$1" != --help ] || return 0; echo >> "$calls"; printf %s "{content}" > "$fd_out"; }}
            . scripts/fetch_lib.sh; fetch_begin lib; fetch_download lib "$target" lib.zip https://example.invalid/lib-1.zip "$SHA" || exit 1
            [ "$(fetch_sha256 "$target/lib.zip")" = "$SHA" ]; mv "$target/lib.zip" "$target/lib.a"; [ -z "$STOP" ] || exit 9; fetch_finish""",
            **{"SHA": hashlib.sha256(b"whole").hexdigest(), "STOP": "", **env})

    def setUp(self):
        for path in (self.root / "third_party").glob(".lib-new-*"):
            shutil.rmtree(path)
        shutil.rmtree(self.root / "third_party/lib", ignore_errors=True)
        shutil.rmtree(self.root.parent / "downloads", ignore_errors=True)
        (self.root / "calls").unlink(missing_ok=True)

    def test_stopped_before_the_end(self):
        self.assertEqual(self.fetch("whole", STOP="1").returncode, 9)
        self.assertFalse((self.root / "third_party/lib").exists())
        self.assertEqual(self.fetch("whole").returncode, 0)
        self.assertEqual((self.root / "third_party/lib/lib.a").read_text(), "whole")
        self.assertEqual(list((self.root / "third_party").glob(".lib-new-*")), [])

    def test_kept_download(self):
        kept = self.root.parent / "downloads/lib-1.zip"
        self.fetch("whole")
        self.assertFalse(kept.exists())
        self.fetch("damaged", PS2_KEEP_DOWNLOADS="1")
        self.assertFalse(kept.exists())
        self.fetch("whole", PS2_KEEP_DOWNLOADS="1")
        self.assertEqual(kept.read_text(), "whole")
        before = (self.root / "calls").stat().st_size
        self.assertIn("already downloaded", self.fetch("whole", PS2_KEEP_DOWNLOADS="1").stdout)
        self.assertEqual((self.root / "calls").stat().st_size, before)
        kept.write_text("damaged")
        self.assertEqual(self.fetch("whole", PS2_KEEP_DOWNLOADS="1").returncode, 0)
        self.assertEqual((self.root / "calls").stat().st_size, before + 1)
        self.assertEqual(kept.read_text(), "whole")

    def test_half_folder_of_an_older_version(self):
        half = self.root / "third_party/wgpu-native"
        (half / "lib").mkdir(parents=True)
        (half / "lib/libwgpu_native.a").write_text("half")
        (half / "wgpu.zip").write_text("archive")
        text = (self.root / "scripts/setup.sh").read_text()
        part = text[text.index("for half in"):text.index("if [ ! -f \"$ROOT/third_party/wgpu-native")]
        self.assertIn("replacing wgpu-native", self.bash(f"ROOT=$PWD; {part}").stdout)
        self.assertFalse(half.exists())

    def steps(self, text):
        return [line.split(" ", 2)[1] for line in text.splitlines() if line.startswith("progress")]

    def test_progress_of_the_build(self):
        run = """set -euo pipefail; PS2_JOBS=2; ninja_jobs=-j2; py=(python3)
            ninja() { for i in $(seq $STEPS); do echo "[$i/$STEPS] Building $i"; done; echo note; return "$CODE"; }
            . scripts/setup_progress.sh; . scripts/build_units.sh; mkdir -p out; ps2_ninja out all && echo built || echo "stopped"; """
        shown = self.bash(run, PS2_PROGRESS="1", STEPS="20", CODE="0").stdout
        self.assertEqual((self.steps(shown)[0], self.steps(shown)[-1], len(self.steps(shown))), ("0.31", "0.88", 20))
        self.assertIn("Building the game, step 20 of 20", shown)
        self.assertTrue(shown.endswith("built\n"))
        self.assertEqual((self.root / "out/ninja.log").read_text().splitlines()[-1], "note")
        self.assertIn("stopped", self.bash(run, PS2_PROGRESS="1", STEPS="20", CODE="1").stdout)
        self.assertNotIn("progress", self.bash(run, PS2_PROGRESS="", STEPS="20", CODE="0").stdout)
        again = self.bash(run, PS2_PROGRESS="1", PS2_PROGRESS_SPAN="60 14", STEPS="4", CODE="0").stdout
        self.assertEqual(self.steps(again), ["0.60"] * 4)  # a short run comes before a long one and does not move the number

    def test_every_step_counts_after_a_silence(self):
        shown = self.bash(". scripts/setup_progress.sh; { echo '[1/900] a'; echo '[2/900] b'; sleep 6; echo '[3/900] c'; echo '[4/900] d'; } | ninja_steps 30 58 Building 3>&1 > /dev/null").stdout
        self.assertEqual(shown.splitlines(), ["progress 0.30 Building, step 1 of 900", "progress 0.30 Building, step 3 of 900"])

    def test_the_runtime_takes_its_part_of_the_bar(self):
        run = """set -euo pipefail; ROOT=$PWD; ninja() { for i in $(seq $STEPS); do echo "[$i/$STEPS] Building $i"; done; return "$CODE"; }
            . scripts/setup_progress.sh; . scripts/runtime.sh; mkdir -p rt; touch rt/build.ninja; runtime_build rt || echo stopped; echo "then $build_from $build_width"; """
        shown = self.bash(run, PS2_PROGRESS="1", PS2_PROGRESS_SPAN="28 30", STEPS="62", CODE="0").stdout
        self.assertEqual((self.steps(shown)[0], self.steps(shown)[-1]), ("0.28", "0.46"))
        self.assertIn("then 46 12", shown)
        self.assertIn("then 28 30", self.bash(run, PS2_PROGRESS="1", PS2_PROGRESS_SPAN="28 30", STEPS="0", CODE="0").stdout)
        self.assertIn("stopped", self.bash(run, PS2_PROGRESS="1", STEPS="62", CODE="1").stdout)

    def small_test(self, source, *flags):
        subprocess.run(["c++", "-std=c++20", "-Ihost", f"tests/{source}.cpp", "-o", source, *flags], cwd=self.root, check=True)
        done = subprocess.run([f"./{source}"], cwd=self.root, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("FAIL", done.stdout)

    def test_the_clock_without_a_sound_device(self):
        self.small_test("frame_clock")

    @unittest.skipUnless(shutil.which("sdl2-config"), "needs SDL2's headers")
    def test_the_start_without_a_sound_driver(self):
        self.small_test("start_sdl", *subprocess.run(["sdl2-config", "--cflags", "--libs"], check=True, capture_output=True, text=True).stdout.split())


if __name__ == "__main__":
    unittest.main()
