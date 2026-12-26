import unittest

from audit_race import GRIDS, audit


def drive(game):
    serial, checkpoint, rate, _ = GRIDS[game]
    log = [f"Pilot : state at field {checkpoint}", f"Driver : Boot {serial} Vulkan=1 audio=1"]
    end = checkpoint + 1260 * rate
    for field in range((checkpoint // 250 + 1) * 250, end, 250):
        samples = (field - checkpoint) * 48000 // rate
        log.append(f"Pilot : field {field}, {field // 3} m, 23.0 m/s")
        log.append(f"Driver : Field {field} audio={samples} missed=0 xruns=0")
    log.append(f"Pilot : end at field {end} after {end // 3} m")
    report = [f"{i * 10} 100.00% 23/0 gaps 0 lost 0 left 100/500 cpu 12/8/6 int 2/0/0 battery 36.0 C"
              for i in range(1, 127)]
    return "\n".join(log), "\n".join(report)


class RaceTest(unittest.TestCase):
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
            result = audit(game, *drive(game))
            self.assertEqual(result["issues"], [])
            self.assertEqual(result["window"]["seconds"], 1200)

    def test_short_or_missing_row(self):
        log, report = drive("3")
        lines = report.splitlines()
        for incomplete in (lines[:120], lines[:60] + lines[61:]):
            self.assertFalse(audit("3", log, "\n".join(incomplete))["complete_and_within_limits"])

    def test_wrong_grid_and_truncated_log(self):
        log, report = drive("2")
        for bad in (log.replace("state at field 8000", "state at field 7950"),
                    log.replace("Field 11000", "missing"), log.split("end at field")[0]):
            self.assertFalse(audit("2", bad, report)["complete_and_within_limits"])

    def test_car_stopped_and_sound_lost(self):
        log, report = drive("2")
        stopped = log.replace("field 10500, 3500 m", "field 10500, 3416 m")
        self.assertIn("check for a stationary car", audit("2", stopped, report)["issues"])
        self.assertFalse(audit("2", log.replace("xruns=0", "xruns=-1"), report)["complete_and_within_limits"])
        self.assertFalse(audit("2", log, report.replace("gaps 0", "gaps 1"))["complete_and_within_limits"])

    def test_one_slow_minute(self):
        log, report = drive("3")
        lines = report.splitlines()
        # 98.5% for one minute keeps the 20-minute average above 99.9%.
        elapsed = 0
        for index, line in enumerate(lines):
            speed = 98.5 if 7 <= index < 13 else 100
            elapsed += 1000 / speed
            lines[index] = f"{elapsed:.0f} {speed:.2f}% " + line.split(" ", 2)[2]
        result = audit("3", log, "\n".join(lines))
        self.assertGreater(result["window"]["speed"], 99.9)
        self.assertFalse(result["complete_and_within_limits"])
