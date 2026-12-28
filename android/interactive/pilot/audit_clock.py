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
    "3e": (7700, 50, (0x0055ae04, 0x0055d3a8, 0x0055d3f4)),       # the European disc: the same program, so the same addresses
}
# The European race has no recording of every field. This is its timer in seconds at the first and the last field, read from save states of the
# same race run without a phone (clio-eur26-7100.state; 26 laps, because the leader ends a race of 20 laps after 1175 s). A state may be taken one field before or after the pad latch, so the start has that much
# room. The duration has half a field, and in between every field must add one field's time.
ENDS = {
    "3e": {60: (11.219999, 71.220001), 1200: (11.219999, 1211.219971)},
}
SAMPLE = struct.Struct("<q4I2f2I")


def verify(game, seconds, data, log):
    first, rate, addresses = GRIDS[game]
    last = first + seconds * rate
    expected = REPLAYS["toca" + game, seconds][3] if game not in ENDS else None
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
    if expected is None:
        begin, end = ENDS[game][seconds]
        times = [struct.unpack("<f", struct.pack("<I", rows[f][2]))[0] for f in range(first, last + 1)]
        if abs(times[0] - begin) > 1.1 / rate or abs(times[-1] - times[0] - (end - begin)) > .5 / rate:
            raise ValueError("different race time from the replay without a phone")
        if any(abs(b - a - 1 / rate) > 2e-4 for a, b in zip(times, times[1:])):
            raise ValueError("the race timer skipped or repeated a field")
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
