import io
from pathlib import Path
import runpy
import unittest

tool = runpy.run_path(str(Path(__file__).with_name("Measure-FrameTime.py")))


class FrameTimeTest(unittest.TestCase):
    def trace(self, rows):
        return list(tool["intervals"](io.StringIO(tool["HEADER"] + "\n" + rows)))

    def test_cpu_occupancy_and_waits(self):
        rows = "1 20.00 30.00 2.00 1.00 15 3 50\n" * 500
        self.assertEqual(self.trace(rows), [(10, 500, 50, 20, 20, 1.5, 10, 5, 1500)])

    def test_spike_and_partial_interval(self):
        rows = "1 20 30 1 1 0 0 20\n" * 499 + "500 500 10 5 0 10 2 0\n501 25 0 0 0 0 0 30\n"
        first, rest = self.trace(rows)
        self.assertEqual(first[3:5], (20, 500))
        self.assertEqual(rest[1:5], (1, 40, 25, 25))

    def test_invalid_input(self):
        for row in ("", "1 nan 0 0 0 0 0 0\n", "1 -1 0 0 0 0 0 0\n", "1 2 3\n"):
            with self.assertRaises(ValueError):
                self.trace(row)


if __name__ == "__main__":
    unittest.main()
