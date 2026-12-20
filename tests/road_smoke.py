"""Verify the Monte Carlo SS1 house / braking clip at 16:32.20.

Compare the same 21 fields in the baseline and proposed builds. Both must
use the same input, render scale, AF and 4:3 viewport. No UI or postprocessing.
"""
import argparse
from pathlib import Path
from statistics import mean

# Native pixels. The gaps isolate the projection, the car and visible smoke.
PATCHES = ((48,410,120,456), (213,379,273,411), (225,185,277,215))


def measure(path, scale):
    magic, size, limit, data = path.read_bytes().split(b'\n', 3)
    w, h = 512*scale, 510*scale
    if (magic, size, limit, len(data)) != (b'P6', f'{w} {h}'.encode(), b'255', 3*w*h):
        raise ValueError(f'Bad size or format at {path.name}')
    def green(left, top, right, bottom):
        count = (right-left)*(bottom-top)*scale**2
        return sum(sum(data[3*(w*y+left*scale)+1:3*(w*y+right*scale):3])
                   for y in range(top*scale, bottom*scale))/count
    return data[:3*w*160*scale], tuple(green(*box) for box in PATCHES)


def peak(values):
    return max(abs(a-b) for a,b in zip(values, values[1:]))


def check(old, new):
    # Require the known failure first. A clean unrelated scene cannot pass.
    shadow, car, smoke = zip(*old)
    fixed, paint, plume = zip(*new)
    return (len(old) == len(new) == 21 and
            peak(shadow) > 5 and peak(car) > 5 and
            peak(fixed) < 2 and peak(paint) < 3 and
            mean(smoke) > 120 and max(abs(a-b) for a,b in zip(smoke,plume)) < 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scale', type=int, choices=[1,2,3,4,6,8])
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    old, new = [], []
    for frame in range(54834,54855):
        name = f'frame_{frame}.ppm'
        control, a = measure(args.baseline/name, args.scale)
        other, b = measure(args.candidate/name, args.scale)
        if control != other:
            raise ValueError(f'Unchanged control differs at {name}')
        old.append(a)
        new.append(b)
    for name, rows in (('Before',old), ('After',new)):
        shadow, car, smoke = zip(*rows)
        print(name, 'peak shadow',round(peak(shadow),2), 'peak car',round(peak(car),2),
              'mean plume',round(mean(smoke),2))
    if not check(old,new):
        raise SystemExit('Smoke regression check failed')


if __name__ == '__main__':
    main()
