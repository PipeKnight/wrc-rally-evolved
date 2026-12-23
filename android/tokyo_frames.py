"""Private chronological desktop review sheets. Keep original PPMs for exact comparisons."""
from pathlib import Path
import re
import struct
import sys
import zlib


def sheet(folder):
    files=sorted((folder/"frames").glob("frame_*.ppm"))
    if not files: raise ValueError("No desktop frames")
    cols=4 if len(files)>15 else 3
    w,h=320*cols,224*((len(files)+cols-1)//cols)
    pixels=bytearray(w*h*3)
    for i,f in enumerate(files):
        kind,size,maximum,data=f.read_bytes().split(b"\n",3)
        a,b=map(int,size.split())
        if kind!=b"P6" or maximum!=b"255" or not 1<=a<=4096 or not 1<=b<=4096 or len(data)!=a*b*3:
            raise ValueError(f"Invalid frame {f.name}")
        for y in range(224):
            start=3*a*(y*b//224)
            dest=3*((i//cols*224+y)*w+i%cols*320)
            if a%320==0:
                for c in range(3):
                    pixels[dest+c:dest+960:3]=data[start+c:start+3*a:3*(a//320)]
            else:
                pixels[dest:dest+960]=b"".join(data[start+j:start+j+3] for j in (3*(x*a//320) for x in range(320)))
    def chunk(tag,body):
        return struct.pack(">I",len(body))+tag+body+struct.pack(">I",zlib.crc32(tag+body))
    raw=b"".join(b"\0"+pixels[j:j+3*w] for j in range(0,len(pixels),3*w))
    (folder/"review.png").write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,2,0,0,0))+
                                     chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b""))
    print(folder.name,cols,"columns", [int(re.fullmatch(r"frame_(\d+)",p.stem)[1]) for p in files])


if __name__=="__main__":
    for path in sys.argv[1:]: sheet(Path(path))
