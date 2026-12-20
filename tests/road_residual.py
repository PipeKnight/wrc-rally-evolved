"""Compare moving crops to a synchronized, high-sample spatial reference.

Use identical camera motion, game frames and field parity for all clips. A
filtered image can look steadier simply because it has lost detail. Report
spatial error and frame-to-frame error separately. No perceptual pass threshold.
"""
import argparse
from math import sqrt
from pathlib import Path
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from road_shimmer import REGIONS, sample, reversal


def difference(reference, candidate):
    if (len(reference) != len(candidate) or len(reference) < 2 or
            any(len(a) != len(b) or not a or len(a) != len(reference[0])
                for a, b in zip(reference, candidate))):
        raise ValueError('Two aligned, equal-size sequences required')
    errors = [[a-b for a,b in zip(r,c)] for r,c in zip(reference,candidate)]
    rms = sqrt(mean(x*x for e in errors for x in e))
    changes = sorted(abs(x-y) for a,b in zip(errors,errors[1:]) for x,y in zip(a,b))
    return rms, mean(changes), changes[int(0.99*len(changes))], max(changes)


def worst_transition(reference, candidate):
    """Return field and pixel offsets for the first largest change error."""
    if len(reference) != len(candidate) or len(reference) < 2:
        raise ValueError('Two aligned sequences required')
    best = -1
    for i in range(len(reference)-1):
        for j,(r,s,a,b) in enumerate(zip(reference[i],reference[i+1],
                                         candidate[i],candidate[i+1],strict=True)):
            error = abs((s-r)-(b-a))
            if error>best:
                best,location = error,(i,j)
    if best<0:
        raise ValueError('Empty crop')
    return location


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('clips', nargs='+', type=Path)
    args = parser.parse_args()
    ref = sample(args.reference)
    print('clip region reversal rms temporal_MAE temporal_p99 temporal_max')
    for folder in args.clips:
        clip = sample(folder)
        for key in REGIONS:
            rms, change, p99, peak = difference(ref[key], clip[key])
            print(f'{folder.name} {key} {reversal(clip[key]):.3f} {rms:.3f} {change:.3f} {p99} {peak}')


if __name__ == '__main__':
    main()
