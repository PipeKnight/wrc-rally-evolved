import unittest

from timing_report import report
from run_pilot import ROUTES, validate

def block(f, gpu=1, fast=0, pid=42):
    return (f"12-20 10:35:28.547 {pid} 43 I PS2Pilot: timing field={f} fast={fast} "
            f"wall_ms=20 p95_ms=24 max_ms=40 main_cpu_ms=4 process_cpu_ms=5 other_cpu_ms=1 "
            f"timestamps={gpu} gpu_sample_ms={0.75 if gpu else -1} samples={gpu*60} passes=100 vu1i_delta=3")

TICK="12-20 10:35:28.500 42 95 I PS2Pilot: gpu_tick_ns=52.0833321"

class TestTimings(unittest.TestCase):
    def test_old_log_has_no_millisecond_estimate(self):
        self.assertIsNone(report([block(100)],0,100)["gpu_sample_ms_per_pass"])
        self.assertIsNone(report([TICK.replace("42 ","40 "),block(100)],0,100)["gpu_tick_ns"])

    def test_pass_units(self):
        from pass_report import summarize
        rows=[f"{i} 0 raster 41000000 1 1" for i in range(8)]
        self.assertEqual(summarize(rows)["measured_ms_per_field"],41)
        for bad in (rows[:-1],rows+["9 1"],[line.replace("41000000","0") for line in rows]):
            with self.assertRaises(ValueError): summarize(bad)

    def test_weight_wait_windows(self):
        from wait_report import summarize
        def row(n,t):
            return f"[wait-stats] f{n} 13 frames/s, game pictures 4 of 4 refreshes (copied), 74 ms/frame; emulation thread waits {t} ms/frame (present 0 in 0 waits, download {t} in 3, vu-fence+other 0 in 0, state 0, ring-full 0)"
        series=[row(100,10),row(110,40),row(130,55),row(150,80)]
        self.assertEqual(summarize(series,100,140)["download_wait_ms"],50)
        with self.assertRaises(ValueError): summarize(series,115,140)

    def test_routes(self):
        for route in ROUTES.values():
            validate(route)

    def test_units(self):
        values=report([TICK,block(100),block(200)],0,200)
        self.assertEqual(values['fields_per_s'],50)
        self.assertEqual(values['sampled_passes'],120)
        self.assertEqual(values['gpu_sample_ms_per_pass'],0.75)
        self.assertEqual(values['vu1_interpreted'],6)

    def test_missing_gpu(self):
        for line in (block(100,0),block(100,0).replace("timestamps=0","timestamps=1")):
            self.assertIsNone(report([TICK,line],0,100)['gpu_sample_ms_per_pass'])

    def test_refuse_invalid_benchmarks(self):
        for pair in ([block(100),block(200,pid=44)], [block(100,fast=1),block(200)],
                     [block(100),block(100)], [block(200)]):
            with self.assertRaises(ValueError): report(pair,0,200)

    def test_worker_samples_replace_inline_placeholder(self):
        main=block(100,0)
        gpu="12-20 10:35:28.549 42 95 I PS2Pilot: render field=100 render_cpu_ms=0.8 timestamps=1 gpu_sample_ms=1.25 samples=40 passes=110"
        values=report([TICK,main,gpu],0,100)
        self.assertEqual(values['render_cpu_ms'],0.8)
        self.assertEqual(values['gpu_sample_ms_per_pass'],1.25)
        self.assertEqual(values['sampled_passes'],40)
        with self.assertRaises(ValueError):
            report([main,gpu,block(200,0)],0,200)
