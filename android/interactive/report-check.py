"""Check a TOCA test report (android/report.hpp in the game repositories) against the release limits. usage: report-check.py REPORT.txt [FROM_SECOND [TO_SECOND]]
Give the seconds of the race: a race that loads or a menu may pause, a race may not."""
import re
import sys

ROW = re.compile(r"^ *(\d+) +([\d.]+)% +(\d+)/(\d+) gaps (\d+) lost (\d+) left (\d+)/(\d+) .* int (\d+)/(\d+)/(\d+) (.*)$")


def vulkan_started(text):
    # Android can split the device name across lines, losing its "on Vulkan"
    # suffix. The selected API is logged separately after device creation.
    selected = re.findall(r"^\[gpu\] graphics API: (\S+)", text, re.MULTILINE)
    if selected:
        return selected[-1] == "Vulkan"
    return "[gpu] no device on Vulkan" not in text and bool(
        re.search(r"^\[gpu\] .+\) on Vulkan\s*$", text, re.MULTILINE))


def check(text, start=0, end=float("inf")):
    rows = []
    before = 0
    for line in text.splitlines():
        if m := ROW.match(line):
            at = int(m[1])
            if before >= start and at <= end:
                rows.append((at - before, float(m[2]), *map(int, m.groups()[2:11]), m[12]))
            before = at
    if not rows:
        raise ValueError("no full rows in this part")
    speed = lambda part: sum(r[0] * r[1] for r in part) / sum(r[0] for r in part)
    minutes = [speed(rows[i:i + 6]) for i in range(0, len(rows) - len(rows) % 6, 6)] or [speed(rows)]
    total = lambda i: sum(r[i] for r in rows)
    result = {"seconds": total(0), "speed": round(speed(rows), 3), "slowest minute": round(min(minutes), 2), "fastest minute": round(max(minutes), 2),
              "sound gaps": total(4), "sound pieces lost": total(5), "fields over 100 ms": total(3), "longest field ms": max(r[2] for r in rows),
              "pictures left out": f"{total(6)} of {total(7)}", "interpreted VU1/VU0/EE": f"{total(8)}/{total(9)}/{total(10)}", "phone at the end": rows[-1][11]}
    result["passes"] = (99.9 <= speed(rows) <= 100.1 and all(99 <= m <= 101 for m in minutes)
                        and not total(4) and not total(5) and not total(3))
    return result


if __name__ == "__main__":
    text = open(sys.argv[1], encoding="utf-8").read()
    for name, value in check(text, *map(float, sys.argv[2:])).items():
        print(f"{name}: {value}")
    if not vulkan_started(text):
        print("note: the report does not confirm Vulkan startup")
