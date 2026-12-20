import unittest
from screen_run import audio_window
from native_coverage import specialize
from pathlib import Path

class TestAndroidProfile(unittest.TestCase):
    def test_moving_window(self):
        from run_pilot import ROUTES,validate
        for route in ROUTES.values():
            validate(route)
        for invalid in ([14300,14300],[14000,14300],[14301,14500],[14500,16000]):
            with self.assertRaises(AssertionError):
                validate(dict(ROUTES["wrc"],moving=invalid))

    def test_audio(self):
        def log(*pairs):
            return "\n".join(f"PS2Pilot: sound field={f} xruns={n} delta=1" for f,n in pairs)
        self.assertEqual(audio_window(log((100,130),(200,140),(300,142),(400,143)),200,400),3)
        for incomplete in ([(100,1),(300,2)],[(100,9),(200,2)],[(100,-1),(200,-1)],[]):
            self.assertIsNone(audio_window(log(*incomplete),100,200))

    def test_coverage(self):
        refs=list(Path.cwd().glob("engine*/runtime/src/gs/gpu/gs.wgsl.ref"))
        if not refs:self.skipTest("No local reference shader")
        for path in refs:
            shader=specialize(path.read_text())
            self.assertEqual(specialize(shader),shader)
            self.assertEqual(shader.count("s = covered_setup("),4)
            self.assertLess(shader.index("!edge_in(s0"),shader.index("s = covered_setup("))
            self.assertIn("fetch_at(s,",shader)
