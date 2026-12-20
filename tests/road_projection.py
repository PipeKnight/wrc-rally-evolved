"""Compare projected shadow strength on the same road, independent of texture AA.

Use PAL Monte Carlo SS1, chase view, Citroen, two taps, 4:3 and identical
replay input. Disable only the projected shadow for each scale's control.
Match the native sample (upper left in the game's sample layout). Never
compare a native point to the mean of an upscaled pixel for this test.
"""
import argparse
from pathlib import Path
from statistics import mean

# Left of the rear wheel throughout fields 5793–5806.
CONTOUR = (60, 368, 148, 490)


def plane(path, scale, box):
    magic, size, maximum, data = path.read_bytes().split(b'\n', 3)
    w, h = 512*scale, 510*scale
    if (magic, size, maximum, len(data)) != (b'P6', f'{w} {h}'.encode(), b'255', w*h*3):
        raise ValueError(f'Bad frame format or scale at {path}')
    x0, y0, x1, y1 = box
    samples = b''.join(data[3*scale*(w*y+x0)+1:3*scale*(w*y+x1):3*scale] for y in range(y0, y1))
    return data[:3*w*64*scale], samples


def clip(clear, normal, scale, box=CONTOUR, first=5793, last=5806):
    fields = []
    for frame in range(first, last+1):
        name = f'frame_{frame:05d}.ppm'
        control, a = plane(clear/name, scale, box)
        sky, b = plane(normal/name, scale, box)
        if sky != control:
            raise ValueError(f'Unmatched negative control at {frame}')
        fields.append([x-y for x, y in zip(a, b, strict=True)])
    return fields


def stats(reference, trial):
    if len(reference)<2 or not reference[0] or any(len(row)!=len(reference[0]) for row in reference+trial):
        raise ValueError('Need aligned sample positions and at least two fields')
    delta = [[b-a for a,b in zip(u,v)] for u,v in zip(reference,trial,strict=True)]
    errors = [abs(x) for row in delta for x in row]
    changes = [abs(x-y) for a,b in zip(delta,delta[1:]) for x,y in zip(a,b)]
    signal = sum(map(sum,reference))
    if signal <= 0:
        raise ValueError('Reference projection missing')
    return dict(strength=sum(map(sum,trial))/signal, mae=mean(errors),
                peak=max(errors), over24=sum(x>24 for x in errors),
                temporal=mean(changes), temporal_peak=max(changes),
                flashes=sum(x>24 for x in changes))


def check(before, after):
    # At 2x the largest baseline temporal error is exactly 24. A strict
    # count above 24 is diagnostic only. Require exact agreement after.
    return (before['peak'] > 24 and before['temporal_peak'] >= 24 and
            after['strength'] == 1 and after['peak'] == 0 and after['temporal_peak'] == 0)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('scale', type=int, choices=[2,3,4,6,8])
    for key in ('native_clear','native','scaled_clear','before','after'):
        cli.add_argument(key, type=Path)
    opt = cli.parse_args()
    ref = clip(opt.native_clear,opt.native,1)
    original, fixed = [stats(ref,clip(opt.scaled_clear,p,opt.scale)) for p in (opt.before,opt.after)]
    for label, metrics in [('Before',original),('After',fixed)]:
        print(label, {k:round(v,5) for k,v in metrics.items()})
    if not check(original, fixed):
        raise SystemExit('Projection regression check failed')
