"""Reconcile Android ImageReader events with completed SS1 Vulkan presents."""
from collections import Counter
import re
import zipfile

from pilot_manifest import file_hash
from rig_report import match_images


FILES=("rig-reader.txt","rig-surface.txt")
ARMS=("mailbox","fifo","mailbox-hold","fifo-hold")
ORDER=ARMS+ARMS[::-1]


def enabled(apk):
    with zipfile.ZipFile(apk) as z:
        return b"rig-reader.txt" in z.read("classes.dex")


def presentation(mode):
    if mode not in ARMS: raise ValueError("unknown reader mode")
    return mode.split("-")[0].title()+" (the surface offers Mailbox, Fifo), frame latency default"


def collect(adb,path,base):
    hashes={}
    for name in FILES:
        adb("pull",base+name,path/name)
        hashes[name]=file_hash(path/name)
        if hashes[name]!=adb("shell","sha256sum",base+name).split()[0]:
            raise ValueError("changed SS1 reader journal: "+name)
    return hashes


def audit(path,m,rows,mode,*,diagnostic=False):
    if (m["observed"]["present"]!=presentation(mode) or
            m.get("reader")!={k:file_hash(path/k) for k in FILES} or
            not diagnostic and mode!="fifo"):
        raise ValueError("unverified reader or presentation policy")
    header,*body=(path/FILES[0]).read_text().splitlines()
    tag,policy,*info=header.split()
    pid,n,empty,count,drained,errors,stop,join,end=map(int,info)
    result=(path/"result.txt").read_text()
    if (tag!="R" or policy!=mode or pid<=0 or errors or not 0<stop<=join<=end or n<=0 or count<=0 or
            len(body)!=n+count or not 0<=drained<=count or
            re.findall(r"^INSTRUMENTATION_RESULT: pid=(\d+)$",result,re.M)!=[str(pid)] or
            re.findall(r"^INSTRUMENTATION_RESULT: presented=(\d+)$",result,re.M)!=[str(count)]):
        raise ValueError("incomplete or failed SS1 reader")
    callbacks=[]
    prev=0
    for i,line in enumerate(body[:n]):
        label,event,a,b=line.split()
        a,b=int(a),int(b)
        if label!="C" or event!=str(i) or not prev<=a<=b<=join or not a:
            raise ValueError("invalid SS1 callback")
        prev=b
        callbacks.append((a,b))
    hold=mode.endswith("-hold")
    if hold and (n<180 or callbacks[179][1]-callbacks[179][0]<399_000_000):
        raise ValueError("missing SS1 hold injection")
    images=[]
    stamps=[]
    seen=Counter()
    for line in body[n:]:
        label,event,t,stamp=line.split()
        event,t,stamp=int(event),int(t),int(stamp)
        if label!="A" or not -1<=event<n or (event>=0 and seen[-1]):
            raise ValueError("invalid SS1 reader event")
        a,b=(join,end) if event==-1 else (callbacks[event][1],callbacks[event+1][0] if event+1<n else join)
        if not a<=t<=b or images and t<=images[-1]: raise ValueError("unordered SS1 acquisition")
        seen[event]+=1
        images.append(t)
        stamps.append(stamp)
    if (seen[-1]!=drained or empty!=n-len(set(seen)-{-1}) or
            images!=list(map(int,(path/"rig-images.txt").read_text().splitlines()))):
        raise ValueError("different callback or acquisition totals")
    frames=[row for row in rows.values() if row[10]]
    returns=[]
    prev=0
    for line,row in zip((path/FILES[1]).read_text().splitlines(),frames,strict=True):
        a,b,status=map(int,line.split())
        if status!=1 or a!=row[10] or not prev<=row[2]<=a<=b<=row[3]<=stop:
            raise ValueError("failed or unmatched SS1 surface present")
        prev=b
        returns.append((a,b))
    if not returns or len(returns)<count: raise ValueError("extra image or missing SS1 surface attempts")
    missing=len(returns)-count
    if not diagnostic or not missing: match_images(rows,images)
    # Image.getTimestamp() is supplied by the producer. Do not assign IDs
    # from that clock or infer a missing field by shifting the acquisitions.
    ordered=stamps[0]>0 and all(a<b for a,b in zip(stamps,stamps[1:]))
    summary=dict(mode=mode,presents=len(returns),acquired=count,missing=missing,callbacks=n,empty=empty,
                 drained=drained,max_per_callback=max((seen[i] for i in range(n)),default=0),
                 monotonic_image_stamps=ordered,distinct_stamps=len(set(stamps)),
                 max_acquire_gap_ms=max((b-a for a,b in zip(images,images[1:])),default=0)/1e6,
                 max_present_ms=max(b-a for a,b in returns)/1e6)
    if hold:
        a,b=callbacks[179]
        summary.update(hold_ms=(b-a)/1e6,returned_during_hold=sum(a<=t<=b for _,t in returns),
                       first_drain=seen[179])
    return summary
