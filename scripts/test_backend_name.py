"""The verified SDK includes the game profile. All launchers must use the same pin."""
from pathlib import Path
import re
import runpy
import unittest


SCRIPTS = Path(__file__).resolve().parent
SDK = runpy.run_path(str(SCRIPTS / "ps2nr_sdk.py"))


class BackendNameTests(unittest.TestCase):
    def test_setup_and_direct_share_the_same_sdk(self):
        setup = (SCRIPTS / "Run-Windows.ps1").read_text(encoding="utf-8-sig")
        direct = (SCRIPTS / "Run-PreparedWindows.py").read_text(encoding="utf-8")
        rev, suffix = SDK["REV"], SDK["SHA256"][:12]
        self.assertIn(f"$backendRevision = '{rev}'", setup)
        self.assertIn(f'BACKEND_REVISION = "{rev}"', direct)
        self.assertIn(f'$backend = Join-Path $setup "ps2-native-recomp-$backendRevision-{suffix}"', setup)
        self.assertIn(f'backend = args.SetupDirectory / f"ps2-native-recomp-{{BACKEND_REVISION}}-{suffix}"', direct)
        self.assertNotIn("Install-PatchedBackend", setup)

    def test_unix_cache_and_windows_use_the_same_pin(self):
        for name in ("AppRun", "Run-Windows.ps1", "Package-Linux.sh"):
            script = (SCRIPTS / name).read_text(encoding="utf-8-sig")
            self.assertIn(SDK["SHA256"], script.lower(), name)
        launcher = (SCRIPTS / "AppRun").read_text(encoding="utf-8")
        self.assertIn("revision=" + SDK["REV"], launcher)
        self.assertIn('linux-ps2-native-recomp-$revision-' + SDK["SHA256"][:12] + '-$runner_revision', launcher)
        self.assertNotRegex(launcher, r"git\s+apply")
        mac = (SCRIPTS / "Package-macOS.sh").read_text(encoding="utf-8")
        self.assertIn("s/linux-ps2-native-recomp/mac-ps2-native-recomp/g", mac)
        self.assertIn('digest[:12] + "-" + settings["runner_revision"]', mac)


if __name__ == "__main__":
    unittest.main()
