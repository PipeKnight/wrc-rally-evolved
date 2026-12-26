"""Check what RecompLauncher is told about Play."""
import json
from pathlib import Path
import unittest


class LauncherProfileTests(unittest.TestCase):
    def test_play_opens_the_game(self):
        # --direct skips our disc picker. RecompLauncher counts this as Straight to Game.
        profile = Path(__file__).resolve().parents[1] / "recomplauncher.json"
        start = json.loads(profile.read_text(encoding="utf-8"))["start"]
        self.assertEqual(start["opens"], "game")
        self.assertIn("--direct", start["args"])


if __name__ == "__main__":
    unittest.main()
