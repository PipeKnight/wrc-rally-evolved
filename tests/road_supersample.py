"""Measure only. Compare synchronized native PAL crops with a 4x render.

Compute luma statistics directly over raw unmodified field captures. The 4x
reference includes edge samples absent in a native texture-only pass.
"""
from pathlib import Path
import argparse
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from road_residual import difference
from road_shimmer import REGIONS, reversal
from road_residual import worst_transition

CROPS = dict(REGIONS, near=(350,269,399,317), trees=(263,84,345,115),
             hillside=(180,20,255,68), tape=(356,116,430,140), verge=(26,185,160,262))


def kernel(scale, centered):
    # Raster samples at x + subpixel / scale. The mean of subpixels 0..3
    # is 0.375 native pixels ahead of the actual 1x sample in both axes.
    # Integrate the same one-pixel box around zero with half-weight edges.
    if scale < 1:
        raise ValueError('Scale must be positive')
    offsets = [(i,1) for i in range(scale)]
    if centered and scale>1:
        if scale%2:
            # At 3x the two outer sample cells end exactly at the box edges.
            offsets = [(i,1) for i in range(-(scale//2),scale//2+1)]
        else:
            offsets = [(i,1 if abs(i)*2==scale else 2) for i in range(-scale//2,scale//2+1)]
    return [(x,y,a*b) for y,a in offsets for x,b in offsets]


def series(folder, scale, centered=False, crops=None, *, fields=range(5793,5807)):
    crops = CROPS if crops is None else crops
    by_crop = {name: [] for name in crops}
    w, h = 512*scale, 510*scale
    weights = [(3*(y*w+x),weight) for x,y,weight in kernel(scale, centered)]
    divisor = sum(weight for _,weight in weights)*256
    for i in fields:
        path = folder / f'frame_{i:05d}.ppm'
        magic, size, maximum, data = path.read_bytes().split(b'\n',3)
        if (magic, size, maximum, len(data)) != (b'P6', f'{w} {h}'.encode(), b'255', w*h*3):
            raise ValueError(f'Unexpected PAL field size in {path}')
        for name, (x0,y0,x1,y1) in crops.items():
            samples = []
            for y in range(y0,y1):
                for x in range(x0,x1):
                    total = 0
                    start = 3*scale*(y*w+x)
                    for offset,weight in weights:
                        j = start+offset
                        total += weight*(54*data[j]+183*data[j+1]+19*data[j+2])
                    samples.append((total+divisor//2)//divisor)
            by_crop[name].append(samples)
    return by_crop


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--centered',action='store_true',help='Align the reference footprint with the 1x raster sample')
    parser.add_argument('--locate',action='store_true',help='Report the field and location of each peak residual')
    parser.add_argument('reference',type=Path)
    parser.add_argument('clips',nargs='+',type=Path)
    args = parser.parse_args()
    ref = series(args.reference,4,args.centered)
    print('clip region reversal rms temporal_MAE temporal_p99 temporal_max')
    for folder in args.clips:
        clip = series(folder,1)
        for key in CROPS:
            rms, change, p99, peak = difference(ref[key], clip[key])
            print(f'{folder.name} {key} {reversal(clip[key]):.3f} {rms:.3f} {change:.3f} {p99} {peak}')
            if args.locate:
                x,y,x1,_ = CROPS[key]
                field,index = worst_transition(ref[key],clip[key])
                dy,dx = divmod(index,x1-x)
                print(f'  field {5793+field} to {5794+field} at ({x+dx}, {y+dy})')
