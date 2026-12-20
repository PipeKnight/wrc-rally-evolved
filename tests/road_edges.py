"""Check scaled WRC perspective filtering with centered matched PAL fields."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from road_supersample import series, difference

BOXES = {'bend':(255,131,288,153), 'far':(232,121,264,135),
         'stripe':(312,176,352,209), 'paint':(216,369,285,399),
         'shadow':(73,403,132,463), 'wheel':(164,428,182,470)}


def _jump(a, b, c):
    return max(0, b - max(a, c), min(a, c) - b)


def _errors(reference, candidate):
    if len(reference) < 3 or not reference[0]:
        raise ValueError('At least three aligned fields required')
    errors = []
    for r,c in zip(reference,candidate,strict=True):
        if len(r) != len(reference[0]):
            raise ValueError('Inconsistent crop size')
        errors.append([x-y for x,y in zip(c,r,strict=True)])
    return errors


def attribute_excursions(reference, candidate, threshold=16):
    """Split large residuals by which raw clip also has a reversal at that pixel.

    Neither clip is ground truth for motion. A missing line in a stable output
    and an extra bright spot in the same output can yield identical residuals.
    """
    errors = _errors(reference, candidate)
    names = ('neither', 'candidate', 'reference', 'both')
    counts = dict.fromkeys(names, 0)
    for i in range(1, len(errors) - 1):
        for j, triplet in enumerate(zip(errors[i-1], errors[i], errors[i+1])):
            if _jump(*triplet) < threshold:
                continue
            left = _jump(candidate[i-1][j], candidate[i][j], candidate[i+1][j])
            right = _jump(reference[i-1][j], reference[i][j], reference[i+1][j])
            counts[names[int(left >= threshold) + 2 * int(right >= threshold)]] += 1
    return counts


def excursions(reference, candidate):
    """Count isolated bright/dark residuals after subtracting matched motion."""
    errors = _errors(reference, candidate)
    # A monotonic change or a static error is not an isolated flash.
    n8 = n16 = peak = 0
    for prev,mid,nxt in zip(errors,errors[1:],errors[2:]):
        for a,b,c in zip(prev,mid,nxt):
            jump = _jump(a,b,c)
            n8 += jump >= 8
            n16 += jump >= 16
            peak = max(peak,jump)
    return n8,n16,peak


def check_native_mips(ref, baseline, candidate):
    """Require a substantial reduction on the bend and improvement farther away."""
    if not passes(ref, baseline, candidate):
        return False
    for key in ('bend','far','tarmac'):
        old = excursions(ref[key], baseline[key])
        new = excursions(ref[key], candidate[key])
        if any(a>b for a,b in zip(new,old)):
            return False
        if key == 'bend' and (not old[1] or 2 * new[1] > old[1]):
            return False
        if key == 'far' and new[1] >= old[1]:
            return False
    return True


def check_distant_road(ref, baseline, candidate):
    """Compare the two-tap distance change with the already filtered control."""
    if not passes(ref, baseline, candidate):
        return False
    for key in ('tarmac', 'stripe', 'paint', 'wheel', 'shadow'):
        if baseline[key] != candidate[key]:
            return False
    for key in ('bend', 'far', 'tape'):
        old = excursions(ref[key], baseline[key])
        new = excursions(ref[key], candidate[key])
        if any(a > b for a,b in zip(new,old)):
            return False
        if key != 'tape' and new[1] >= old[1]:
            return False
    return all(a <= b for a,b in zip(difference(ref['tape'],candidate['tape']),
                                    difference(ref['tape'],baseline['tape'])))


def check_layers(ref, baseline, candidate):
    """Require fewer candidate-only reversals as well as recovered detail."""
    if not check_distant_road(ref, baseline, candidate):
        return False
    for key in ('far', 'bend'):
        old, new = (attribute_excursions(ref[key], clip[key])
                    for clip in (baseline, candidate))
        if new['candidate'] >= old['candidate'] or new['reference'] > old['reference']:
            return False
    return True


def check_four_taps(ref, baseline, candidate):
    """Keep the original seam test separate from the four-tap acceptance check."""
    if not passes(ref, baseline, candidate):
        return False
    for key in ('bend','far'):
        old = excursions(ref[key], baseline[key])
        new = excursions(ref[key], candidate[key])
        if new[1] or any(a>b for a,b in zip(new,old)):
            return False
    return True


def passes(ref, baseline, candidate):
    old,new = [{k:difference(ref[k],clip[k]) for k in BOXES} for clip in (baseline,candidate)]
    # Compare moving road pixels, guard against reducing detail and against
    # changes to the shadow, paint or wheel in this particular clip.
    for name in ('bend','far'):
        if not (new[name][0]<old[name][0] and new[name][1]<old[name][1]
                and new[name][2]<=old[name][2] and new[name][3]<=old[name][3]):
            return False
    # One luma step after centered integration and rounding is the maximum
    # allowed deviation on the car. Require identical shadow samples.
    for key in ('paint','wheel'):
        for a,b in zip(baseline[key],candidate[key],strict=True):
            if any(abs(x-y)>1 for x,y in zip(a,b,strict=True)):
                return False
    return (new['stripe'][1] <= old['stripe'][1] and
            new['stripe'][3] <= old['stripe'][3]+1 and
            baseline['shadow']==candidate['shadow'])


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--four-taps',action='store_true',
                     help='Require no isolated residuals of 16 or more on either road patch')
    mode.add_argument('--road-mips',action='store_true',
                      help='Test generated levels at 1x (two or four taps) or 2x (two taps)')
    mode.add_argument('--distance',action='store_true',
                      help='Compare native two-tap distance weighting against the previous road levels')
    mode.add_argument('--layers',action='store_true',
                      help='Compare native two-tap road layers with the pre-split control')
    cli.add_argument('scale',type=int,choices=(1,2,3,4,6,8))
    for name in ('dense8','baseline','candidate'):
        cli.add_argument(name,type=Path)
    opt = cli.parse_args()
    if opt.scale == 1 and opt.four_taps:
        cli.error('Use --road-mips at 1x for either tap count')
    if opt.road_mips and opt.scale > 2:
        cli.error('Generated road levels are only used at 1x or 2x')
    if (opt.distance or opt.layers) and opt.scale != 1:
        cli.error('Distance weighting is only enabled at 1x with two taps')
    check_levels = opt.road_mips or opt.scale == 1
    boxes = dict(BOXES)
    if check_levels:
        boxes['tarmac'] = (267,161,311,200)
    if opt.distance or opt.layers:
        boxes['tape'] = (356,116,430,140)
    ref = series(opt.dense8,8,True,boxes)
    measurements=[]
    for path in (opt.baseline,opt.candidate):
        trial=series(path,opt.scale,True,boxes)
        stats={k:difference(ref[k],trial[k]) for k in boxes}
        for key,row in stats.items():
            print(path.name,key,'%.3f %.3f %d %d'%row,
                  'isolated >=8, >=16, peak',*excursions(ref[key],trial[key]))
            print('  Raw reversals at residuals >=16', attribute_excursions(ref[key], trial[key]))
        measurements.append(trial)
    check = check_native_mips if check_levels else check_four_taps if opt.four_taps else passes
    if opt.distance:
        check = check_distant_road
    if opt.layers:
        check = check_layers
    if not check(ref,*measurements):
        raise SystemExit('Scaled texture regression check failed')
