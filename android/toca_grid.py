"""Bind each long-grid phone run to its own stock menu, fixed Linux replay and race clock."""
import json
from math import isfinite
from pathlib import Path
from statistics import median

from pilot_manifest import file_hash
from rig_report import intervals
from toca_race_clock import MINUTE,race_clock,trajectory


# Folder, immutable replay receipt, controller stream, HUD timer samples.
REPLAYS={
    ("toca2",60):("dtm-16-v1-1200s/prefix-60s",
        "0d11c3b9524ae722a0bf8ab59fd0a35891846406ef882cededd9a273edcf371c",
        "0bfb18c5717bb2b21e0334bbccb24ceb9db1617ad72f1d27a1ef51e0048f5e68",MINUTE["toca2"][3]),
    ("toca2",1200):("dtm-16-v1-1200s",
        "137489b1fa0f7dad21225cd03863f5c3ff50a1e79185bf98df2d34a25bba98c8",
        "65f62062194e148342cc1a14ea4ded6057b3c5919c6546d2a3641e5a5aa77a69",
        "44b0d478e8e63fd1c8af01d7f68691fa1a91c81354118964ea6b963cece6cbef"),
    ("toca3",60):("clio-20-v2/60s",
        "4528be9f84b8f158faf9ad33320f80efe0a2645c0fe79bd2c9eaef7fbab72281",
        "589f82ab3e6a74d7be26974352fdc2d93652d6160cd7acf0a5331e6de2ccd61c",
        "490d81575101105298d5d48edcbc8f4872388cf95723fd719fa97002bcfbe875"),
    ("toca3",1200):("clio-20-v2/1200s",
        "b124bf5f968a033c171fdc90acdbaaeea9d952cad02d8dbc58de4a016bfa0def",
        "982730c805f7cf78721751cd61cb25dc9534f64d68eb73854b15d0b5c1949731",
        "45bf5b360f2be9394a7d2d77f30fad19c2a5b1417c61a873eb2afd8d594db98f"),
}


class Grid:
    def __init__(self,game,stage,seconds):
        if (game,seconds) not in REPLAYS: raise ValueError("unqualified long-grid recording")
        self.game,self.seconds=game,seconds
        folder,self.receipt,self.sha,self.timer=REPLAYS[game,seconds]
        self.folder=stage/"ordered-host"/folder
        self.tape=self.folder/"author/rig-recorded.txt"
        if game=="toca2":
            self.checkpoint,self.first,self.hz=8000,8700,50
            self.name="Hockenheim DTM 16 laps"
            self.state=stage/"ordered-host/dtm-grid-v1-16/rig-dtm-8000.state"
            self.filename="rig-dtm-16-8000.state"
            self.seed="blank-profile.ps2"
            self.card="rig-seed.ps2"
            self.addresses=[0x00510480,0x005104b8,0x0152be5c]
            if seconds==60: self.tape=self.folder/"rig-input.txt"
        else:
            self.checkpoint,self.first,self.hz=7100,7700,60
            self.name="Hockenheim Short Clio Cup 20 laps v2"
            self.state=stage/"ordered-host/clio-grid-v2-20/rig-clio-7100.state"
            self.filename=self.state.name
            self.seed="m1/test.ps2"
            self.card="rig-clio-seed.ps2"
            self.addresses=MINUTE["toca3"][2]
        self.last=self.first+seconds*self.hz
        path=self.folder/"distance-v1.json"
        if file_hash(path)!=self.receipt or file_hash(self.tape)!=self.sha:
            raise ValueError("different long-grid replay or tape")
        source=json.loads(path.read_text())
        launch=self.folder/"fixed/launch.json"
        if file_hash(launch)!=source["sources"]["fixed"]["launch.json"]:
            raise ValueError("different grid launch")
        plan=json.loads(launch.read_text())
        self.state_sha=plan["inputs"][self.state.name]
        self.seed_sha=plan["inputs"][Path(self.seed).name]
        if (plan["driver"] or plan["route"]!=source["route"] or plan["tape"]!=self.sha or
                file_hash(self.state)!=self.state_sha or source["game"]!=game):
            raise ValueError("different endurance checkpoint or controller")
        self.route=dict(name=self.name,start=self.first,limit=self.last,hz=self.hz,steps=[],rtc=1700000000,
                        host_route=source["route"],**{self.card:self.seed_sha,"rig-input.txt":self.sha})
        if game=="toca3":
            from toca_distance import digest
            timer=self.folder/"fixed/clio-time.txt"
            proof=source["matched"]["timer"]
            if file_hash(timer)!=proof["sha256"] or proof["sha256"]!=source["sources"]["fixed"][timer.name]:
                raise ValueError("changed Clio race timer")
            values,_=trajectory(timer.read_text().splitlines(),self.checkpoint+1,self.last,self.hz,7229)
            samples=[values[f] for f in range(self.first,self.last+1)]
            if (digest(samples)!=self.timer or digest(samples[:3601])!=REPLAYS[game,60][3] or
                    seconds==1200 and proof["samples"]!=self.timer):
                raise ValueError("wrong Clio HUD clock or first-minute prefix")
        if seconds==1200:
            short=Grid(game,stage,60)
            if (self.state_sha!=short.state_sha or self.seed_sha!=short.seed_sha or
                    self.route["host_route"]!=short.route["host_route"] or
                    not self.tape.read_bytes().startswith(short.tape.read_bytes())):
                raise ValueError("the long drive does not start on the qualified grid")

    def clock(self,text,rows):
        result=race_clock(text,rows,self.first,self.last,self.addresses,self.timer,hz=self.hz)
        ends={f:r[1] for f,r in rows.items()}
        for entry in result["minutes"]:
            a=entry["first"]
            b=a+60*self.hz
            lengths=[ends[f+1]-ends[f] for f in range(a,b)]
            over=[n for n in lengths if n*self.hz>10**9]
            entry.update(intervals(ends,a,b),median_ms=median(lengths)/1e6,
                         over_budget_fields=len(over),over_budget_wall_ns=sum(over),
                         worst_ms=max(lengths)/1e6)
        return result

    def prepare(self,adb,root,out,base):
        """Only the disposable pilot tape is shared. Never replace a short-route checkpoint."""
        inputs=out/"rig-input.txt"
        inputs.write_bytes(self.tape.read_bytes())
        seed=root.parent/"qa/scale-race"/self.seed
        for path,name,sha in ((self.state,self.filename,self.state_sha),(seed,self.card,self.seed_sha),
                              (inputs,inputs.name,self.sha)):
            if file_hash(path)!=sha: raise ValueError("different grid input: "+name)
            dest=base+name
            if path!=inputs:
                previous=adb("shell",f"if test -e {dest}; then sha256sum {dest}; fi")
                if previous:
                    if previous.split()!=[sha,dest]: raise ValueError("conflicting staged grid input: "+name)
                    continue
            adb("push",path,dest,timeout=180)
            if adb("shell","sha256sum",dest).split()!=[sha,dest]:
                raise ValueError("unverified grid transfer: "+name)

    def controls(self,controls):
        """Retain the verified APK's graphics controls, replacing only the driving inputs."""
        mode,reference,live,base=controls
        def bind(m):
            return dict(m,route=self.route,inputs=dict(m["inputs"],initial_state_sha256=self.state_sha),
                        observed=dict(m["observed"],state=f"loaded frame {self.checkpoint}"))
        cmd=live["command"].copy()
        if self.game=="toca3":
            i=cmd.index("pad")
            del cmd[i-1:i+2]
        i=cmd.index("ordered")+2
        cmd[i:i]=["-e","tocaEndurance","1"]
        return mode,reference,dict(bind(live),command=cmd),(bind(base[0]),*base[1:])

    def passes(self,first,last):
        """The Clio journal counts cuts for every picture, including the lead-in."""
        if (first,last)!=(self.first,self.last): raise ValueError("different long-grid window")
        counts=[100]*((last-first)//100)
        if self.game=="toca3":
            expected=self.checkpoint
            for line in (self.folder/"fixed/host.log").read_text().splitlines():
                if line.startswith("[ring-field] "):
                    row=line.split()
                    field=int(row[1])
                    if field!=expected or field>=last: raise ValueError("misplaced Clio palette epoch")
                    expected+=1
                    if first<=field: counts[(field-first)//100]+=int(row[4])
            if expected!=last: raise ValueError("incomplete Clio palette epochs")
        return counts


def power(data,device,rows,first,last,hz,*,probe=False):
    """Anchor relative uptime to the render markers; uptime includes suspend, steady_clock does not."""
    expected=2 if probe else 40
    if ((first,hz) not in ((8700,50),(7700,60)) or last-first!=30*hz*expected or
            type(data.get("pid"))!=int or data["pid"]<=0 or len(data.get("power",()))!=expected):
        raise ValueError("incomplete half-minute samples or wrong grid")
    history=[]
    anchor=None
    previous=0
    for field,item in zip(range(first,last,30*hz),data["power"],strict=True):
        s=item["sample"]
        start,stop=float(s["begin_s"]),float(s["end_s"])
        if anchor is None: anchor=start
        skew=(start-anchor)-(rows[field][10]-rows[first][10])/1e9
        if (item["field"]!=field or item["pid"]!=data["pid"] or not isfinite(start+stop) or
                not previous<start<=stop<=start+2 or abs(skew)>2 or
                any(s.get(k)!=v for k,v in device.items()) or s.get("charging") not in ("2","3","4","5") or
                any(int(s.get(k) or 0)<=0 for k in ("battery_deci_c","rss_kib","available_kib","policy3_khz","policy7_khz"))):
            raise ValueError(f"{field}: missing, delayed or changed endurance sensor")
        history.append(dict(field=field,skew_s=skew,**s))
        previous=stop
    return history


def twenty(result):
    """Evaluate the uninterrupted measured interval, independent of cold/warm qualification."""
    timer=result["minute"]["timer"]
    sound=result["audio"]
    race=sound["race"]
    first,last,hz=timer["first"],timer["last"],timer["steps"]//1200
    if (result["phase"]!="endurance" or result["cell"]!=3 or result.get("worker") or
            (first,last,hz) not in ((8700,68700,50),(7700,79700,60)) or timer["steps"]!=last-first or
            race["wall_ns"]!=timer["wall_ns"] or len(sound["minutes"])!=20 or
            result["surface"]["calls"]!=(60700 if hz==50 else 72600)):
        raise ValueError("incomplete continuous race")
    checks=[]
    for i,(window,clock) in enumerate(zip(sound["minutes"],timer["minutes"],strict=True)):
        a=first+i*60*hz
        if (window["first"]!=a or window["end"]!=a+60*hz or window["wall_ns"]<=0 or
                clock["first"]!=a or clock["wall_ns"]!=window["wall_ns"] or
                window["frames"]!=2880000 or window["calls"]!=90000):
            raise ValueError("incomplete minute or SPU2 boundary")
        speed=6_000_000_000_000/window["wall_ns"]
        clean=(99<=speed<=101 and window["active"]==90000 and window["accepted"]==2880000 and
               window["read"]>0 and not any(window[k] for k in ("shorts","errors","xruns")))
        checks.append(dict(first=a,speed_pct=speed,drift_pct=clock["drift_pct"],xruns=window["xruns"],passed=clean))
    for key in ("wall_ns","frames","calls","active","accepted","shorts","errors","xruns","read"):
        if sum(w[key] for w in sound["minutes"])!=race[key]:
            raise ValueError("unaccounted SPU2 or wall interval")
    speed=120_000_000_000_000/race["wall_ns"]
    peak=max(result["profile"]["worst_ms"],result["minute"]["max_field_ms"],
             result["minute"]["max_present_gap_ms"],race["longest_gap_ms"])
    return dict(speed_pct=speed,drift_pct=timer["drift_pct"],peak_ms=peak,minutes=checks,
                passed=99.9<=speed<=100.1 and timer["drift_pct"]<=.1 and peak<=100 and
                       all(c["passed"] for c in checks))
