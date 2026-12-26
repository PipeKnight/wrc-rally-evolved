"""Windows names every patch, Linux and macOS take the whole folder. Both have to be the same set, in the same order.

Windows also keeps the patched sources of the version before and takes the released patches off to see which are there. A released patch that
changes, moves or goes makes that update fail, so a change to one is a new patch at the end of the list."""
import hashlib
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
# After each release: the number of patches in it and what released() prints for them.
RELEASED = (113, "005e010702165ef4ce07bd128fd656b86980969bc2da0b66fb2bc446cce74dbd")  # v0.2.27


def listed():
    script = (ROOT / "scripts/Run-Windows.ps1").read_text(encoding="utf-8-sig")
    return re.findall(r"'([\w.-]+\.patch)'", script.split("$patches = @(", 1)[1].split("')", 1)[0] + "'")


def released(count):
    digest = hashlib.sha256()
    for name in listed()[:count]:
        digest.update(name.encode() + b"\n" + (ROOT / "patches" / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


class PatchListTests(unittest.TestCase):
    def test_windows_names_every_patch(self):
        named = listed()
        folder = sorted(path.name for path in (ROOT / "patches").glob("*.patch"))
        self.assertEqual(sorted(named), folder)
        speed = [name for name in named if name.startswith("speed-")]
        self.assertEqual(speed, sorted(speed))

    def test_released_patches_stay_as_they_are(self):
        self.assertEqual(released(RELEASED[0]), RELEASED[1], "a released patch changed; put the change into a new patch at the end")


if __name__ == "__main__":
    unittest.main()
