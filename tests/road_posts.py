"""Verify subpixel shadow coverage in the Monte Carlo SS1 house replay."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from road_edges import difference, excursions, series

BOXES = dict(road=(319,158,379,189), post=(365,179,379,189),
             near=(110,229,150,282), shadow=(76,371,116,407),
             trunk=(211,370,288,407), hood=(220,198,287,219))


def check(ref, old, new):
    # The post shadow leaves this rectangle after field 54840.
    r, a, b = [clip['post'][:7] for clip in (ref, old, new)]
    if not excursions(r, a)[1] or excursions(r, b)[0]:
        return False
    if any(x >= y for x,y in zip(difference(r,b)[:2], difference(r,a)[:2])):
        return False
    # Discarding a moving shadow can also reduce the number of excursions.
    if any(max(f)-min(f) < 0.8*(max(t)-min(t)) for f,t in zip(b,r,strict=True)):
        return False
    before, after = [excursions(ref['road'],clip['road']) for clip in (old,new)]
    return (after[1] < before[1] and after[0] <= before[0] and after[2] <= before[2]
            and all(old[key] == new[key] for key in ('near','shadow','trunk','hood')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('dense8','baseline','candidate'):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    ref, old, new = [series(folder, scale, True, BOXES, fields=range(54834,54855))
                     for folder,scale in ((args.dense8,8),(args.baseline,1),(args.candidate,1))]
    for key, count in (('post',7),('road',21)):
        for clip in (old,new):
            print(key,'>=8, >=16, peak',*excursions(ref[key][:count],clip[key][:count]))
    if not check(ref,old,new):
        raise SystemExit('Post shadow regression')
