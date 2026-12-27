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

    def test_picture_choices_keep_their_places(self):
        # RecompLauncher remembers the position of a choice, not its name. A name may change; the order may not, and new ones go to the end.
        # The EXE writes the argument itself into display.txt.
        root = Path(__file__).resolve().parents[1]
        settings = json.loads((root / "recomplauncher.json").read_text(encoding="utf-8"))["settings"]
        picture = next(setting for setting in settings if setting["id"] == "aspect")
        self.assertEqual([choice["args"] for choice in picture["choices"]][:3], [[], ["--widescreen"], ["--wide-camera"]])
        exe = (root / "scripts/WrcRecomp.cs").read_text(encoding="utf-8-sig")
        self.assertIn('Pictures = { "--wide-camera", "--widescreen", "--original-aspect" };', exe)
        names = re.search(r"pictures\.Items\.AddRange\(new\[\] \{(.*?)\}\);", exe, re.S).group(1)
        self.assertEqual([word in name for word, name in zip(("Wide race camera", "16:9", "4:3"), re.findall(r'"([^"]+)"', names))], [True] * 3)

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
