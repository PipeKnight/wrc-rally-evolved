"""Measure the shadow pass using paired Monte Carlo SS1 field dumps.

The reference disables just the shadow projection. Check that the input
sequence, scale and texture filtering are identical before comparing.
"""
import argparse
from pathlib import Path


def coverage(clear, normal, width, height, threshold=10):
    if len(clear) != width*height or len(normal) != len(clear):
        raise ValueError("unmatched green channels")
    # Positive difference isolates darkening. Ignore a one-pixel boundary.
    mask = bytes(a-b > threshold for a,b in zip(clear,normal))
    holes = sum(not mask[i] and ((mask[i-1] and mask[i+1]) or
                                 (mask[i-width] and mask[i+width]))
                for row in range(1,height-1)
                for i in range(row*width+1,(row+1)*width-1))
    return sum(mask), holes, mask


DEFAULT_ROI = (63,330,375,507)


def read(path, scale, roi=DEFAULT_ROI):
    magic,size,limit,data = path.read_bytes().split(b'\n',3)
    w,h = 512*scale,510*scale
    if (magic,size,limit,len(data)) != (b'P6', f'{w} {h}'.encode(), b'255', 3*w*h):
        raise ValueError(f'Bad size or format at {path.name}')
    # Sample the sky above the car as a negative control for desync.
    sky = data[:3*w*64*scale]
    left,top,right,bottom = roi
    pixels = b''.join(data[3*(w*y+left*scale)+1:3*(w*y+right*scale):3]
                      for y in range(top*scale,bottom*scale))
    return sky,pixels


def interior_dropouts(before, current, after, width, radius):
    """Count bright holes at least one native pixel inside both adjacent masks."""
    height = len(before)//width
    count = 0
    for i,(a,b,c) in enumerate(zip(before,current,after)):
        if not (a and c and not b):
            continue
        y,x = divmod(i,width)
        if not (radius <= x < width-radius and radius <= y < height-radius):
            continue
        if all(0 not in mask[j-radius:j+radius+1]
               for mask in (before,after)
               for j in range(i-radius*width,i+radius*width+1,width)):
            count += 1
    return count


def evaluate(reference, folder, scale, start=5793, end=5806, roi=DEFAULT_ROI):
    left,top,right,bottom = roi
    if not (0 <= left < right <= 512 and 64 <= top < bottom <= 510
            and right-left >= 3 and bottom-top >= 3 and end-start >= 2 and start >= 0):
        raise ValueError('Need three fields and a valid crop below the control area')
    width,height = (right-left)*scale,(bottom-top)*scale
    fields = []
    weak_or_dark = []
    areas = []
    gaps = []
    for frame in range(start,end+1):
        name = f'frame_{frame:05d}.ppm'
        control,a = read(reference/name,scale,roi)
        other,b = read(folder/name,scale,roi)
        if control != other:
            raise ValueError(f'Negative control differs at {name}')
        area, holes, mask = coverage(a,b,width,height)
        areas.append(area/scale**2)
        gaps.append(holes)
        fields.append(mask)
        weak_or_dark.append(bytes(x > y for x,y in zip(a,b)))
    if max(areas) == 0:
        raise ValueError("No shadow signal")
    # A lit pixel between two dark fields can be real movement at a contour.
    flicker = [sum(x and not y and z for x,y,z in zip(*triplet))
               for triplet in zip(fields,fields[1:],fields[2:])]
    core = [interior_dropouts(a,b,c,width,scale)
            for a,b,c in zip(fields,fields[1:],fields[2:])]
    # Keep the same dark neighbors. Count separately cases with no measurable
    # darkening at all, so quantized 8-level changes stay visible in the report.
    lost = [interior_dropouts(a,b,c,width,scale)
            for a,b,c in zip(fields,weak_or_dark[1:],fields[2:])]
    print(folder.name, 'area', round(min(areas)), round(max(areas)),
          'single-pixel gaps',sum(gaps), 'peak',max(gaps),
          'dark-light-dark',sum(flicker),'peak',max(flicker),
          'interior',sum(core),'peak',max(core),'no darkening',sum(lost))
    return sum(core),sum(lost)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scale',type=int,choices=[1,2,3,4,6,8])
    parser.add_argument('--fields',type=int,nargs=2,default=(5793,5806),metavar=('FIRST','LAST'))
    parser.add_argument('--roi',type=int,nargs=4,default=DEFAULT_ROI,metavar=('LEFT','TOP','RIGHT','BOTTOM'))
    parser.add_argument('no_shadow',type=Path)
    parser.add_argument('clips',type=Path,nargs='+')
    args=parser.parse_args()
    for folder in args.clips:
        evaluate(args.no_shadow,folder,args.scale,*args.fields,args.roi)
