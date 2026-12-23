"""Audit two Hockenheim queue samples and locate the first differing message."""
import argparse
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path
from statistics import median
import struct

from rig_report import match_images, quantile, records, same_route
from rig_route import messages, packets
from wait_report import summarize


def compare_streams(left,right):
    for index,(a,b) in enumerate(zip_longest(left,right),1):
        if a is None or b is None: raise ValueError(f"missing queue record {index}")
        if a[:5]!=b[:5]:
            raise ValueError(f"record {index}: marker/type/size/args {a[:5]} vs {b[:5]}")
        if a[5]!=b[5]:
            byte=next(i for i,(x,y) in enumerate(zip(a[5],b[5])) if x!=y)
            raise ValueError(f"field {a[0]} record {index} path {a[3]} qword {byte//16} byte {byte%16} differs")


def traffic(stream):
    # Like gs/gif.cpp::walk, keep partial tags independently for paths 1/2/3.
    # This framing check assumes the first message on each path starts a tag.
    left=[0]*4
    mode=[None]*4
    counts={p:Counter() for p in (1,2,3)}
    queue=Counter()
    for field,kind,size,p,words,data in stream:
        # Logical queue bytes, not occupancy. Excludes kWrap padding.
        queue[field]+=16+size
        if kind!=1: continue
        stats=counts[p]
        stats["packets"]+=1
        stats["bytes"]+=size
        if left[p]: stats["continuations"]+=1
        pos=0
        while pos<words:
            if not left[p]:
                tag,=struct.unpack_from("<Q",data,16*pos)
                pos+=1
                loops=tag&0x7fff
                regs=(tag>>60) or 16
                fmt=(tag>>58)&3
                mode[p]=("packed","reglist","image","image")[fmt]
                left[p]=(loops*regs,(loops*regs+1)//2,loops,loops)[fmt]
                stats["tags"]+=1
            take=min(left[p],words-pos)
            stats[mode[p]]+=16*take
            left[p]-=take
            pos+=take
    if any(left): raise ValueError(f"unfinished GIF tags under idle-path assumption: {left[1:]}")
    return counts,queue


def path3_uploads(data):
    """Recognize only complete A+D setup / IMAGE pairs in a TOCA Path 3 packet."""
    offset=0
    while offset<len(data):
        tag,regs=struct.unpack_from("<QQ",data,offset)
        offset+=16
        if (tag&0x7fff)!=1 or (tag>>58)&3:
            raise ValueError("unrecognized Path 3 setup tag")
        n=tag>>60
        if n==1 and regs&15==14 and offset+16==len(data) and data[offset+8]==0x3f:
            return  # TEXFLUSH
        if n!=4 or regs&0xffff!=0xeeee or offset+80>len(data):
            raise ValueError("expected four transfer registers")
        buf,a,pos,b,rect,c,direction,d,image,_=struct.unpack_from("<10Q",data,offset)
        offset+=80
        if [x&255 for x in (a,b,c,d)]!=[0x50,0x51,0x52,0x53] or direction&3 or (image>>58)&3!=2:
            raise ValueError("expected host-to-local IMAGE")
        fmt=buf>>56&63
        width,height=rect&4095,rect>>32&4095
        size=(image&0x7fff)*16
        if fmt not in (0,2) or size!=width*height*{0:4,2:2}[fmt] or offset+size>len(data):
            raise ValueError("unsupported or incomplete Path 3 image")
        key=(buf>>32&16383,buf>>48&63,fmt,pos>>32&2047,pos>>48&2047,width,height)
        yield key,data[offset:offset+size]
        offset+=size


def path3_reuse(stream):
    """Measure recurring input bytes, never infer that a VRAM write is redundant."""
    packets_by_field=defaultdict(list)
    for field,kind,_,path,_,data in stream:
        if kind==5: packets_by_field[field]=[]
        if kind==1 and path==3: packets_by_field[field].append(data)
    if not packets_by_field: return None
    first=next(iter(packets_by_field.values()))
    if not first or any(group!=first for group in packets_by_field.values()): return None
    content=defaultdict(set)
    sizes=Counter()
    writes=empty=0
    for packet in first:
        for key,data in path3_uploads(packet):
            if not data:
                empty+=1
                continue
            content[key].add(data)
            sizes[key]+=len(data)
            writes+=1
    return dict(identical_fields=len(packets_by_field),packets_per_field=len(first),
                packet_bytes=sum(map(len,first)),empty_images=empty,writes=writes,image_bytes=sum(sizes.values()),
                destinations=len(content),rewritten_with_different_data=sum(len(v)>1 for v in content.values()),
                bytes_to_those_destinations=sum(sizes[k] for k,v in content.items() if len(v)>1))


def wrap_pressure(sizes,capacity=8<<20):
    """Empty, stationary consumer: count aligned starting offsets needing a pop."""
    if not sizes or any(n<16 or n%16 or n>capacity//4 for n in sizes):
        raise ValueError("model needs aligned, inline messages")
    free=capacity-sum(sizes)
    if free<0: raise ValueError("pair already exceeds capacity before wrapping")
    # While the sum fits, the end of the ring can cut through at most one
    # message. For each n-byte message the possible pads are 16..n-16.
    # Count only pads strictly larger than the space left by the pair.
    blocked=sum(max(0,(n-free-16)//16) for n in sizes)
    return free,blocked,max(0,max(sizes)-16-free)


def tightest_pair(stream):
    groups=defaultdict(list)
    for f,_,n,_,_,_ in stream: groups[f].append(16+n)
    pairs=[(f,groups[f]+groups[f+1]) for f in sorted(groups)[:-1]]
    f,sizes=max(pairs,key=lambda pair:sum(pair[1]))
    if sum(sizes)>8<<20 or max(sizes)>2<<20: return None
    free,blocked,over=wrap_pressure(sizes)
    return dict(first=f,free_before_wrap=free,blocked_starts=blocked,aligned_starts=(8<<20)//16,
                worst_shortfall=over)


def analyze(path,run):
    meta,rows,_,_=run
    first=meta["gif"]["first"]
    command=meta["command"]
    if int(command[command.index("sample")+1])!=first:
        raise ValueError("wrong capture marker")
    file=path/"rig-gif.bin"
    actual=packets(file,first)
    actual["paths"]={str(k):v for k,v in actual["paths"].items()}
    # The first capture format did not yet store the digest.
    expected=dict(meta["gif"])
    expected.setdefault("sha256",actual["sha256"])
    if actual!=expected:
        raise ValueError(f"{path.name}: capture differs from manifest")
    paths,queue=traffic(messages(file,first))
    print(path.name,actual)
    for p,stats in paths.items(): print("GIF path",p,dict(stats))
    print("Logical queue bytes by marker",dict(queue))
    print("Stationary consumer, 8 MiB ring model",tightest_pair(messages(file,first)))
    print("Recurring Path 3 input",path3_reuse(messages(file,first)))
    images=match_images(rows,list(map(int,(path/"rig-images.txt").read_text().splitlines())))
    waits=(path/"runtime-waits.txt").read_text(errors="replace").splitlines()
    start,end=meta["route"]["start"],meta["route"]["limit"]
    print("Complete wait windows",summarize(waits,start,end))
    # A sampled marker f precedes the queue's kPresent(f+1).
    for lo,hi in ((start,end),(first,first+8)):
        print("Presentations",lo+1,"through",hi,"(median / p95 ms)")
        for label,a,b in (("prepare and submit",2,10),("surface call through release",10,3),
                          ("surface start to acquisition",10,None)):
            values=[((rows[i][b] if b else images[i])-rows[i][a])/1e6 for i in range(lo+1,hi+1)]
            if min(values)<0: raise ValueError("out-of-order presentation")
            print(label,round(median(values),3),round(quantile(values,.95),3))
    return messages(file,first)


def compare(reference,trial):
    if reference.resolve()==trial.resolve(): raise ValueError("need a distinct repeat")
    a,b=records(reference),records(trial)
    same_route(trial.name,a,b)
    if a[0]["command"]!=b[0]["command"]: raise ValueError("different instrumentation")
    compare_streams(analyze(reference,a),analyze(trial,b))
    expected={f"test-{f}.png" for f in [*range(8050,9700,50),9699]}
    for path in (reference,trial):
        if {p.name for p in path.glob("test-*.png")}!=expected:
            raise ValueError(f"{path.name}: missing or extra DTM checkpoints")
    for name in sorted(expected):
        if (reference/name).read_bytes()!=(trial/name).read_bytes():
            raise ValueError(f"different checkpoint {name}")
    print("Identical queue records, retained payloads and",len(expected),"PNG files")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference",type=Path)
    parser.add_argument("repeat",type=Path,nargs="?")
    args=parser.parse_args()
    if args.repeat: compare(args.reference,args.repeat)
    else: analyze(args.reference,records(args.reference))
