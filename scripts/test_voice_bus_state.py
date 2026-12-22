import runpy
import unittest
from pathlib import Path

read = runpy.run_path(str(Path(__file__).with_name('Check-VoiceTrace.py')))['bus_states']


class BusStateTest(unittest.TestCase):
    def test_idle_keyed_muted_and_pitch_hold(self):
        rows = ['[bus-state] 1 0:0-11 0 0 0', '[bus-state] 2 0:0-11 4800 0 4800',
                '[bus-state] 3 0:0-11 4800 4800 0']
        self.assertEqual(read(rows, 0, 0, 11, [(1,), (2,), (3,)]),
                         {1: (0, 0, 0), 2: (4800, 0, 4800), 3: (4800, 4800, 0)})

    def test_older_trace(self):
        self.assertEqual(read(['[bus] 1 0:0-11 0 0 4800'], 0, 0, 11, [(1,)]), {})

    def test_incomplete_or_inconsistent(self):
        ok = '[bus-state] 1 0:0-11 3296 1056 3264'
        for data in ([ok], [ok, ok], [ok, ok.replace('1 0:', '2 1:')],
                     [ok, '[bus-state] 2 0:0-11 31 0 0'],
                     [ok, '[bus-state] 2 0:0-11 32 64 32'],
                     [ok, '[bus-state] 2 0:0-11 4800 0 4832']):
            with self.assertRaises(ValueError):
                read(data, 0, 0, 11, [(1,), (2,)])
