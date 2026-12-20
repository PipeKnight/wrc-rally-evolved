"""Measure one visually confirmed gameplay window in a PS2Pilot logcat -v threadtime export."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re

SAMPLE = re.compile(
    r"^(\d\d-\d\d \d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+\d+\s+I\s+"
    r"PS2Pilot\s*: frame (\d+) shapes (\d+)\s*$"
)


def measure(lines, start, end, rate):
    if start < 0 or end <= start or (end - start) % 100 or rate not in (50, 60):
        raise ValueError("Select ordered field markers and a 50 or 60 Hz target")
    samples = []
    pids = set()
    for line in lines:
        match = SAMPLE.fullmatch(line)
        if not match:
            continue
        stamp, pid, field, shapes = match.groups()
        if start <= int(field) <= end:
            pids.add(pid)
            time = dt.datetime.strptime("2000-" + stamp, "%Y-%m-%d %H:%M:%S.%f")
            samples.append((int(field), time, int(shapes)))
    if len(pids) != 1 or [s[0] for s in samples] != list(range(start, end + 1, 100)):
        raise ValueError("Missing or repeated fields, or mixed processes. Export one run by PID.")
    durations = []
    for (_, t, n), (_, u, m) in zip(samples, samples[1:]):
        if t >= u or n >= m:
            raise ValueError("Clock or drawing counter did not advance")
        durations.append((u - t).total_seconds())
    elapsed = sum(durations)
    speed = (end - start) / elapsed
    return dict(first=start, last=end, seconds=round(elapsed, 3), target_hz=rate,
                fields_per_second=round(speed, 3), percent_of_target=round(speed * 100 / rate, 2),
                slowest_100_seconds=round(max(durations), 3),
                shapes=samples[-1][2] - samples[0][2])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("first", type=int)
    p.add_argument("last", type=int)
    p.add_argument("hz", type=int, choices=[50, 60])
    args = p.parse_args()
    with args.log.open(encoding="utf-8-sig", errors="replace") as stream:
        print(json.dumps(measure(stream, args.first, args.last, args.hz)))
