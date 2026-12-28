"""Cross-check a TEST drive. The log alone cannot certify the game clock or audible output.

Usage: python audit_race.py 2|3|3e RUN.log RUN-report.txt [--seconds 60] [--clock race-clock.bin]
Keep both inputs private. The log is from logcat -d -s Pilot Driver.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import runpy
import audit_clock


REPORT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "report-check.py"))
GRIDS = {"2": ("SLES_526.38", 8000), "3": ("SLUS_211.82", 7100), "3e": ("SLES_530.87", 7100)}
MOTION = re.compile(r"Pilot\s*: field (\d+), (\d+) m, [\d.]+ m/s")
SOUND = re.compile(r"Driver\s*: Field (\d+) audio=(\d+) missed=(\d+) xruns=(-?\d+)")


def trace_summary(log, rate):
    """Measure only consecutive logcat samples. The buffer may have lost the start."""
    stamps = []
    for line in log.splitlines():
        match = SOUND.search(line)
        if not match:
            continue
        try:
            # logcat omits the year. Use a leap year so 29 February parses too.
            at = datetime.strptime("2000-" + line[:18], "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            return None
        stamps.append((at, *map(int, match.groups())))
    if len(stamps) < 2 or any(b[1] != a[1] + 250 or b[0] <= a[0] for a, b in zip(stamps, stamps[1:])):
        return None
    start, end = stamps[0], stamps[-1]
    duration = (end[0] - start[0]).total_seconds()
    return {"first": start[1], "last": end[1], "samples": len(stamps),
            "wall_s": duration, "speed_pct": round(100 * (end[1] - start[1]) / (duration * rate), 5),
            "missed_delta": end[3] - start[3], "xruns_delta": end[4] - start[4] if min(r[4] for r in stamps) >= 0 else None}


def audit(game, log, report, seconds=1200, clock=None):
    serial, checkpoint = GRIDS[game]
    if seconds not in (60, 1200):
        raise ValueError("use a minute or twenty minutes")
    first, rate, _ = audit_clock.GRIDS[game]
    last = first + seconds * rate
    # DTM starts 14 seconds after restore. Include both partial rows in the
    # report screen. Only the per-field trace measures its exact boundaries.
    lead = (first - checkpoint) // (10 * rate)
    row_end = (last - checkpoint + 10 * rate - 1) // (10 * rate)
    issues = []
    result = {"fields": [first, last], "issues": issues, "available_log": trace_summary(log, rate)}
    if clock is not None:
        try:
            result["clock"] = audit_clock.verify(game, seconds, clock, log)
            if not result["clock"]["passes"]:
                issues.append("clock drift, speed or pause outside limits")
        except ValueError as exc:
            issues.append(str(exc))
    else:
        issues.append("missing race-clock.bin")
    if re.findall(r"Pilot\s*: state at field (\d+)", log) != [str(checkpoint)]:
        issues.append("missing or wrong checkpoint")
    if f"Boot {serial} Vulkan=1 audio=1" not in log:
        issues.append("missing Vulkan and audio boot")
    if not report.startswith(f"TEST TOCA Race Driver {game[0]} TEST around libdriver "):
        issues.append("missing or wrong TEST report")
    if not REPORT["vulkan_started"](report):
        issues.append("Vulkan startup unconfirmed in report")
    ends = re.findall(r"Pilot\s*: end at field (\d+) after (\d+) m", log)
    if len(ends) != 1 or int(ends[0][0]) < last:
        issues.append("missing or early stop")
    else:
        result.update(end_field=int(ends[0][0]), distance_m=int(ends[0][1]))

    # The nearest log samples enclose the entire window. A gap in logcat is
    # missing evidence, not proof that the car stopped or sound broke up.
    low, high = first // 250 * 250, (last + 249) // 250 * 250
    expected = list(range(low, high + 1, 250))
    for kind, pattern in (("motion", MOTION), ("audio", SOUND)):
        samples = [tuple(map(int, row)) for row in pattern.findall(log) if low <= int(row[0]) <= high]
        result[kind + "_samples"] = len(samples)
        if [row[0] for row in samples] != expected:
            issues.append(f"incomplete {kind} trace")
            continue
        if kind == "motion":
            result["minimum_travel_m"] = min(b[1] - a[1] for a, b in zip(samples, samples[1:]))
            if result["minimum_travel_m"] <= 0:
                issues.append("check for a stationary car")
        else:
            result["audio_trace_fields"] = [low, high]
            result["audio_frames"] = samples[-1][1] - samples[0][1]
            if any(row[2:] != samples[0][2:] or row[3] < 0 for row in samples):
                issues.append("lost audio, xruns or unavailable xrun counter")
            if any(b[1] - a[1] != 250 * 48000 // rate for a, b in zip(samples, samples[1:])):
                issues.append("unexpected audio frame count")

    rows = [m for line in report.splitlines() if (m := REPORT["ROW"].match(line))]
    result["full_rows"] = len(rows)
    if len(rows) < row_end:
        issues.append("short report")
    else:
        rows = rows[:row_end]
        times = [0] + [int(row[1]) for row in rows]
        # Wall times are printed to the nearest second, row speeds to 0.01%.
        elapsed = 0.0
        for index, row in enumerate(rows):
            speed = float(row[2])
            if speed <= 0 or int(row[1]) <= times[index]:
                issues.append("invalid row speed or wall time")
                break
            elapsed += 1000 / speed
            if abs(elapsed - int(row[1])) > .5 + elapsed * .0001:
                issues.append("wall times disagree with row speeds")
                break
        else:
            summary = REPORT["check"]("\n".join(row[0] for row in rows), times[lead], times[-1])
            result["window"] = summary
            if seconds == 60:
                summary["passes"] = (summary["speed"] >= 98 and not summary["sound gaps"]
                                     and not summary["sound pieces lost"] and not summary["fields over 100 ms"])
            if not summary["passes"] or summary["longest field ms"] > 100:
                issues.append("report outside performance or audio limits")
    result["clock_verified"] = result.get("clock", {}).get("passes", False)
    result["complete_and_within_limits"] = not issues
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", choices=GRIDS)
    parser.add_argument("log", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--seconds", choices=(60, 1200), type=int, default=1200)
    parser.add_argument("--clock", type=Path)
    args = parser.parse_args()
    result = audit(args.game, args.log.read_text(encoding="utf-8"), args.report.read_text(encoding="utf-8"),
                   args.seconds, args.clock.read_bytes() if args.clock else None)
    print(json.dumps(result, indent=2))
    raise SystemExit(int(bool(result["issues"])))
