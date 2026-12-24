"""Name the samples of a Linux bench run (HOST_PROFILE, see host/main.cpp). usage: host-profile.py FOLDER [FIELDS] [LINES]"""
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path
import re
import subprocess
import sys


def symbols(file):
    """Sorted addresses and names of one program or library."""
    rows = []
    for option in ([], ["-D"]):
        out = subprocess.run(["nm", "-C", "--defined-only", *option, file], capture_output=True, text=True).stdout
        rows += [(int(r[0], 16), r[2]) for r in (line.split(" ", 2) for line in out.splitlines()) if len(r) == 3 and r[1] in "tTwWi"]
    rows.sort()
    return [r[0] for r in rows], [r[1] for r in rows]


def main(folder, fields=0, lines=25):
    maps, first, known, threads = [], {}, {}, defaultdict(Counter)
    for row in (Path(folder) / "samples.txt").read_text().splitlines():
        if row.startswith("map "):
            span, _, _, _, _, file = row[4:].split(None, 5)
            low, high = (int(x, 16) for x in span.split("-"))
            maps.append((low, high, file))
            first[file] = min(low, first.get(file, low))
            continue
        thread, pc = (int(x, 16) for x in row.split())
        file = next((f for low, high, f in maps if low <= pc < high), None)
        if file is None:
            name = "(generated code)"        # the software graphics driver compiles shaders into memory
        else:
            at, names = known.get(file) or known.setdefault(file, symbols(file))
            k = bisect_right(at, pc - first[file]) - 1
            name = names[k] if k >= 0 else "?"
            if "/lib" in file:
                name = f"{Path(file).name.split('.so')[0]}: {name}"
        if re.search(r"unit_[0-9A-F]+", name):
            name = "game code"
        name = re.sub(r"\(.*", "", name.replace("(anonymous namespace)::", "")) if file else name
        if name.endswith(("libc: syscall@@GLIBC_2.2.5", "libc: __nptl_death_event@@GLIBC_PRIVATE")):
            continue                         # asleep: the timer's signal may go to a thread that waits
        threads[thread][name] += 1
    for thread, count in sorted(threads.items(), key=lambda t: -t[1].total())[:4]:
        total = count.total()
        print(f"thread {thread}: {total} samples" + (f", {total / fields:.2f} ms per field" if fields else ""))
        for name, n in count.most_common(lines):
            print(f"  {100 * n / total:5.1f} %  {name[:110]}")


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:]))
