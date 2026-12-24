"""GPU and CPU clocks of a running trial, from a short perfetto trace. usage: clocks.py [SECONDS [DELAY]]"""
from collections import Counter, defaultdict
from pathlib import Path
import subprocess
import sys
import time

ADB = [str(Path.home() / "Tools/android-sdk/platform-tools/adb.exe"), "-P", "5037", "-d"]
CONFIG = """buffers {{ size_kb: 32768 }} duration_ms: {ms}
data_sources {{ config {{ name: "linux.ftrace" ftrace_config {{
 ftrace_events: "power/cpu_frequency" ftrace_events: "power/gpu_frequency" ftrace_events: "kgsl/gpu_frequency"
 ftrace_events: "power/cpu_frequency_limits" buffer_size_kb: 8192 }} }} }}
"""


def varint(data, i):
    value = shift = 0
    while True:
        b = data[i]
        i += 1
        value |= (b & 127) << shift
        if b < 128:
            return value, i
        shift += 7


def fields(data):
    i = 0
    while i < len(data):
        key, i = varint(data, i)
        kind = key & 7
        if kind == 0:
            value, i = varint(data, i)
        elif kind == 2:
            n, i = varint(data, i)
            value = data[i:i + n]
            i += n
        else:
            n = 8 if kind == 1 else 4
            value = data[i:i + n]
            i += n
        yield key >> 3, value


def main(seconds=3, delay=0):
    time.sleep(delay)
    subprocess.run([*ADB, "shell", "perfetto -c - --txt -o /data/misc/perfetto-traces/bench"], text=True,
                   input=CONFIG.format(ms=int(1000 * seconds)), check=True, capture_output=True)
    trace = subprocess.check_output([*ADB, "exec-out", "cat /data/misc/perfetto-traces/bench"])
    subprocess.run([*ADB, "shell", "rm -f /data/misc/perfetto-traces/bench"])
    series, seen = defaultdict(list), Counter()
    for tag, packet in fields(trace):
        for n, bundle in fields(packet) if tag == 1 else ():
            if n != 1:
                continue
            for m, event in fields(bundle):
                if m != 2:
                    continue
                e = dict(fields(event))
                at = e.pop(1, 0)
                e.pop(2, None)
                for k, body in e.items():
                    if not isinstance(body, bytes):
                        continue
                    b = dict(fields(body))
                    seen[k] += 1
                    if k == 11:  # cpu_frequency {state, cpu_id}
                        series[f"cpu{b.get(2, 0)}"].append((at, b.get(1, 0) // 1000))
                    else:
                        series[f"event{k}"].append((at, tuple(b.items())))
    print(dict(seen))
    for name, points in sorted(series.items()):
        points.sort()
        spent = Counter()
        for (a, v), (b, _) in zip(points, points[1:]):
            spent[v] += b - a
        total = sum(spent.values()) or 1
        print(name, len(points), {k: round(v / total, 2) for k, v in spent.most_common(7)})


if __name__ == "__main__":
    main(*map(float, sys.argv[1:]))
