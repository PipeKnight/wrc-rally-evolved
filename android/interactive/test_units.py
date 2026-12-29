"""units.py names every engine file that must be compiled from the patched folder."""
import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import units

ENGINE = {
    "src/system.cpp": '#include "gs/queue.hpp"\nint system_thread() { return kIdle; }\n',
    "src/gs/gs.cpp": '#include "queue.hpp"\n',
    "src/hw.cpp": '#include "hw.hpp"\n',
    "src/hw.hpp": '#include "ps2/video.hpp"\n',
    "src/gs/queue.hpp": "enum { kIdle };\n",
    "include/ps2/video.hpp": "\n",
    "src/cop.cpp": "#include <vector>\n",
}


class Units(unittest.TestCase):
    def run_units(self, change, compiled, *options):
        with tempfile.TemporaryDirectory() as folder:
            trees = pathlib.Path(folder, "engine"), pathlib.Path(folder, "patched")
            for tree, files in zip(trees, (ENGINE, ENGINE | change)):
                for name, text in files.items():
                    (tree / name).parent.mkdir(parents=True, exist_ok=True)
                    (tree / name).write_text(text)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = units.main([*options, *map(str, trees), *compiled])
            return code, [pathlib.Path(line).name for line in out.getvalue().split()]

    def test_nothing_changed(self):
        self.assertEqual(self.run_units({}, [], "--check"), (0, []))

    def test_changed_file_is_missing(self):
        change = {"src/system.cpp": "int other;\n"}
        self.assertEqual(self.run_units(change, ["/x/gs.cpp"], "--check-changed"), (1, ["system.cpp"]))
        self.assertEqual(self.run_units(change, ["/x/gs.cpp", "/x/system.cpp"], "--check-changed"), (0, []))

    def test_changed_header_reaches_its_users(self):
        change = {"src/gs/queue.hpp": "enum { kNew, kIdle };\n"}
        self.assertEqual(self.run_units(change, ["gs.cpp"]), (0, ["system.cpp"]))
        self.assertEqual(self.run_units(change, ["gs.cpp"], "--check")[0], 1)
        self.assertEqual(self.run_units(change, ["gs.cpp"], "--check-changed")[0], 0)

    def test_header_through_a_header(self):
        self.assertEqual(self.run_units({"include/ps2/video.hpp": "int more;\n"}, [])[1], ["hw.cpp"])

    def test_no_engine(self):
        with self.assertRaises(SystemExit) as stop:
            units.main(["--check", "/nowhere/a", "/nowhere/b"])
        self.assertTrue(stop.exception.code)


if __name__ == "__main__":
    unittest.main()
