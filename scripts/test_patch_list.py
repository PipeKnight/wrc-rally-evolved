"""Windows names every patch, Linux and macOS take the whole folder. Both have to be the same set, in the same order."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PatchListTests(unittest.TestCase):
    def test_windows_names_every_patch(self):
        script = (ROOT / "scripts/Run-Windows.ps1").read_text(encoding="utf-8-sig")
        listed = script.split("$patches = @(", 1)[1].split("')", 1)[0] + "'"
        named = re.findall(r"'([\w.-]+\.patch)'", listed)
        folder = sorted(path.name for path in (ROOT / "patches").glob("*.patch"))
        self.assertEqual(sorted(named), folder)
        speed = [name for name in named if name.startswith("speed-")]
        self.assertEqual(speed, sorted(speed))


if __name__ == "__main__":
    unittest.main()
