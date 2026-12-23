import runpy
import unittest
from pathlib import Path

context = runpy.run_path(str(Path(__file__).with_name('Check-VoiceTrace.py')))['event_context']


class EventContextTest(unittest.TestCase):
    def test_partial_window_and_response_delay(self):
        bus = [(1, 200, 300, 2400), (2, 0, 0, 7200), (3, 500, 300, 128)]
        self.assertEqual(list(context(bus, [7021, 7033], 7021, 60, 100)), [(2, [7021])])

    def test_unrelated_event_does_not_explain_a_gap(self):
        bus = [(i, 0, 0, 4800 if i == 9 else 100) for i in range(1, 11)]
        self.assertEqual(list(context(bus, [1, 31, 46], 1, 50, 100)), [(9, [31])])
        self.assertEqual(list(context(bus, [1], 1, 50, 100)), [(9, [])])

    def test_bad_timing(self):
        for args in (([5], 0, 50, 100), ([0, 0], 0, 50, 100), ([0], 0, 30, 100)):
            with self.assertRaises(ValueError):
                list(context([(1, 0, 0, 10)], *args))


if __name__ == '__main__':
    unittest.main()
