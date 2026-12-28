from pathlib import Path
import ctypes as c
import os
import unittest
from offline_probe import inspect_output
from build_touch import verify
from relink_vu import combine
from relink_ee import instrument


class Contact(c.Structure):
    _fields_ = [("id", c.c_longlong), ("held", c.c_int), ("origin", c.c_int), ("amount", c.c_int)]


@unittest.skipUnless(os.getenv("PS2_TOUCH_TEST_LIB"), "Set PS2_TOUCH_TEST_LIB to a native library for this host")
class TouchTests(unittest.TestCase):
    def setUp(self):
        self.lib = c.CDLL(os.environ["PS2_TOUCH_TEST_LIB"])
        self.lib.pad_touch.argtypes = [c.POINTER(Contact), c.c_longlong, c.c_int, c.c_int, c.c_int]
        self.lib.pad_cancel.argtypes = [c.POINTER(Contact)]
        self.lib.pad_cancel.restype = None
        self.lib.pad_merge.argtypes = [c.POINTER(Contact), c.POINTER(c.c_ubyte)]
        self.lib.pad_merge.restype = None
        self.pad = (Contact * 3)()

    def touch(self, *args):
        return self.lib.pad_touch(self.pad, *args)

    def axes(self, base=(128, 0, 0)):
        a = (c.c_ubyte * 3)(*base)
        self.lib.pad_merge(self.pad, a)
        return list(a)

    def test_multi(self):
        self.touch(0, 0, 2000, 6500)
        self.touch(1 << 40, 0, 8500, 7250)
        self.touch(2, 0, 6200, 4500)
        self.touch(0, 1, 200, 2000)
        self.assertEqual(self.axes(), [0, 127, 255])
        self.assertEqual(self.axes((127, 185, 0)), [0, 185, 255])
        self.touch(0, 1, 8500, 4500)
        self.assertEqual(self.axes(), [255, 127, 255])
        self.touch(1 << 40, 2, 0, 0)
        self.assertEqual(self.axes(), [255, 0, 255])
        self.lib.pad_cancel(self.pad)
        self.assertEqual(self.axes((33, 99, 14)), [33, 99, 14])

    def test_capture(self):
        self.assertFalse(self.touch(1, 0, 2000, 1000))
        self.assertTrue(self.touch(1, 0, 8000, 4500))
        self.assertFalse(self.touch(2, 0, 8000, 9000))
        self.assertFalse(self.touch(1, 0, 1000, 9000))
        self.assertFalse(self.touch(2, 2, 0, 0))
        self.assertEqual(self.axes(), [128, 255, 0])
        self.assertTrue(self.touch(1, 1, 6200, 20000))
        self.assertEqual(self.axes(), [128, 0, 0])


class OfflineTests(unittest.TestCase):
    def test_interpreter_fallback_is_narrow(self):
        halt = "        missing_code(c, pc);\n        return;"
        changed = instrument(halt)
        self.assertIn("pc < 0x02000000u && !(pc & 3u)", changed)
        self.assertIn("return interpret(c, 0u, depth);", changed)
        self.assertTrue(changed.endswith(halt))
        for invalid in ("", halt + halt, changed):
            with self.assertRaises(ValueError):
                instrument(invalid)

    def test_missing_ee_even_with_success_exit(self):
        message = "[ee] stopped after 0 frames, 378013 cycles: missing code at 0x00380680"
        result = inspect_output(message, [], 600)
        self.assertFalse(result["reached"])
        self.assertEqual(result["alerts"], 1)
        self.assertEqual(result["missing_ee"], "0x00380680")

    def test_missing_frame_or_live(self):
        rows = [f"{i} 17 1 0 0 500 2 65".split() for i in [3, 4, 5]]
        log = "[ee] stopped after 5 frames, 100 cycles: frame limit reached"
        self.assertTrue(inspect_output(log, rows, 5)["reached"])
        self.assertFalse(inspect_output(log, rows[::2], 5)["reached"])
        self.assertFalse(inspect_output(log, [], 5)["reached"])
        self.assertEqual(inspect_output(log+"\n[ee-live] missing", rows, 5)["alerts"], 1)
        self.assertEqual(inspect_output(log, rows, 5)["interpreted"], 6)

    def test_combine(self):
        prefix = "const ps2::vu::Program kVuPrograms[] = {\n"
        old = prefix + "{0x1, vu0_x, 0},\n};"
        new = prefix + "{0x2, vu1_y, 1},\n};"
        self.assertIn("2u);", combine(old, new))
        with self.assertRaises(ValueError):
            combine(old, old)
        with self.assertRaises(ValueError):
            combine(old, new.replace("};", "{0x1, vu0_x, 0},\n};"))

    def test_reject_host_binary(self):
        with self.assertRaises(ValueError):
            verify(Path(__file__), 183)
