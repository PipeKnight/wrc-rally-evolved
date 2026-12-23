"""Rebuild square upload prefixes and check disjoint GS block ownership independently."""
import struct


# PS2 GS 256-byte block maps, independent of the bit interleave in UploadRun.
BLOCK32=((0,1,4,5,16,17,20,21),(2,3,6,7,18,19,22,23),
         (8,9,12,13,24,25,28,29),(10,11,14,15,26,27,30,31))
BLOCK16=((0,2,8,10),(1,3,9,11),(4,6,12,14),(5,7,13,15),
         (16,18,24,26),(17,19,25,27),(20,22,28,30),(21,23,29,31))


def bounds(r):
    bp,bw,psm,u,v,w,done,n,source,lead,fmt=r[:11]
    if (len(r)!=16 or psm not in (0,2) or u or v or done or lead or not w or not n or n%w or
            fmt&0x7fffffff!=(16 if psm else 32) or not 1<=bw<=63 or w>min(2048,bw*64) or n>w*2048):
        return None
    table=BLOCK16 if psm else BLOCK32
    h=len(table)*8
    # Enumerate every covered block of the final page. Earlier pages
    # cannot contain a higher block because the width fits the pitch.
    x,y=w-1,n//w-1
    last=bp+32*(x//64+(y//h)*bw)
    high=last+max(row[i] for row in table[:y%h//8+1] for i in range((x%64)//(16 if psm else 8)+1))+1
    return [bp,high] if high<=16384 else None


def command(data,offset,row,digest,version):
    f,s,_,_,_,x,y,square,count,total,at,_=row
    size=16 if square else 12
    stride=size+(3 if square and version>=5 else 0)
    end=offset+stride*count*4
    if square>1 or not count or offset!=at*4 or end>len(data):
        raise ValueError("invalid upload table")
    cursor=pixels=0
    spans=[]
    for j,entry in enumerate(struct.iter_unpack(f"<{stride}I",data[offset:end])):
        r=entry[:size]
        u,v,w,done,n=r[3:8]
        if not w or not n or r[11]!=cursor: raise ValueError("invalid upload prefix")
        span=bounds(r)
        if stride!=size:
            epoch,arena,declared=entry[size:]
            if not j: first,origin=epoch,arena
            if (not epoch or epoch!=first or arena!=origin+16*j or not 0<w<=4095 or
                    not done+n<=declared<=w*4095 or declared%w):
                raise ValueError("inconsistent emission, record location or TRXREG")
            if n!=declared: span=None
            digest.update(struct.pack("<3I",epoch,arena,declared))
        if square:
            bx=u//8
            by=(v+done//w)//8
            across=(u+w-1)//8-bx+1
            if r[12:]!=(bx,by,across,0): raise ValueError("invalid upload geometry")
            cursor+=across*((v+(done+n-1)//w)//8-by+1)
        else:
            cursor+=n
        pixels+=n
        spans.append(span)
        # Preserve cache vs arena, source word offset and lead bits. Only
        # prefix word 11 resets at an original dispatch boundary.
        digest.update(struct.pack(f"<{size+3}I",f,s,0,square,*r[:11],*r[12:]))
    groups=cursor if square else (cursor+63)//64
    if total!=cursor or (x,y)!=(min(1024,groups),(groups+1023)//1024):
        raise ValueError("wrong upload dispatch dimensions")
    return end,pixels,spans


def merge_ranges(base,trial):
    """Every candidate command must comprise one or more intact control commands."""
    i=0
    ranges=[]
    for groups,spans in trial:
        start=i
        records=[]
        while len(records)<len(spans) and i<len(base):
            records.extend(base[i][1])
            i+=1
        if records!=spans or i==start: raise ValueError("split or reordered original upload")
        ranges.append(range(start,i))
        if i==start+1: continue
        if not 0<groups<=1024 or len(spans)>16 or None in spans or groups!=sum(v[0] for v in base[start:i]):
            raise ValueError("unsupported upload merge")
        prior=[]
        for _,batch in base[start:i]:
            if any(a<hi and lo<b for a,b in batch for lo,hi in prior):
                raise ValueError("overlapping GS upload blocks")
            prior.extend(batch)
    if len(ranges)>=len(base) or i!=len(base): raise ValueError("no verified reduction in upload dispatches")
    return ranges


def verify_merges(base,trial):
    return len(base)-len(merge_ranges(base,trial))
