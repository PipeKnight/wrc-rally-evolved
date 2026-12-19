"""Compare fixed Monte Carlo 1x field windows. This proxy includes real movement."""
from pathlib import Path
from statistics import mean
import argparse

REGIONS = {
    'road': (318, 182, 397, 217),
    'bend': (219, 136, 278, 155),
    'shadow edge': (166, 422, 190, 477),
    'under car': (228, 487, 300, 504),
    'paint': (216, 369, 285, 399),
}


def sample(folder):
    result = {key: [] for key in REGIONS}
    for number in range(5793, 5807):
        path = folder / f'frame_{number:05d}.ppm'
        magic, size, maximum, rgb = path.read_bytes().split(b'\n', 3)
        if (magic, size, maximum, len(rgb)) != (b'P6', b'512 510', b'255', 512*510*3):
            raise ValueError(f'Expected native PPM from PAL SS1 at {path.name}')
        for name, (x0, y0, x1, y1) in REGIONS.items():
            strip = b''.join(rgb[(512*y+x0)*3:(512*y+x1)*3] for y in range(y0, y1))
            result[name].append([(54*r+183*g+19*b+128)//256
                                 for r, g, b in zip(strip[0::3], strip[1::3], strip[2::3])])
    return result


def reversal(fields):
    # Excess over the interval spanned by the two neighbors at the same pixel.
    return mean(max(0, min(a,c)-b, b-max(a,c))
                for prev, cur, nxt in zip(fields, fields[1:], fields[2:])
                for a, b, c in zip(prev, cur, nxt))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--check', action='store_true', help='require both road samples to improve by 10%')
    args = parser.parse_args()
    original, trial = sample(args.baseline), sample(args.candidate)
    failed = []
    for name in REGIONS:
        a, b = reversal(original[name]), reversal(trial[name])
        print(f'{name:14} {a:.3f} -> {b:.3f}')
        if name in ('road', 'bend') and (a == 0 or b > 0.9*a):
            failed.append(name)
    if args.check and failed:
        parser.error('Insufficient improvement in ' + ', '.join(failed))
