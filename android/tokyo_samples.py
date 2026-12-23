"""Reconstruct Drift 2 and Zero watchpoints without the renderer's address tables."""
from collections import Counter
import math
import struct


ROW=struct.Struct("<128I")
FLOATS=struct.Struct("<128f")
F32=struct.Struct("<f")


def f32(n):
    return F32.unpack(F32.pack(n))[0]


def word32(bp,width,x,y):
    page=(y//32)*width+x//64
    dx=(x&1)|((x&6)<<1)|((x&8)<<3)|((x&16)<<4)|((x&32)<<5)
    dy=((y&1)<<1)|((y&6)<<3)|((y&8)<<4)|((y&16)<<5)
    return (bp*64+page*2048+dx+dy)&1048575


def word_z16s(bp,width,x,y):
    page=(y//64)*width+x//64
    block=24^((y>>3&1)|(x>>3&2)|(y>>3&4)|(y>>1&8)|(x>>1&16))
    # x bit 3 selects the high half in the same word.
    inner=(x&1)|((x&6)<<1)|((y&1)<<1)|((y&6)<<3)
    return (bp*64+page*2048+block*64+inner)&1048575


def channels(word):
    return word.to_bytes(4,"little")


def unpack(blob,count):
    if not 1<=count<=511 or len(blob)!=(1+count)*ROW.size:
        raise ValueError("truncated or overflowing trace")
    head,*rows=ROW.iter_unpack(blob)
    if head[0]!=count or any(head[1:]): raise ValueError("damaged trace counter")
    return rows


def early(a,x,y,z):
    flags,modes=a[88],a[95]
    if not (a[98]&65535)<=x<=a[98]>>16 or not (a[99]&65535)<=y<=a[99]>>16: return False
    if (modes>>28)&3==2+(y&1): return False
    if not flags&512: return True
    test=modes>>8&3
    z=min(z,a[111])
    return (False,True,z>=a[7],z>a[7])[test]


def attributes(a,b,x,y,stats):
    """Compare exact binary32 schedules. These are diagnostics, never an RGB tolerance."""
    sprite=a[61]&255
    if sprite:
        stats["sprites"]+=1
        if any(a[12:18]): raise ValueError("triangle result on a sprite")
        z=a[84]
    else:
        stats["triangles"]+=1
        dx=[f32(v-x) for v in b[64:70:2]]
        dy=[f32(v-y) for v in b[65:70:2]]
        cross=[f32(dx[i]*dy[j]-f32(dx[j]*dy[i])) for i,j in ((1,2),(2,0),(0,1))]
        inv=b[70]
        if not math.isfinite(inv) or not inv or a[87]>7: raise ValueError("invalid edge setup")
        stats["edge_fused"]+=sum(f32(v*inv)==w for v,w in zip(cross,b[12:15]))
        inside=all(v>0 or v==0 and a[87]&(1<<i) for i,v in enumerate(b[12:15]))
        if a[17]!=inside: raise ValueError("edge test disagrees with inclusive mask")
        if not inside:
            if any(a[15:52]): raise ValueError("rejected triangle reached shading")
            return
        stats["covered"]+=1
        w0,w1,_,w2=b[12:16]
        stats["third_fused"]+=w2==f32(1-f32(cross[0]+cross[1])*inv)
        stats["third_split"]+=w2==f32(f32(1-w0)-w1)
        stats["third_sum"]+=w2==f32(1-f32(w0+w1))
        stats["third_edge"]+=w2==b[14]
        step=f32(f32(b[85]*w1)+b[86]*w2)
        z=a[16]
        stats["depth_fused"]+=z==min(0xffffffff,max(0,a[84]+math.floor(step)))
    if a[18]!=early(a,x,y,z): raise ValueError("different scissor, scan mask or Z test")
    if not a[18]:
        if any(a[19:52]): raise ValueError("rejected sample has attributes")
        return
    if a[19]!=z or (a[28],a[29],a[31])!=(a[88],a[95],a[102]):
        raise ValueError("wrong material or depth at plot")
    if sprite:
        stats["plotted_sprites"]+=1
        if b[20:24]!=tuple(channels(a[73])) or a[26]!=a[80] or b[27]!=(a[71]>>8&255):
            raise ValueError("wrong sprite endpoint")
        for i,p in enumerate((x,y)):
            delta=b[66+i]
            t=f32(f32(p-b[64+i])*f32(1/delta)) if delta else 0
            stats["sprite_reciprocal"]+=b[24+i]==f32(b[75+i]+f32(b[78+i]-b[75+i])*t)
    else:
        stats["plotted_triangles"]+=1
        for i,(u,v,w) in enumerate(zip(*map(channels,a[72:75]))):
            stats["color_fused"]+=b[20+i]==f32(f32(u+(v-u)*w1)+(w-u)*w2)
        for i in range(3):
            stats["stq_fused"]+=b[24+i]==f32(f32(b[75+i]*w0+f32(b[78+i]*w1))+b[81+i]*w2)


def texture(a,b,stats):
    if not a[28]&2:
        if any(a[32:49]): raise ValueError("spurious texture access")
        return
    if (a[41]!=0 or a[43]!=1 or a[39:41]!=a[45:47] or a[42]!=a[44] or
            a[47:49]!=(a[103]&255,a[103]>>8) or max(a[47:49])>10 or
            a[38]!=bool(a[28]&16384) and not a[30]):
        raise ValueError("not the recorded single-level texture path")
    stats["samples"]+=1
    for i in (0,1):
        scale=1<<a[47+i]
        q=b[26] or 1
        s=b[24+i]
        fst=bool(a[28]&16)
        stats["uv_divide"]+=b[45+i]==(s/16 if fst else f32(s/q*scale))
        stats["uv_reciprocal"]+=b[45+i]==(s/16 if fst else f32(s*f32(1/q)*scale))
    if not a[38]:
        if any(a[32:38]): raise ValueError("taps on a nearest sample")
        return
    stats["filtered"]+=1
    fx,fy=b[36:38]
    for weight,val in zip((fx,fy),b[39:41]):
        t=f32(val-.5)
        if weight!=f32(t-math.floor(t)): raise ValueError("wrong filter fraction")
    for i,(u,v,w,z) in enumerate(zip(*map(channels,a[32:36]))):
        top=f32(u+(v-u)*fx)
        bottom=f32(w+(z-w)*fx)
        diff=f32(bottom-top)*fy
        result=channels(a[42])[i]
        stats["filter_fused"]+=result==int(f32(f32(top+diff)+.5))
        stats["filter_split"]+=result==int(f32(f32(top+f32(diff))+.5))


def store(a,b,stats):
    """Reconstruct modulate/decal, optional fog, the GS blend equation and Z stores."""
    flags,modes=a[28:30]
    tfx=modes>>20&3
    if tfx>1 or flags&(128|1024|4096) or not flags&2048:
        raise ValueError("unsupported write path")
    rgba=list(map(int,b[20:24]))
    if flags&2:
        for i,v in enumerate(channels(a[44])):
            if i<3 or flags&8192: rgba[i]=v if tfx else min(255,v*rgba[i]>>7)
    if flags&4:
        fog=int(b[27])
        for i,v in enumerate(channels(a[109])[:3]): rgba[i]=(fog*rgba[i]+(255-fog)*v)>>8
    alpha=rgba[3]
    ref=a[96]
    alpha_ok=not flags&64 or (False,True,alpha<ref,alpha<=ref,alpha==ref,alpha>=ref,alpha>ref,alpha!=ref)[modes&7]
    fail=modes>>4&3
    write=alpha_ok or fail in (1,3)
    if a[49]!=write: raise ValueError("incorrect alpha test")
    if write:
        stats["writes"]+=1
        mask=a[92]|(0 if alpha_ok or fail!=3 else 0xff000000)
        if flags&8:
            dst=channels(a[6])
            factor=(alpha,dst[3],a[97],a[97])[modes>>16&3]
            for i in range(3):
                choices=(rgba[i],dst[i],0,0)
                u,v,w=(choices[modes>>k&3] for k in (12,14,18))
                rgba[i]=min(255,max(0,((u-v)*factor>>7)+w))
        if a[50]!=mask or channels(a[51])!=bytes(rgba): raise ValueError("incorrect color, alpha or mask")
    elif a[50] or a[51]: raise ValueError("unexpected frame write")
    # On a masked ALWAYS pass Z can alias color in another invocation.
    # Those two diagnostic loads do not describe an owned halfword.
    if a[91]==48:
        # Zero draws directly to the Z32 word as a framebuffer. The
        # alpha-fail FB_ONLY clear must replace both views of that word.
        if (a[5]!=a[9] or a[6]!=a[7] or a[10]!=a[11] or not write or
                alpha_ok or fail!=1 or modes>>8&3!=1):
            raise ValueError("unverified shared Z32 write")
        stats["shared_z32"]+=1
    elif a[93]==a[89] and flags&32 and modes>>8&3==1:
        stats["aliased_z"]+=1
    else:
        depth=bool(flags&512 and not flags&32 and (alpha_ok or fail==2))
        if a[11]!=(min(a[19],a[111]) if depth else a[7]): raise ValueError("incorrect depth write")


def raster(a,x,ys,stats,*,zero=False):
    b=FLOATS.unpack(ROW.pack(*a))
    y=a[52]
    bp,width,psm,_,zbp,zpsm=a[89:95]
    if zero:
        valid=(bp,width,psm) in ((0,10,0),(2240,10,0),(4480,10,48)) and (zbp,zpsm)==(4480,48)
        zmax=0xffffffff
        layout=(bp*256,width,2048 if psm else 0,86,zmax,zbp*256,width,2048,86,zmax)
        zword=word32(zbp,width,x,y)^1536
    else:
        valid=(bp,width) in ((0,10),(4480,10),(6720,10),(8960,4)) and (psm,zpsm)==(0,58)
        zmax=65535
        layout=(bp*256,width,0,86,0xffffffff,zbp*256,width,16384,614,zmax)
        zword=word_z16s(zbp,width,x,y)
    if (not valid or y not in ys or any(a[53:60]) or any(a[i]>1 for i in (17,18,38,49)) or
            not all(math.isfinite(b[i]) for i in (*range(12,16),*range(20,28),36,37,39,40,45,46,
                                                   *range(64,71),*range(75,84),85,86)) or
            a[61]&255 not in (0,1) or not (a[62]&65535)<=x<=(a[63]&65535) or
            not a[62]>>16<=y<=a[63]>>16 or a[111]!=zmax or max(a[7],a[11])>zmax or
            a[118:]!=layout or a[5]!=(zword if psm else word32(bp,width,x,y)) or a[9]!=zword):
        raise ValueError("invalid coordinates, setup or physical word")
    attributes(a,b,x,y,stats)
    if a[18]:
        texture(a,b,stats)
        store(a,b,stats)
    if a[10]!=(a[51]&~a[50]|a[6]&a[50] if a[49] else a[6]):
        raise ValueError("incorrect CT32 result")


def scanout(display,field,point,rgb,game):
    x,y=point
    if game not in ("txrd2","txrz"): raise ValueError("unsupported trace game")
    zero=game=="txrz"
    page=(0 if field in (2700,4950,8650) else 2240) if zero else 4480
    addr=word32(page,10,x,y//2)
    if (display[:3]!=(field,2,field) or display[4]>=2048 or display[5]!=addr or channels(display[6])!=rgb+b"\xff" or
            display[6]!=display[7]|0xff000000 or display[8:16]!=(page,10,0,0,0,640,448,1) or any(display[16:])):
        raise ValueError("different scanout word, layout or RGB")
    return addr


def journal(blob,count,field,point,rgb,*,game="txrd2"):
    rows=unpack(blob,count)
    display=rows.pop()
    addr=scanout(display,field,point,rgb,game)
    x,y=point
    zero=game=="txrz"
    stats=Counter()
    commands={}
    setups={}
    pixels={}
    keys=set()
    last=(0,0)
    serials={}
    for a in rows:
        f,serial,index=a[2:5]
        cmd=(serial,index)
        key=(*cmd,a[8],a[52])
        if (a[:2]!=(field,1) or not field-3<=f<=field or not serial or cmd<last or
                index>=2048 or not a[60]<=a[8]<65536 or
                cmd>=display[3:5] or key in keys or serials.setdefault(f,serial)!=serial):
            raise ValueError("misplaced raster record")
        if commands.setdefault((*cmd,a[8]),a[60:])!=a[60:]: raise ValueError("different repeated primitive")
        if setups.setdefault((*cmd,a[60]),a[88:])!=a[88:]: raise ValueError("different repeated setup")
        # Parallel pixels can reserve records in either order. Within a
        # pixel the ordered list must consume its own previous CT32 write.
        pixel=(*cmd,a[52])
        prior=pixels.get(pixel)
        if prior and (a[8]<=prior[8] or a[5]!=prior[5] or a[6]!=prior[10]):
            raise ValueError("broken per-pixel primitive or color sequence")
        pixels[pixel]=a
        keys.add(key)
        last=cmd
        raster(a,x,{y//2,y,y+1},stats,zero=zero)
    serial=display[3]
    if not serial or serials!={f:serial+f-field for f in range(field-3,field+1)}:
        raise ValueError("missing field or submission")
    writers=[a for a in rows if a[5]==addr and a[49]]
    if not writers or writers[-1][2]!=field-1 or writers[-1][10]!=display[7]:
        raise ValueError("missing previous-field interlaced producer")
    if zero:
        # At a transparent glyph boundary the most recent writer can be
        # a clear to the same value. Include rejected texture samples too.
        if field in (2700,4950,8650,19900):
            glyphs=[a for a in rows if a[2]==field-1 and a[5]==addr and a[18] and
                    a[61]&255==1 and a[28]&0x52==0x52 and a[31]==20 and not a[38]]
            if len(glyphs)!=(2 if field==4950 else 1): raise ValueError("missing T4 FST glyph")
            stats["glyphs"]=len(glyphs)
            stats["glyph_writes"]=sum(a[49] for a in glyphs)
        return rows,dict(records=count,serial=serial,display_index=display[4],word=addr,rgb=rgb.hex(),
                         writer=list(writers[-1][2:5]),counts=dict(stats))
    if sum(a[2]==field-1 and a[28]==0xea3a for a in writers)!=2:
        raise ValueError("missing two-pass interlaced producer")
    changing=[a for a in writers if (a[6]^a[10])&0xffffff]
    if not changing or changing[-1][2]!=field-1: raise ValueError("missing previous-field color")
    return rows,dict(records=count,serial=serial,display_index=display[4],word=addr,rgb=rgb.hex(),
                     writer=list(changing[-1][2:5]),counts=dict(stats))
