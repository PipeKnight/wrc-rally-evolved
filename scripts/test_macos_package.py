"""Package-macOS.sh says which step failed, and tries again when the tool for disk images fails."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TEXT = (Path(__file__).with_name("Package-macOS.sh")).read_text(encoding="utf-8")


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "a bash script")
class PackageMacTests(unittest.TestCase):
    def run_block(self, failures):
        head = TEXT[TEXT.index("set -E"):TEXT.index("[[ $(uname")]
        block = TEXT[TEXT.index("# The tool fails at times"):TEXT.index("hdiutil attach")]
        with tempfile.TemporaryDirectory() as folder:
            script = f"""{head}
sleep() {{ :; }}
hdiutil() {{ echo x >> calls; if (( $(wc -l < calls) <= {failures} )); then echo 'hdiutil: create failed - Resource busy' >&2; return 1; fi; }}
base=Game; stage=stage; dmg=game.dmg
{block}
echo created
false
echo never
"""
            run = subprocess.run(["bash", "-c", script], cwd=folder, capture_output=True, text=True, check=False)
            return run, len((Path(folder) / "calls").read_text().split())

    def test_a_disk_image_after_two_failures(self):
        run, calls = self.run_block(2)
        self.assertEqual((run.stdout, calls), ("created\n", 3), run.stderr)

    def test_it_ends_after_three(self):
        run, calls = self.run_block(9)
        self.assertEqual((run.returncode, run.stdout, calls), (1, "", 3), run.stderr)
        self.assertIn("could not create the disk image", run.stderr)
        self.assertIn("Resource busy", run.stderr)

    def test_a_failed_step_is_named(self):
        run, _ = self.run_block(0)
        self.assertEqual((run.returncode, run.stdout), (1, "created\n"), run.stderr)
        self.assertRegex(run.stderr, r"Package-macOS.sh: line \d+ failed with 1: false")


if __name__ == "__main__":
    unittest.main()
