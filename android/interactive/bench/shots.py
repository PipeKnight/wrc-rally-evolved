"""Compare the raw pictures of two trials field by field. usage: shots.py CONTROL CANDIDATE [PNG_FOLDER]

The project's rule for Android: at most 1 % of a picture's pixels may differ by 20 or more of 255 levels.
"""
from pathlib import Path
import re
import struct
import sys
import zlib


def png(path, rgba, w, h):
    rgb = bytearray(w * h * 3)
    for c in range(3):
        rgb[c::3] = rgba[c::4]
    raw = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def main(control, candidate, target=None):
    names = sorted({p.name for p in control.glob("shot-*")} & {p.name for p in candidate.glob("shot-*")})
    worst = []
    for name in names:
        a, b = (folder / name for folder in (control, candidate))
        a, b = a.read_bytes(), b.read_bytes()
        w, h = map(int, re.search(r"-(\d+)x(\d+)", name).groups())
        planes = [bytes(abs(x - y) for x, y in zip(a[c::4], b[c::4])) if a[c::4] != b[c::4] else bytes(w * h) for c in range(3)]
        bad = sum(max(p) >= 20 for p in zip(*planes)) if any(map(any, planes)) else 0
        worst.append((100 * bad / (w * h), max(map(max, planes)), name))
        if target:
            target.mkdir(exist_ok=True)
            png(target / f"{name}-a.png", a, w, h)
            png(target / f"{name}-b.png", b, w, h)
    same = sum(not peak for _, peak, _ in worst)
    print(f"{len(names)} fields in both, {same} identical, {sum(share > 1 for share, *_ in worst)} over 1 %")
    for share, peak, name in sorted(worst, reverse=True)[:6]:
        print(f"{name}: {share:.3f} % of pixels differ by 20 or more, largest difference {peak}")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
