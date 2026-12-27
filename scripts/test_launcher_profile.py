"""Check what RecompLauncher is told about Play."""
import json
from pathlib import Path
import re
import unittest


class LauncherProfileTests(unittest.TestCase):
    def test_play_opens_the_game(self):
        # --direct skips our disc picker. RecompLauncher counts this as Straight to Game.
        profile = Path(__file__).resolve().parents[1] / "recomplauncher.json"
        start = json.loads(profile.read_text(encoding="utf-8"))["start"]
        self.assertEqual(start["opens"], "game")
        self.assertIn("--direct", start["args"])

    def test_fast_opening(self):
        # Off by default, known to both launchers, and the same number of frames in every script that starts the game.
        root = Path(__file__).resolve().parents[1]
        settings = json.loads((root / "recomplauncher.json").read_text(encoding="utf-8"))["settings"]
        opening = next(setting for setting in settings if setting["id"] == "opening")
        self.assertEqual([choice["args"] for choice in opening["choices"]], [[], ["--fast-opening"]])
        text = {name: (root / "scripts" / name).read_text(encoding="utf-8-sig")
                for name in ("AppRun", "WrcRecomp.cs", "Run-Windows.ps1", "Run-PreparedWindows.py")}
        self.assertIn("--fast-opening) export PS2_FAST_OPENING=1", text["AppRun"])
        self.assertIn('case "--fast-opening": Environment.SetEnvironmentVariable("PS2_FAST_OPENING", "1")', text["WrcRecomp.cs"])
        self.assertIn("'PS2_FAST_OPENING', 'PS2_OPENING_FRAMES',", text["Run-Windows.ps1"])
        frames = [re.search(pattern, text[name]).group(1) for name, pattern in (
            ("AppRun", r"PS2_OPENING_FRAMES:-(\d+)"), ("Run-Windows.ps1", r"PS2_OPENING_FRAMES = '(\d+)'"),
            ("Run-PreparedWindows.py", r'"PS2_OPENING_FRAMES"\] = "(\d+)"'))]
        self.assertEqual(len(set(frames)), 1, frames)

    def test_settings_of_the_exe_arrive(self):
        # Run-Windows.ps1 clears the environment before it starts the game. What the EXE sets has to be on its list.
        scripts = Path(__file__).resolve().parent
        exe = (scripts / "WrcRecomp.cs").read_text(encoding="utf-8-sig")
        script = (scripts / "Run-Windows.ps1").read_text(encoding="utf-8-sig")
        kept = set(re.findall(r"'(\w+)'", re.search(r"-Quiet -Keep (.*?)\n\s+\$", script, re.S).group(1)))
        sent = set(re.findall(r'SetEnvironmentVariable\("(PS2_\w+)"', exe))
        self.assertTrue(sent)
        self.assertEqual(sent - kept, set())


if __name__ == "__main__":
    unittest.main()
