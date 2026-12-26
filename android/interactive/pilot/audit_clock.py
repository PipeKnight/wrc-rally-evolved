"""Verify the optional race-clock.bin from libpilot.so against the fixed HUD replays."""
import math
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from toca_grid import REPLAYS
from toca_race_clock import race_clock


GRIDS = {
    "2": (8700, 50, (0x00510480, 0x005104b8, 0x0152be5c)),
    "3": (7700, 60, (0x0055ae04, 0x0055d3a8, 0x0055d3f4)),
}
SAMPLE = struct.Struct("<q4I2f2I")


def verify(game, seconds, data, log):
    first, rate, addresses = GRIDS[game]
    last = first + seconds * rate
    expected = REPLAYS["toca" + game, seconds][3]
    if data[:8] != b"TOCACLK1" or len(data) != 8 + (last - first + 1) * SAMPLE.size:
        raise ValueError("wrong race clock format or length")
    rows = {}
    timer = ["T 1 " + " ".join(map(str, addresses))]
    steering = set()
    throttle = worst = 0
    for i, sample in enumerate(SAMPLE.iter_unpack(memoryview(data)[8:]), first):
        ns, field, a, b, c, x, z, steer, gas = sample
        if field != i or ns <= 0 or not math.isfinite(x + z):
            raise ValueError(f"{i}: missing field, timestamp or position")
        if field < last:
            if max(steer, gas) > 255:
                raise ValueError(f"{i}: missing input")
            steering.add(steer)
            throttle += gas > 0
        if field > first:
            prev = rows[field - 1]
            worst = max(worst, ns - prev[1])
            if math.hypot(x - prev[6], z - prev[7]) > 5:
                raise ValueError(f"{i}: car jumped")
        rows[field] = field, ns, a, b, c, steer, x, z
        timer.append(f"{field} {a} {b} {c}")
    if len(steering) < 2 or not throttle:
        raise ValueError("no steering changes or throttle")
    if re.findall(r"Pilot\s*: race clock (\d+) s: end ns (\d+)", log) != [(str(seconds), str(rows[last][1]))]:
        raise ValueError("race clock does not belong to this log")
    result = race_clock("\n".join(timer), rows, first, last, addresses, expected, hz=rate)
    speed = 100 * seconds * 10**9 / result["wall_ns"]
    minutes = [6000 * 10**9 / row["wall_ns"] for row in result["minutes"]]
    if seconds == 60:
        passed = speed >= 98 and result["drift_pct"] < 1
    else:
        passed = 99.9 <= speed <= 100.1 and all(99 <= s <= 101 for s in minutes) and result["drift_pct"] <= .1
    result.update(speed_pct=speed, minute_speed_pct=minutes, worst_ms=worst / 1e6,
                  steering_values=len(steering), throttle_fields=throttle,
                  passes=passed and worst <= 100_000_000)
    return result
