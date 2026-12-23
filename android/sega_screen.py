"""Reconcile the fixed-clock Sega matrix and the two physical Z24 windows from disk."""
import argparse
import json
from pathlib import Path
import re

from armsx2_run import control
from gs_series import receipt
from pilot_manifest import file_hash,observed
from rig_report import records,save_audit
from sega_audit import SEGA_FIXED,live,profile,writers
from sega_series import FIXED,ORDER,challenge_result,fixed,power,primary,read,split_receipt


def replay(path,ref,apk,*,legacy=False):
    log=(path/"gs-replay.txt").read_text()
    result=(path/"result.txt").read_text().splitlines()
    m=read(path)
    original=read(ref)
    expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
    cmd=["shell","am","instrument","-w","-e","gsReplay","verify"]
    if not legacy: cmd.extend(["-e","gsFirst",str(expected["first"]),"-e","segaEpoch","1700000000"])
    cmd.append("org.pipeknight.sega.pilot/org.pipeknight.mobile.Probe")
    driver=observed("",log)
    if (m["game"]!="sega" or m["apk"]!=apk or m["command"]!=cmd or m["reference"]!=ref.name or
            m["mode"]!="verify" or m["stream"]!=original["stream"] or m["scale"]!=1 or m["audio"] or
            m["surface"] is not None or driver!=m["observed"] or driver["driver"]!=original["observed"]["driver"] or
            not driver["native32"] or driver["present"] or driver["submit_worker"] or
            m["summary"]!=expected or receipt(log,"verify")!=expected or "[gs-time]" in log or "timing" in m or
            result.count("INSTRUMENTATION_CODE: 0")!=1 or
            result.count("INSTRUMENTATION_RESULT: result=GS replay complete")!=1):
        raise ValueError(f"{path.name}: mismatched Sega validation replay")
    split_receipt(path,expected["pictures"])


def reject(folder,state,order,report):
    log=folder/"live-0.log"
    text=log.read_text()
    name,=re.findall(r"^sega "+state["apk"]["fifo"]+r" (run-\d{8}-\d{6})$",text,re.M)
    root=folder.parent
    path=root/name
    m=read(path)
    cmd=m["command"]
    if (state["runs"] or state["profiles"] or state.get("complete") or
            {"condition","samples","sources","clock_challenge","controls","fifo_sha256"}&state.keys() or
            list(folder.glob("live-*.log"))!=[log] or any(folder.glob("*.condition")) or
            set(path.iterdir())!={path/"run.json"} or "after" in m or "INSTRUMENTATION_" in text or
            'check_operating_range(dict(manifest,after=manifest["before"]))' not in text or
            not text.rstrip().endswith("ValueError: TOCA operating range changed after conditioning") or
            m["game"]!="sega" or m["variant"]!="fifo" or m["apk"]!=state["apk"]["fifo"] or
            m["route_id"]!=SEGA_FIXED or m["before"]["thermal"]!="3" or
            any(cmd.count(k)!=1 or cmd[cmd.index(k)+1]!=v for k,v in
                (("segaFifo","3"),("clean","1"),("segaEpoch","1700000000"),("waits","0"),("fastUntil","9400")))):
        raise ValueError("not a pre-launch thermal rejection")
    report.update(accepted=False,failed=name,manifest=file_hash(path/"run.json"),log=file_hash(log),
                  completed={n:file_hash(root/n/"run.json") for n in order.values()},
                  throttled=[n for n in order.values() if any(read(root/n)[k]["thermal"]!="0" for k in ("before","after"))])
    save_audit(folder/"rejected-start-v1.json",report)
    return report


def audit(folder,*,reject_start=False):
    root=folder.parent
    state=json.loads((folder/"series.json").read_text())
    ref=root/state["original"]
    original,summary,_=control(ref)
    hashes={k:file_hash(root/f"sega-{k}.apk") for k in ("fifo","fifo-window","fifo-writes","fifo-cost")}
    if (hashes!=state["apk"] or original["game"]!="sega" or summary["first"]!=10800 or
            any(file_hash(ref/k)!=v for k,v in original["stream"].items()) or
            len(state["verify"])!=2 or len(state["writers"])!=2):
        raise ValueError("unmatched original control or missing replay")
    order={"legacy":state["legacy"]}
    replay(root/state["legacy"],ref,hashes["fifo-window"],legacy=True)
    master=primary(root/state["primary"],original,records(ref))
    sources=state.get("sources",{})
    if sources.keys()-set(FIXED): raise ValueError("unknown Sega input")
    report=dict(series=file_hash(folder/"series.json"),captures={},rtc_reads=len(master[0]["rtc_reads"]))
    tiles={}
    windows=[]
    for label,first,name in zip(FIXED,(10800,11020),state["verify"],strict=True):
        path=root/state[label]
        digest=file_hash(path/"run.json")
        if label in sources and digest!=sources[label]: raise ValueError("changed fixed-clock capture")
        if label not in sources: order[label]=path.name
        _,_,shots,packets=fixed(path,first,master,hashes["fifo-window"],root/state["primary"] if windows else None)
        tiles.update(shots)
        replay(root/name,path,hashes["fifo-window"])
        order[f"verify-{first}"]=name
        windows.append((label,first,path,shots,packets))
        report["captures"][label]=dict(manifest=digest,clocks=len(master[1]),cycles=master[1][11200][4],
                                        oracle=file_hash(path/"fifo-oracle.json"),stream=file_hash(path/"stream-audit.json"))
    for name,(label,first,path,shots,packets) in zip(state["writers"],windows,strict=True):
        marked=root/name
        replay(marked,path,hashes["fifo-writes"])
        order[f"writers-{first}"]=name
        writers(marked,shots,packets)
        report["captures"][label]["writers"]=file_hash(marked/"writer-audit.json")
    if reject_start: return reject(folder,state,order,report)
    if tuple(m for _,m in state["runs"])!=ORDER or not state.get("complete"):
        raise ValueError("missing or reordered live matrix")
    report["live"]=[]
    for i,(name,mode) in enumerate(state["runs"]):
        order[f"live-{i}"]=name
        info=live(root/name,master,tiles,mode,hashes["fifo"])
        if info["sha256"]!=state["fifo_sha256"]: raise ValueError("changed Z24 bytes or cycles")
        report["live"].append(file_hash(root/name/"fifo-audit.json"))
    if bool(master[0]["rtc_reads"])!=("clock_challenge" in state):
        raise ValueError("missing or extraneous clock sensitivity test")
    if "clock_challenge" in state:
        order["clock"]=state["clock_challenge"]["name"]
        if challenge_result(root/order["clock"],master,read(root/state["runs"][-1][0]))!=state["clock_challenge"]:
            raise ValueError("changed clock challenge")
    report["cost"]=[]
    for name,marked,(_,first,path,shots,packets) in zip(state["profiles"],state["writers"],windows,strict=True):
        order[f"cost-{first}"]=name
        replay(root/name,path,hashes["fifo-cost"])
        profile(root/name,root/marked,shots,packets)
        report["cost"].append(file_hash(root/name/"cost-audit.json"))
    if power(folder,state,order)!=state["controls"]: raise ValueError("different Sega operating conditions")
    save_audit(folder/"audit-v1.json",report)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--reject-start",action="store_true")
    args=parser.parse_args()
    print(audit(args.folder.resolve(),reject_start=args.reject_start))
