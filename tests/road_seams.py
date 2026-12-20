"""Check bilinear road strip joins on unmodified WRC Monte Carlo SS1 fields."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import road_smoke
from road_edges import BOXES, difference, excursions, series
from road_posts import BOXES as HOUSE

BEND = dict(BOXES, tarmac=(267, 161, 311, 200))
FIELDS = range(54834, 54855)


def improved(ref, old, new, key):
    before, after = [excursions(ref[key], clip[key]) for clip in (old, new)]
    if not before[1] or after[0] >= before[0] or after[2] >= before[2]:
        return False
    if after[1] > (before[1] // 5 if key == 'stripe' else 0):
        return False
    # Smoothing a line out of existence must not count as a fix.
    a, b = [difference(ref[key], clip[key]) for clip in (old, new)]
    return b[0] < a[0] and b[1] < a[1] and b[2] <= a[2] and b[3] <= a[3]


def check_bend(ref, old, new):
    for key in ('bend', 'far', 'shadow', 'paint'):
        if old[key] != new[key]:
            return False
    for key in ('bend', 'far'):
        if excursions(ref[key], new[key])[1]:
            return False
    for a, b in zip(old['wheel'], new['wheel'], strict=True):
        if any(abs(x - y) > 1 for x, y in zip(a, b, strict=True)):
            return False
    return (excursions(ref['wheel'], new['wheel']) == excursions(ref['wheel'], old['wheel'])
            and all(improved(ref, old, new, k) for k in ('stripe', 'tarmac')))


def check_house(ref, old, new):
    if any(old[k] != new[k] for k in ('shadow', 'trunk', 'near')):
        return False
    # The road behind the translucent smoke can change.
    if any(b > a for a, b in zip(difference(ref['hood'], old['hood']),
                                 difference(ref['hood'], new['hood']))):
        return False
    return improved(ref, old, new, 'road')


def smoke_samples(before, after):
    shadow, car, smoke = zip(*before)
    fixed, paint, plume = zip(*after)
    return (len(before) == len(after) == len(FIELDS) and
            shadow == fixed and car == paint and
            road_smoke.peak(fixed) < 2 and road_smoke.peak(paint) < 3 and
            min(smoke) > 120 and max(abs(a - b) for a, b in zip(smoke, plume)) < 0.1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', choices=['bend', 'house'])
    for name in ('dense8', 'previous', 'current'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    bend = args.scene == 'bend'
    fields = range(5793, 5807) if bend else FIELDS
    crops = BEND if bend else HOUSE
    ref, old, new = [series(folder, scale, True, crops, fields=fields)
                     for folder, scale in ((args.dense8, 8), (args.previous, 1), (args.current, 1))]
    for key in crops:
        print(key, 'before', excursions(ref[key], old[key]), 'after', excursions(ref[key], new[key]))
    if not (check_bend if bend else check_house)(ref, old, new):
        raise SystemExit('Road seam regression')
    if not bend:
        a, b = [[road_smoke.measure(folder / f'frame_{n}.ppm', 1)[1] for n in FIELDS]
                for folder in (args.previous, args.current)]
        if not smoke_samples(a, b):
            raise SystemExit('Smoke or shadow regression')


if __name__ == '__main__':
    main()
