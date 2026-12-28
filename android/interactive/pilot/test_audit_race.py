import hashlib
import json
import struct
import unittest
from unittest.mock import patch

import audit_clock
from audit_race import GRIDS, REPORT, audit


def drive(game):
    serial, checkpoint = GRIDS[game]
    rate = audit_clock.GRIDS[game][1]
    log = [f"Pilot : state at field {checkpoint}", f"Driver : Boot {serial} Vulkan=1 audio=1"]
    end = checkpoint + 1260 * rate
    for field in range((checkpoint // 250 + 1) * 250, end, 250):
        samples = (field - checkpoint) * 48000 // rate
        log.append(f"Pilot : field {field}, {field // 3} m, 23.0 m/s")
        log.append(f"Driver : Field {field} audio={samples} missed=0 xruns=0")
    log.append(f"Pilot : end at field {end} after {end // 3} m")
    report = [f"{i * 10} 100.00% 23/0 gaps 0 lost 0 left 100/500 cpu 12/8/6 int 2/0/0 battery 36.0 C"
              for i in range(1, 127)]
    header = [f"TEST TOCA Race Driver {game[0]} TEST around libdriver 0123456789ab",
              "[gpu] graphics API: Vulkan (asked for by PS2_GPU_BACKEND)"]
    return "\n".join(log), "\n".join(header + report)


def clock_fixture(game, seconds):
    """Synthetic timers for parser tests only. Never replace a real HUD digest."""
    first, rate, _ = audit_clock.GRIDS[game]
    data = bytearray(b"TOCACLK1")
    values = []
    for i in range(seconds * rate + 1):
        word = struct.pack("<f", i / rate)
        values.append(struct.unpack("<f", word)[0])
        ns = 1_000_000_000 + i * 10**9 // rate
        data.extend(audit_clock.SAMPLE.pack(ns, first + i, *([int.from_bytes(word, "little")] * 3),
                                            i * .25, 0, 120 + i % 10, 255))
    digest = hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()
    return data, f"\nPilot : race clock {seconds} s: end ns {ns}", digest


class RaceTest(unittest.TestCase):
    def test_graphics_driver_selection(self):
        started = REPORT["vulkan_started"]
        log, report = drive("2")
        self.assertTrue(started(report))
        self.assertTrue(started("[gpu] Adreno (Driver Build: test) on Vulkan"))
        self.assertFalse(started("[gpu] no device on Vulkan"))
        self.assertFalse(started(report + "\n[gpu] graphics API: OpenGL"))
        self.assertIn("Vulkan startup unconfirmed in report", audit("2", log, report.replace("Vulkan", "GL"))["issues"])
        self.assertIn("missing or wrong TEST report", audit("2", log, drive("3")[1])["issues"])

    def test_partial_log_is_diagnostic_only(self):
        log = ("12-26 17:01:01.000 12 13 I Driver : Field 16000 audio=48000 missed=0 xruns=0\n"
               "12-26 17:01:06.000 12 13 I Driver : Field 16250 audio=288000 missed=0 xruns=1")
        result = audit("2", log, "")
        self.assertEqual(result["available_log"]["speed_pct"], 100)
        self.assertEqual(result["available_log"]["xruns_delta"], 1)
        self.assertFalse(result["complete_and_within_limits"])
        self.assertIsNone(audit("2", log.replace("16250", "16500"), "")["available_log"])

    def test_both_rates(self):
        for game in GRIDS:
            for seconds in (60, 1200):
                log, report = drive(game)
                data, marker, digest = clock_fixture(game, seconds)
                with (patch.dict(audit_clock.REPLAYS, {("toca" + game, seconds): (None, None, None, digest)}),
                      patch.dict(audit_clock.ENDS, {"3e": {seconds: (0, seconds)}})):
                    result = audit(game, log + marker, report, seconds, data)
                self.assertEqual(result["issues"], [])
                self.assertEqual(result["clock"]["drift_pct"], 0)
                self.assertEqual(result["clock"]["steps"], seconds * audit_clock.GRIDS[game][1])
                self.assertEqual(result["window"]["seconds"], seconds + (0 if game == "3" else 10))
                self.assertEqual(result["fields"][0], 8700 if game == "2" else 7700)

    def test_european_race_against_the_ends(self):
        log, report = drive("3e")
        data, marker, _ = clock_fixture("3e", 60)
        for ends, ok in (((0, 60), True), ((.02, 60.02), True), ((.06, 60.06), False), ((0, 60.02), False), ((0, 59.98), False)):
            with patch.dict(audit_clock.ENDS, {"3e": {60: ends}}):
                self.assertEqual("different race time from the replay without a phone" not in audit("3e", log + marker, report, 60, data)["issues"], ok)
        size = audit_clock.SAMPLE.size                       # one field that repeats the timer of the field before
        at = 8 + 100 * size
        data[at + 12:at + 24] = data[at - size + 12:at - size + 24]
        with patch.dict(audit_clock.ENDS, {"3e": {60: (0, 60)}}):
            self.assertIn("the race timer skipped or repeated a field", audit("3e", log + marker, report, 60, data)["issues"])

    def test_clock_is_required_and_bound_to_run(self):
        log, report = drive("2")
        data, marker, _ = clock_fixture("2", 60)
        self.assertIn("missing race-clock.bin", audit("2", log, report)["issues"])
        for trace, stream, error in ((data, log, "does not belong"), (data[:-1], marker, "length"),
                                     (data, marker, "different race time")):
            with self.assertRaisesRegex(ValueError, error):
                audit_clock.verify("2", 60, trace, stream)

    def test_clock_corruption_and_pause(self):
        data, marker, digest = clock_fixture("3", 60)
        pos = 8 + 100 * audit_clock.SAMPLE.size
        for offset, error in ((8, "missing field"), (12, "inconsistent race timer")):
            broken = data.copy()
            broken[pos + offset] ^= 1
            with self.assertRaisesRegex(ValueError, error):
                audit_clock.verify("3", 60, broken, marker)
        for i in range(100):
            at = 8 + i * audit_clock.SAMPLE.size
            struct.pack_into("<q", data, at, struct.unpack_from("<q", data, at)[0] - 100_000_000)
        with patch.dict(audit_clock.REPLAYS, {("toca3", 60): (None, None, None, digest)}):
            result = audit_clock.verify("3", 60, data, marker)
        self.assertLess(result["drift_pct"], 1)
        self.assertGreater(result["worst_ms"], 100)
        self.assertFalse(result["passes"])

    def test_short_or_missing_row(self):
        log, report = drive("3")
        lines = report.splitlines()
        for incomplete, issue in ((lines[:122], "short report"),
                                  (lines[:60] + lines[61:], "wall times disagree with row speeds")):
            self.assertIn(issue, audit("3", log, "\n".join(incomplete))["issues"])

    def test_wrong_grid_and_truncated_log(self):
        log, report = drive("2")
        for bad in (log.replace("state at field 8000", "state at field 7950"),
                    log.replace("Field 11000", "missing"), log.split("end at field")[0]):
            self.assertGreater(len(audit("2", bad, report)["issues"]), 1)

    def test_car_stopped_and_sound_lost(self):
        log, report = drive("2")
        stopped = log.replace("field 10500, 3500 m", "field 10500, 3416 m")
        self.assertIn("check for a stationary car", audit("2", stopped, report)["issues"])
        self.assertGreater(len(audit("2", log.replace("xruns=0", "xruns=-1"), report)["issues"]), 1)
        self.assertFalse(audit("2", log, report.replace("gaps 0", "gaps 1"))["window"]["passes"])

    def test_one_slow_minute(self):
        log, report = drive("3")
        lines = report.splitlines()
        # 98.5% for one minute keeps the 20-minute average above 99.9%.
        elapsed = 0
        for index, line in enumerate(lines[2:]):
            speed = 98.5 if 7 <= index < 13 else 100
            elapsed += 1000 / speed
            lines[index + 2] = f"{elapsed:.0f} {speed:.2f}% " + line.split(" ", 2)[2]
        result = audit("3", log, "\n".join(lines))
        self.assertGreater(result["window"]["speed"], 99.9)
        self.assertFalse(result["window"]["passes"])
