import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch

import audit_clock
from collect_race import clear_outputs, clock_plan, collect
from test_audit_race import clock_fixture, drive


class CollectionTest(unittest.TestCase):
    def test_plans(self):
        for route, rate, short, long in (("2l", 50, 13500, 70500), ("3", 60, 13460, 81860), ("3e", 50, 12500, 69500)):
            for seconds, stop in ((60, short), (1200, long)):
                plan = clock_plan(route, seconds, {"rate": rate, "last": 0})
                self.assertEqual((plan["clock"], plan["last"]), (seconds, stop))
        old = clock_plan("3", 1260, {"last": 82900, "rate": 60})
        self.assertEqual((old["clock"], old["last"]), (1200, 82900))
        for key in ("record", "check", "half", "skip", "slow"):
            self.assertNotIn("clock", clock_plan("2l", 60, {key: 1}))
            with self.assertRaises(ValueError):
                clock_plan("2l", 60, {"clock": "60", key: 1})
        for route in ("2", "2p", "2m", "3m", "w"):
            self.assertNotIn("clock", clock_plan(route, 60, {}))
            with self.assertRaises(ValueError):
                clock_plan(route, 60, {"clock": "60"})

    def test_clear_requires_confirmation(self):
        bench = Mock()
        bench.sh.return_value = "Permission denied"
        with self.assertRaises(ValueError):
            clear_outputs(bench, "/test")
        self.assertIn("rm -f /test/report.txt /test/race-clock.bin", bench.sh.call_args.args[0])

    def test_cold_and_warm_saved_separately(self):
        data, marker, digest = clock_fixture("3", 1200)
        log, report = drive("3")
        plan = clock_plan("3", 1200, {"last": 0, "rate": 60})
        log = re.sub(r"end at field \d+", f"end at field {plan['last']}", log)
        def pull(action, source, target):
            self.assertEqual(action, "pull")
            target.write_bytes({"/test/race-clock.bin": data, "/test/report.txt": report.encode()}[source])

        with tempfile.TemporaryDirectory() as tmp, patch.dict(audit_clock.REPLAYS, {
                ("toca3", 1200): (None, None, None, digest)}):
            out = Path(tmp)
            for run in ("cold", "warm"):
                (out / f"{run}-stream.log").write_text(log + marker)
                receipt = collect(Mock(adb=pull), "/test", out, run, "3", plan)
                self.assertTrue(json.loads(receipt.read_text())["complete_and_within_limits"])
                self.assertEqual((out / f"{run}-clock.bin").read_bytes(), data)
                with self.assertRaises(FileExistsError):
                    collect(Mock(adb=pull), "/test", out, run, "3", plan)
            self.assertEqual(len(list(out.glob("*-clock.bin"))), 2)

    def test_transfer_failure_or_stale_clock(self):
        data, marker, _ = clock_fixture("2", 60)
        log, report = drive("2")
        def pull(action, source, target):
            if source.endswith("report.txt"):
                target.write_text(report)
            elif payload is not None:
                target.write_bytes(payload)
            return "transfer result"

        for payload, issue in ((None, "missing transfer"), (b"", "empty"), (data[:-1], "length"),
                               (data, "does not belong")):
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp)
                (out / "run-stream.log").write_text(log + marker + "1")
                with self.assertRaisesRegex(ValueError, issue):
                    collect(Mock(adb=pull), "/test", out, "run", "2", {"clock": 60, "last": 13500})
                self.assertTrue((out / "run-report.txt").is_file())
                self.assertFalse(json.loads((out / "run-audit.json").read_text())["complete_and_within_limits"])
