"""One picture of many: the shots of a trial, half size, in reading order. usage: sheet.py FOLDER OUT.png [COLUMNS]"""
from pathlib import Path
import re
import sys

from shots import png


def main(folder, out, columns=6):
    names = sorted(Path(folder).glob("shot-*.rgba"))
    w, h = map(int, re.search(r"-(\d+)x(\d+)", names[0].name).groups())
    # Half the width; half the height only for a full frame.
    step = 2 if h > 300 else 1
    tw, th = w // 2, h // step
    rows = -(-len(names) // columns)
    sheet = bytearray(tw * columns * th * rows * 4)
    for i, name in enumerate(names):
        data = name.read_bytes()
        for y in range(th):
            line = memoryview(data)[y * step * w * 4:(y * step + 1) * w * 4].cast("I")[::2].tobytes()[:tw * 4]
            at = ((i // columns * th + y) * columns + i % columns) * tw * 4
            sheet[at:at + len(line)] = line
    png(Path(out), sheet, tw * columns, th * rows)
    print(len(names), "shots", names[0].name, "to", names[-1].name)


if __name__ == "__main__":
    main(*sys.argv[1:3], *map(int, sys.argv[3:]))
