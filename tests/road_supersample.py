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

CROPS = dict(REGIONS, near=(350,269,399,317), trees=(263,84,345,115),
             hillside=(180,20,255,68), tape=(356,116,430,140), verge=(26,185,160,262))


def series(folder, scale):
    by_crop = {name: [] for name in CROPS}
    w, h = 512*scale, 510*scale
    for i in range(5793,5807):
        path = folder / f'frame_{i:05d}.ppm'
        magic, size, maximum, data = path.read_bytes().split(b'\n',3)
        if (magic, size, maximum, len(data)) != (b'P6', f'{w} {h}'.encode(), b'255', w*h*3):
            raise ValueError(f'Unexpected PAL field size in {path}')
        for name, (x0,y0,x1,y1) in CROPS.items():
            samples = []
            for y in range(y0,y1):
                for x in range(x0,x1):
                    total = 0
                    for row in range(y*scale,(y+1)*scale):
                        start = 3*(row*w+x*scale)
                        for j in range(start, start+3*scale, 3):
                            total += 54*data[j]+183*data[j+1]+19*data[j+2]
                    samples.append((total+128*scale*scale)//(256*scale*scale))
            by_crop[name].append(samples)
    return by_crop


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference',type=Path)
    parser.add_argument('clips',nargs='+',type=Path)
    args = parser.parse_args()
    ref = series(args.reference,4)
    print('clip region reversal rms temporal_MAE temporal_p99 temporal_max')
    for folder in args.clips:
        clip = series(folder,1)
        for key in CROPS:
            rms, change, p99, peak = difference(ref[key], clip[key])
            print(f'{folder.name} {key} {reversal(clip[key]):.3f} {rms:.3f} {change:.3f} {p99} {peak}')
