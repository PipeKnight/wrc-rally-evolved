"""Read-only guest timer mirrors; keep race time, field schedule and wall time separate."""
import hashlib
import json
import math
import struct

from pilot_manifest import file_hash


# Binary32 sample digests from the independently replayed HUD-anchored
# dtm-timer-v1-60s and osc-timer-v1-60s receipts, including both endpoints.
MINUTE={
    "toca2":(8700,50,[0x00510480,0x00510484,0x005104b8],
             "2694435d8d18c39250e2257c25371da7d6c6d0d2a513df3b12bb010324913ad8"),
    "toca3":(5400,60,[0x0055ae04,0x0055d3a8,0x0055d3f4],
             "35c68bb810883760a4d09ca65d85898c9b033ffe4e9adbd9e2ec0bbae5f5ee41"),
}


def minute_clock(game,text,rows):
    first,hz,addresses,expected=MINUTE[game]
    return race_clock(text,rows,first,first+60*hz,addresses,expected)


def race_clock(text,rows,first,last,addresses,expected,*,hz=None):
    """The address set and full binary32 trace belong to one grid and duration."""
    header,*lines=text.splitlines()
    if header.split()!=["T","1",*map(str,addresses)]:
        raise ValueError("unverified guest timer addresses")
    seconds=[]
    for f,line in zip(range(first,last+1),lines,strict=True):
        i,*words=map(int,line.split())
        if i!=f or len(words)!=3 or len(set(words))!=1 or not 0<=words[0]<2**32:
            raise ValueError(f"{f}: missing or inconsistent race timer")
        t=struct.unpack("<f",struct.pack("<I",words[0]))[0]
        if (not math.isfinite(t) or seconds and
                (t<=seconds[-1] or rows[f][6:8]==rows[f-1][6:8] or rows[f][1]<=rows[f-1][1])):
            raise ValueError(f"{f}: stopped timer, wall clock or position")
        seconds.append(t)
    sample=hashlib.sha256(json.dumps(seconds,separators=(",",":")).encode()).hexdigest()
    # None: the caller has checked the timer by other means (interactive/pilot/audit_clock.py).
    if expected is not None and sample!=expected: raise ValueError("different race time from the fixed HUD control")
    wall=rows[last][1]-rows[first][1]
    elapsed=seconds[-1]-seconds[0]
    result=dict(first=first,last=last,steps=last-first,game_s=elapsed,wall_ns=wall,
                drift_pct=100*abs(elapsed-wall/1e9)/elapsed,samples=sample)
    if hz is not None:
        stride=hz*60
        if hz not in (50,60) or (last-first)%stride: raise ValueError("partial race minute")
        result["minutes"]=[]
        for i in range(0,last-first,stride):
            duration=seconds[i+stride]-seconds[i]
            ns=rows[first+i+stride][1]-rows[first+i][1]
            result["minutes"].append(dict(first=first+i,game_s=duration,wall_ns=ns,
                                          drift_pct=100*abs(duration-ns/1e9)/duration))
    return result


def trajectory(lines,start,last,hz,zero,*,mirrors=3):
    """Zero is the final stopped field. Require every subsequent tick, including lap crossings."""
    seconds={}
    previous=0.
    peak=0.
    for f,line in zip(range(start,last+1),lines,strict=True):
        i,*words=map(int,line.split())
        if i!=f or len(words)!=mirrors or len(set(words))!=1 or not 0<=words[0]<2**32:
            raise ValueError(f"{f}: missing or inconsistent race timer")
        t=struct.unpack("<f",struct.pack("<I",words[0]))[0]
        error=abs(t-max(0,f-zero)/hz)
        if (not math.isfinite(t) or error>.001 or (f<=zero and t!=0) or (f>zero and t<=previous)):
            raise ValueError(f"{f}: stopped, reset or drifting race timer: {t}")
        peak=max(peak,error)
        seconds[f]=previous=t
    return seconds,peak


def clio_time(target,first,last):
    source=target/"clio-time.txt"
    seconds,peak=trajectory(source.read_text().splitlines(),7101,last,60,7229)
    if not .025<seconds[7300]-1.15<.045:
        raise ValueError("Clio race timer no longer matches the 0:01.15 HUD")
    return dict(first=first,last=last,seconds=seconds[last]-seconds[first],steps=last-first,
                max_error_s=peak,sha256=file_hash(source))
