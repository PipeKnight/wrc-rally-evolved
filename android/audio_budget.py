"""Replay field clocks as a 48 kHz supply budget, without inferring speaker timestamps."""
import argparse
import json
from pathlib import Path

from pilot_manifest import file_hash
from rig_report import records,save_audit


RATE=48000
EE=294912000
NS=1000000000


def drought(times,first,hz,extra=None):
    """Largest positive wall minus guest interval, exact until conversion to ms.

    With extra=0, rescale all intervals by the same factor to reach real
    time on average. A positive extra is throughput above that average.
    """
    count=len(times)-1
    if (hz not in (50,60) or count<=0 or any(b<=a for a,b in zip(times,times[1:]))
            or extra is not None and (not isinstance(extra,int) or extra<0)):
        raise ValueError("invalid field timestamps or speed")
    # Each prefix is a rational number of seconds with this denominator.
    scale,weight=(NS,hz) if extra is None else ((times[-1]-times[0])*(100+extra),count*100)
    denominator=scale*hz
    peak=low=left=begin=end=0
    for i,t in enumerate(times):
        prefix=(t-times[0])*weight-i*scale
        if prefix-low>peak:
            peak,begin,end=prefix-low,left,i
        if prefix<low:
            low,left=prefix,i
    return dict(first=first+begin,end=first+end,ms=peak*1000/denominator,
                frames_ceil=(peak*RATE+denominator-1)//denominator)


def supply(rows,first,end,hz):
    """Model the worst continuous deficit from a verified field sequence."""
    count=end-first
    if hz not in (50,60) or count<=0 or any(rows[f+1][4]-rows[f][4]!=EE//hz for f in range(first,end)):
        raise ValueError("need a continuous fixed-rate steering trace")
    times=[rows[f][1] for f in range(first,end+1)]
    elapsed=times[-1]-times[0]
    fields=count*(RATE//hz)
    return dict(wall_ns=elapsed,
                guest_frames=fields,frames_per_field=RATE//hz,guest_frames_per_s=fields*NS/elapsed,
                deficit_ms=(elapsed*hz-count*NS)/(hz*1e6),actual=drought(times,first,hz),
                normalized={str(g):drought(times,first,hz,g) for g in (0,1,5,10)})


def budget(path):
    meta,rows,pad,metrics=records(path)
    route=meta["route"]
    first,end,hz=route["start"],route["limit"],route["hz"]
    if [f for f,_ in pad]!=list(range(first,end)): raise ValueError("need a continuous steering trace")
    result=dict(run=path.name,game=meta["game"],apk=meta["apk"],route=meta["route_id"],
                hz=hz,first=first,end=end,field_ms=metrics["wall_ms"],**supply(rows,first,end,hz))
    evidence=["run.json","rig-fields.txt","rig-polls.txt"]
    if meta["audio"]:
        from motegi_audit import START,END,audio,journal
        cfg=meta["motegi"]
        log=path/"motegi.txt"
        if (meta["game"],first,end,cfg["mode"])!=("rre",START,END,3) or file_hash(log)!=cfg["sha256"]:
            raise ValueError("unverified audio journal")
        _,sound,_=journal(log.read_text(),3,cfg["depth"],cfg["detail"],rows)
        measured=audio(3,sound)
        fields=result["guest_frames"]
        if (measured["frames"]!=fields or measured["calls"]*32!=fields or
                not rows[first][1]<=sound[0].before<=sound[0].after<rows[first+1][1] or rows[end][1]>sound[1].before):
            raise ValueError("unmatched SPU2 batches or endpoint interval")
        result["aaudio"]=dict(measured,accepted_per_s=measured["accepted"]*NS/result["wall_ns"])
        evidence.append(log.name)
    result["sources"]={k:file_hash(path/k) for k in evidence}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs",nargs="+",type=Path)
    args=parser.parse_args()
    for path in args.runs:
        result=budget(path)
        save_audit(path/"audio-budget-v1.json",result)
        print(json.dumps(result,indent=2))
