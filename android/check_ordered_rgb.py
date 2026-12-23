"""Replay the private TOCA framebuffer layouts and fault-inject RGB, alpha, Z and state."""
from contextlib import ExitStack
import ctypes
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from android_rgb import LIMIT,POLICY,allowance
from gs_audit import GS_BYTES,PICTURE,ROW,VRAM,maps,messages
from pilot_manifest import file_hash
from rig_report import save_audit


SOURCE=Path(__file__).resolve().parent
WRAPPER=r'''
#include "ordered_rgb.hpp"
using namespace ordered_rgb;
extern "C" bool valid(unsigned first,const void* regs,const void* state){
    return layout(first,regs,state);
}
extern "C" unsigned compare(unsigned first,const Byte* a,const Byte* b,unsigned* result){
    Delta d[2];
    auto bad=ordered_rgb::compare(a,b,first,d);
    result[0]=d[0].pixels+d[1].pixels;
    result[1]=std::max(d[0].maximum,d[1].maximum);
    result[2]=d[0].outside;
    result[3]=d[1].outside;
    return bad;
}
extern "C" bool close_ok(const Byte* a,const Byte* b,unsigned n,const Byte* old,const Byte* image){
    return closing(a,b,n,old,image);
}
'''


def require(value):
    if not value: raise ValueError("unexpected CT32 acceptance result")


def audit(lib,first,repo,stamp):
    root=SOURCE.parents[1]/repo/"local/android"/("run-20261221-"+stamp)
    m=json.loads((root/"run.json").read_text())
    for k in ("gs-end.bin","gs-pictures.bin","gs-packets.bin"):
        require(file_hash(root/k)==m["stream"][k])
    with ExitStack() as stack:
        packets=maps(stack,root/"gs-packets.bin")
        pictures=maps(stack,root/"gs-pictures.bin")
        frames=0
        for n,(_,kind,field,_,payload) in enumerate(messages(packets),1):
            if kind!=6: continue
            offset=ROW*frames
            require(PICTURE.unpack_from(pictures,offset)[:2]==(field,n) and field==first-3+frames)
            at=offset+PICTURE.size
            state=pictures[at:at+GS_BYTES]
            require(lib.valid(first,payload,state))
            require(not lib.valid(first,payload[:16]+bytes(16)+payload[32:],state))
            require(not lib.valid(first,payload,state[:31*8]+bytes(8)+state[32*8:]))
            at+=GS_BYTES
            if frames==0: initial=pictures[at:at+VRAM]
            frames+=1
        require(frames==104 and len(pictures)==frames*ROW)
        last=pictures[at:at+VRAM]
    span=512*(448 if first in (5480,6100) else 512)*4
    require(not lib.valid(10800,payload,state))
    result=(ctypes.c_uint*4)()
    def run(i,change):
        trial=bytearray(initial)
        for j in change:
            trial[i]+=j if trial[i]<=255-j else -j
            i+=1
        return lib.compare(first,initial,bytes(trial),result)
    if first==5480:
        require(initial[932504]==122 and run(932504,[1])==VRAM and list(result)==[1,1,0,0])
    for i in (0,span-4,span,span*2-4):
        require(run(i,[1,10,LIMIT-1])==VRAM and list(result)==[1,LIMIT-1,0,0])
        for j in range(3): require(run(i+j,[LIMIT])==VRAM and result[2+i//span]==1)
        require(run(i,[1,1,1,1])==i+3)
    cap=allowance(512,span//2048)
    # Three bad channels count once. Unused budget on the other page cannot
    # rescue a frame with one excess pixel, even at the last address.
    for page in (0,1):
        trial=bytearray(VRAM)
        start=page*span
        trial[start:start+4*cap]=b"\xff\x14\x80\0"*cap
        require(lib.compare(first,bytes(VRAM),bytes(trial),result)==VRAM and result[2+page]==cap)
        trial[start+span-2]=LIMIT
        require(lib.compare(first,bytes(VRAM),bytes(trial),result)==start+span-4)
    for i in (2*span,2*span+1,VRAM-1): require(run(i,[1])==i)
    end=(root/"gs-end.bin").read_bytes()
    require(lib.close_ok(end,end,len(end),last,last))
    changed=bytes([last[0]^1])+last[1:]
    trial=end.replace(last,changed)
    require(trial!=end and lib.close_ok(end,trial,len(end),last,changed))
    for i in (0,2741,2741+VRAM,2741+VRAM+8,2741+2*VRAM+12,len(end)-1):
        bad=bytearray(trial)
        bad[i]^=1
        require(not lib.close_ok(end,bytes(bad),len(end),last,changed))
    print(first,frames,"layouts, RGB, non-color and closing checks passed",flush=True)
    save_audit(root/"ordered-rgb-v2.json",dict(policy=POLICY,limit=LIMIT,allowed_per_plane=cap,first=first,frames=frames,
               stream=m["stream"],header=file_hash(SOURCE/"ordered_rgb.hpp"),
               red_tie=[122,123] if first==5480 else None))


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as work:
        path=Path(work)/"rgb.so"
        subprocess.run(["clang++-18","-std=c++20","-O2","-Wall","-Werror","-fPIC","-shared",
                        "-I",SOURCE,"-x","c++","-","-o",path],input=WRAPPER.encode(),check=True)
        lib=ctypes.CDLL(str(path))
        lib.valid.restype=lib.close_ok.restype=ctypes.c_bool
        for first,game,stamp in ((5480,3,"063753"),(6100,3,"064220"),(8700,2,"034607"),(9350,2,"142300")):
            audit(lib,first,f"toca-race-driver-{game}",stamp)
