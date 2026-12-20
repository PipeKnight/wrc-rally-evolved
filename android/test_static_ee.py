"""Game-free regression tests for the Android overlay packer."""
import tempfile
from pathlib import Path
import unittest

from static_ee import prepare


class OverlayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def source(self, name, soft=""):
        path = self.root / name
        path.mkdir()
        unit = name + "_unit_00AB"
        (path/"units.hpp").write_text(f"#define PS2_LIVE_EE 1\nvoid {unit}();\n")
        (path/(unit+".cpp")).write_text('#include "units.hpp"\n')
        (path/"table.cpp").write_text(
            '#include "units.hpp"\nnamespace gen { const ps2::ModuleInfo kModules[] = {{}}; }\n'
            '#if defined(_WIN32)\n#endif\n*count = 1u; return gen::kModules;\n'
            'void ps2_ee_live_soft() { ' + soft + ' }\n')
        return path

    def test_order_and_checks(self):
        boot = self.source("boot")
        one = self.source("one", "case 0u: *count = 12u; return gen::one_soft;")
        two = self.source("two")
        out = self.root/"out"
        prepare(boot,out,[one,two])
        self.assertIn("    extra_001();\n    extra_002();", (out/"table.cpp").read_text())
        self.assertIn("{gen::one_soft,12u}", (out/"extra_001.cpp").read_text())
        self.assertIn('include "extra_001/units.hpp"', (out/"one_unit_00AB.cpp").read_text())
        self.assertNotIn("PS2_LIVE_EE", (out/"extra_001/units.hpp").read_text())

    def test_unknown_check_and_duplicate(self):
        boot = self.source("boot")
        with self.assertRaisesRegex(ValueError,"entry checks"):
            prepare(self.source("bad", "case 1u: break;"), self.root/"badout")
        with self.assertRaisesRegex(ValueError,"Duplicated"):
            prepare(boot,self.root/"out",[boot])

    def test_missing_unit(self):
        boot = self.source("boot")
        (boot/"units.hpp").write_text("#define PS2_LIVE_EE 1\nvoid wrong_unit_0000();\n")
        with self.assertRaisesRegex(ValueError,"Incomplete"):
            prepare(boot,self.root/"out")
