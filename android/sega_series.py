"""Verify both Sega Z24 oracles and run the live coalesce × adaptive submit screen."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from armsx2_run import connection,control
from gs_audit import verify
from gs_series import run,receipt
from joint_series import compact
from ordered_live import check_operating_range,condition,condition_policy
from ordered_series import cooled_series,settings
from pilot_manifest import file_hash
from rig_report import records,save_audit
from run_pilot import HERE,REPOS
from sega_audit import SEGA_FIXED,clock_reads,live,oracle,profile,route,writers
from verify_install import check


BASE="/sdcard/Android/data/org.pipeknight.sega.pilot/files/"
ORDER=(3,0,1,2,3)
FIXED=("primary","second")


def read(path):
    return json.loads((path/"run.json").read_text())


def power(folder,state,order):
    return cooled_series(folder,state,"sega",order)


def challenge_result(challenge,master,old):
    other,rows,pad,_=records(challenge)
    command=old["command"].copy()
    command[command.index("segaEpoch")+1]="1700000041"
    reads=clock_reads((challenge/"runtime-waits.txt").read_text(),1700000041)
    if (not reads or reads!=other["rtc_reads"] or pad!=master[2] or other["command"]!=command
            or list(rows)!=list(master[1]) or other["route"]!=dict(old["route"],rtc=1700000041)
            or any(other[k]!=old[k] for k in ("apk","observed","inputs"))):
        raise ValueError("unmatched clock sensitivity test")
    changed=[f for f in rows if rows[f][4]!=master[1][f][4]]
    return dict(name=challenge.name,first=changed[0] if changed else None,changed=len(changed),reads=reads)


def split_receipt(path,n):
    log=(path/"gs-replay.txt").read_text()
    tag=f"[sega-splits] transfers={n} splits={4*n} bytes={192*n} next={4*n} invalid=0"
    if [r for r in log.splitlines() if r.startswith("[sega-splits] ")]!=[tag]:
        raise ValueError(f"{path.name}: incomplete split and cursor coverage")
    print(tag,flush=True)


def primary(path,original,historical):
    master=records(path)
    if (master[0]["route"]!=dict(original["route"],rtc=1700000000) or master[2]!=historical[2]
            or master[0]["observed"]!=original["observed"] or
            master[0]["inputs"]["staged_archives_sha256"]!=original["inputs"]["staged_archives_sha256"]):
        raise ValueError("fixed Sega run changed the build, inputs or video setup")
    return master


def fixed(path,first,master,apk,companion):
    m,_,_=route(path,master)
    expected=receipt((path/"runtime-waits.txt").read_text(),"record")
    if m["apk"]!=apk or m["route_id"]!=SEGA_FIXED or expected["first"]!=first:
        raise ValueError("different fixed-clock producer or window")
    save_audit(path/"stream-audit.json",verify(path,z24_control=companion))
    shots,packets=oracle(path)
    if first==10800 and len({r["data"] for r in shots.values()})<2:
        raise ValueError("missing moving depth in primary control")
    return m,expected,shots,packets


def series(args):
    root=HERE.parents[1]/REPOS["sega"]/"local/android"
    ref=args.capture.resolve()
    original,summary,_=control(ref)
    if original["game"]!="sega" or summary["first"]!=10800 or ref.parent!=root:
        raise ValueError("use the original 10800 Sega capture")
    historical=records(ref)
    apks={k:root/f"sega-{k}.apk" for k in ("fifo","fifo-window","fifo-writes","fifo-cost")}
    hashes={k:file_hash(v) for k,v in apks.items()}
    if hashes!={"fifo":args.archive,"fifo-window":args.window,"fifo-writes":args.writes,"fifo-cost":args.cost}:
        raise ValueError("unexpected private Sega APK")
    out=root/time.strftime("fifo-screen-%Y%m%d-%H%M%S")
    out.mkdir()
    state=dict(original=ref.name,apk=hashes,verify=[],writers=[],runs=[],profiles=[],
               condition=condition_policy(cool_retry=True),samples={},sources={})
    print(out,state,flush=True)
    def save():
        (out/"series.json").write_text(json.dumps(state,indent=2)+"\n")
    save()
    adb=connection(args)
    def install(name):
        if "Success" not in adb("install","-r",apks[name]): raise ValueError("Sega installation failed")
    manifests=[]
    def prepare(tag):
        digest=condition(adb,out/(tag+".condition"),state["condition"]["ready_deci_c"])
        state["samples"][tag]=dict(sensor=digest)
        save()
        return digest
    def completed(tag,path):
        state["samples"][tag].update(name=path.name,manifest=file_hash(path/"run.json"))
        save()
        m=read(path)
        check_operating_range(m)
        manifests.append(m)
        settings(manifests)
    def replay(name,tag,path,expected):
        trial,_=run(adb,root,"sega",apks[name],path,"verify",expected,preflight=prepare(tag))
        completed(tag,trial)
        split_receipt(trial,expected["pictures"])
        return trial
    def race(name,tag,*options,epoch=1700000000):
        cmd=[sys.executable,"-B","-u",HERE/"run_pilot.py","sega","--stage",args.stage,"--adb",args.adb,
             "--port",args.port,"--rig","--worker","--native32","--fast-until","9400","--sega-epoch",str(epoch),*options]
        prepare(tag)
        result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace")
        (out/f"{tag}.log").write_text(result.stdout)
        if result.returncode: print(result.stdout[-2000:],flush=True)
        result.check_returncode()
        folder,=re.findall(r"^sega "+hashes[name]+r" (run-\d{8}-\d{6})$",result.stdout,re.M)
        completed(tag,root/folder)
        return root/folder
    try:
        install("fifo-window")
        # Retain the original Stage 2 stream as an independent split test.
        for name,digest in original["stream"].items():
            if file_hash(ref/name)!=digest or adb("shell","sha256sum",BASE+name).split()[0]!=digest:
                raise ValueError("changed original Sega stream")
        legacy=replay("fifo-window","legacy",ref,summary)
        state["legacy"]=legacy.name
        save()
        controls=[]
        tiles={}
        for label,first,existing in (("primary",10800,args.primary),("second",11020,args.second)):
            path=existing.resolve() if existing else race("fifo-window",label,"--gs-capture","--gs-first",str(first))
            if path.parent!=root: raise ValueError("wrong capture folder")
            state[label]=path.name
            if existing: state["sources"][label]=file_hash(path/"run.json")
            save()
            if not existing: compact(path)
            if label=="primary": master=primary(path,original,historical)
            live_meta,expected,shots,packets=fixed(path,first,master,args.window,controls[0][0] if controls else None)
            where=BASE+f"sega-fixed-{first}/"
            for name,digest in live_meta["stream"].items():
                if adb("shell","sha256sum",where+name).split()[0]!=digest: raise ValueError("changed device capture")
            tiles.update(shots)
            controls.append((path,where,expected,shots,packets))
            verify_path=replay("fifo-window",f"verify-{first}",path,expected)
            state["verify"].append(verify_path.name)
            save()
        install("fifo-writes")
        for path,where,expected,shots,packets in controls:
            marked=replay("fifo-writes",f"writers-{expected['first']}",path,expected)
            name="sega-writes.bin"
            adb("pull",where+name,marked/name)
            if adb("shell","sha256sum",where+name).split()[0]!=file_hash(marked/name):
                raise ValueError("incomplete GPU evidence")
            state["writers"].append(marked.name)
            save()
            writers(marked,shots,packets)
        install("fifo")
        matched=None
        trials=[]
        for i,mode in enumerate(ORDER):
            path=race("fifo",f"live-{i}","--clean","--sega-fifo",str(mode))
            state["runs"].append([path.name,mode])
            save()
            info=live(path,master,tiles,mode,args.archive)
            if matched is None: matched=info["sha256"]
            if info["sha256"]!=matched: raise ValueError("different 48-byte replies or guest clocks")
            trials.append(json.loads((path/"run.json").read_text()))
        state.update(controls=settings(trials),fifo_sha256=matched)
        save()
        if master[0]["rtc_reads"]:
            # Same executable and switches as the final control; change only
            # the clock. This is diagnostic work outside the timing series.
            challenge=race("fifo","clock","--clean","--sega-fifo","3",epoch=1700000041)
            state["clock_challenge"]=challenge_result(challenge,master,trials[-1])
            save()
        install("fifo-cost")
        for marked,(path,where,expected,shots,packets) in zip(state["writers"],controls,strict=True):
            timed=replay("fifo-cost",f"cost-{expected['first']}",path,expected)
            name="sega-cost.bin"
            adb("pull",where+name,timed/name)
            if adb("shell","sha256sum",where+name).split()[0]!=file_hash(timed/name):
                raise ValueError("incomplete GPU intervals")
            state["profiles"].append(timed.name)
            save()
            profile(timed,root/marked,shots,packets)
        state["complete"]=True
        save()
        print(out,"completed",flush=True)
    finally:
        check(adb,"sega",True)
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("--primary",type=Path)
    parser.add_argument("--second",type=Path)
    parser.add_argument("--archive",required=True)
    parser.add_argument("--window",required=True)
    parser.add_argument("--writes",required=True)
    parser.add_argument("--cost",default="f85dc78dc7d78a20be72d88dde186f12cdc24212021cc295d91ee950af2b3017")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    from device_slot import phone
    args=parser.parse_args()
    with phone(): folder=series(args)
    from sega_screen import audit
    print(audit(folder))
