"""The folder of the patched sources is named after the archive and the patches. The launchers have to agree on the name."""
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parent
PATCHES = SCRIPTS.parent / "patches"


def name(patches):
    launcher = runpy.run_path(str(SCRIPTS / "Run-PreparedWindows.py"))
    launcher["backend_name"].__globals__["PATCHES"] = patches
    return launcher["backend_name"]()


class BackendNameTests(unittest.TestCase):
    def test_every_change_to_the_patches_gives_another_name(self):
        with tempfile.TemporaryDirectory() as folder:
            patches = Path(folder) / "patches"
            shutil.copytree(PATCHES, patches)
            seen = [name(patches)]
            self.assertRegex(seen[0], r"^backend-[0-9a-f]{12}$")
            first, *_, last = sorted(patches.glob("*.patch"))
            first.write_bytes(first.read_bytes() + b"\n")
            seen.append(name(patches))
            last.rename(patches / "zz.patch")
            seen.append(name(patches))
            (patches / "zz.patch").unlink()
            seen.append(name(patches))
            self.assertEqual(len(set(seen)), 4)
            (patches / "LICENSE").write_text("not a patch")
            self.assertEqual(name(patches), seen[-1])

    @unittest.skipUnless(sys.platform.startswith("linux"), "the launcher of the Linux package")
    def test_linux_forms_the_same_name(self):
        launcher = (SCRIPTS / "AppRun").read_text(encoding="utf-8")
        function = re.search(r"^backend_name\(\) \{\n.*?^\}\n", launcher, re.M | re.S)[0]
        run = subprocess.run(["bash", "-euo", "pipefail", "-c", 'support=$1\n' + function + "backend_name", "bash", PATCHES.parent],
                             capture_output=True, text=True, check=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})
        self.assertEqual("backend-" + run.stdout.strip(), name(PATCHES))

    def test_the_pinned_archive_is_the_same_everywhere(self):
        pinned = {re.search(r"\b4548[0-9a-f]{60}\b", (SCRIPTS / file).read_text(encoding="utf-8-sig").lower())[0]
                  for file in ("AppRun", "Run-PreparedWindows.py", "Run-Windows.ps1", "Package-Linux.sh")}
        self.assertEqual(len(pinned), 1)


if __name__ == "__main__":
    unittest.main()
