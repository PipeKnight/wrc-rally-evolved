"""Run fresh protected TOCA diagnostics serially, retaining a log for each stock restoration."""
import argparse
from contextlib import redirect_stderr,redirect_stdout
from datetime import datetime
import json
from pathlib import Path
import runpy
import subprocess
import sys
import traceback

from device_slot import phone
from toca_resources import before_conditioning,guard


# A qualified entry has its own lease and runner history, even though its
# APK is exactly the one from the promoted A/B. The minute runner independently
# reconstructs that comparison under the lease before touching the device.
ENTRIES={
    ("toca2","entrynormal"):("normal","toca-normal-20261223-080301",
                             "9bbdce7b0e8d4761566c4da991e10699619beeca5daa79065c9cbf50babc7380")
}


def builds():
    from sound_audit import GRID_APKS,SAMPLE_APKS,SERIAL,SPLIT_APKS
    import toca_origins
    import toca_affinity
    result={"samples":SAMPLE_APKS,"origins":toca_origins.APKS,"grid":GRID_APKS,"place":toca_affinity.APKS,
            "split":SPLIT_APKS,**SERIAL}
    for (game,task),(producer,_,_) in ENTRIES.items():
        result.setdefault(task,{})[game]=SERIAL[producer][game]
    return result


def prefix(game,variant):
    entry=ENTRIES.get((game,variant))
    if entry: return "entry-"+entry[0]
    return "place-v2" if variant=="place" else variant


def selection(root,game,variant):
    from pilot_manifest import file_hash
    entry=ENTRIES.get((game,variant))
    if not entry: return ["--"+variant]
    producer,source,sha=entry
    path=root/source/(producer+"-decision-v1.json")
    if file_hash(path)!=sha or json.loads(path.read_bytes()).get("promote") is not True:
        raise ValueError("unapproved serial entry source")
    return ["--serial-from",str(path.parent)]


def preflight(adb):
    from motegi_device import foreground
    from sound_audit import SAMPLE_APKS
    from verify_install import check
    foreground(adb)
    for game in SAMPLE_APKS: check(adb,game,False)
    # Only inspect this experiment's temporary directories. Other entries
    # in /data/local/tmp may not be readable by the shell user.
    if adb("shell",'''cd /data/local/tmp || exit 1
        for x in vuleaf.* vudispatch.*; do
            if test -e "$x"; then echo staging-present; fi
        done
        echo inspected''')!="inspected":
        raise RuntimeError("inspect earlier VU staging")
    competing=subprocess.check_output(["pwsh","-NoProfile","-Command",r'''
        Get-CimInstance Win32_Process -Filter "Name='adb.exe'" | ForEach-Object {
            if ($_.CommandLine -match '\bshell\b.*\b(input|instrument|start)\b') {
                "$($_.ProcessId) $($Matches[1])"
            }
        }'''],text=True,timeout=30)
    if competing.strip(): raise RuntimeError("concurrent ADB command: "+competing.strip())


def split_log(root,game,digest,retry):
    """Bind the entire interrupted worker history, including each pre-launch failure."""
    from pilot_manifest import file_hash
    from toca_split import HOST_RECEIPTS,screen_origin
    # First attempt: interrupted graphics check (DTM) or import failure
    # before the injected loss (World Tour). Later attempts all lost focus.
    initial,runner,focus={
        "toca2":("20261222-231331","b6d364f7a6445ed6ee978f0fa25d3b3e4a5e1a5e70913b8adf3cf975461913c8",
                 {"20261222-232217":"4208b91045515b27f141c74d90916b7353ee5cbbb58cdcc706fd3f1fe13be627",
                  "20261223-015426":"34af67ec5c17c1d7162d7a118c03a70e1ddcc59efdf35a8777ded1df1812bd3e"}),
        "toca3":("20261222-235705","6c7e5d2bc35c972448c13bd7fe7a93cdc10656ce0448a568422135ba19eac58a",
                 {"20261223-003033":"6e997af88e4b0c338116c6be3bf457ef96a2d85a56ff00ba02e434ca3274052c"})
    }[game]
    archive=root/"private-controls"/digest[:12]
    folders=[root/("toca-split-"+stamp) for stamp in (initial,*focus)]
    logs=[archive/f"split-{i+1}.log" for i in range(len(folders))]
    if (retry!=focus[next(reversed(focus))] or sorted(root.glob("toca-split-*"))!=folders or
            sorted(archive.glob("split-*.log"))!=logs or file_hash(archive/f"{game}-ordered.apk")!=digest or
            file_hash(logs[0])!=runner):
        raise ValueError("unreviewed split history or candidate")
    if game=="toca3":
        origin,screens=screen_origin(root,folders[0],game)
    elif ({p.name for p in folders[0].iterdir()}!={"series.json"} or
          file_hash(folders[0]/"series.json")!="135ee004360669b601f60c0fdb0e6c613172c271cb3d1408f563a61face20874"):
        raise ValueError("changed pre-launch split state")
    stock=file_hash(root/f"{game}-vk-arm64.apk")
    restored=f"{game} installed APK and original icon verified {stock}"
    for i,(folder,log) in enumerate(zip(folders,logs,strict=True)):
        series=folder/"series.json"
        state=json.loads(series.read_bytes())
        lines=log.read_text(errors="replace").splitlines()
        if (state["game"]!=game or state["apk"]!=digest or state["complete"] is not False or
                state["geometry"]!=HOST_RECEIPTS[game][1] or lines[:1]!=[str(folder)] or restored not in lines or
                (folder/"audit-v1.json").exists() or any(folder.glob("*-decision-*.json"))):
            raise ValueError("unmatched worker launch or restoration")
        if i==0: continue
        path,=folder.glob("rejected-*-v1.json")
        if path.name!="rejected-focus-v1.json" or file_hash(path)!=focus[folder.name.removeprefix("toca-split-")]:
            raise ValueError("different split rejection")
        proof=json.loads(path.read_bytes())
        if (proof["accepted"] is not False or proof["game"]!=game or proof["stock"]!=stock or
                proof["series"]!=file_hash(series) or proof["restoration"]!=file_hash(log) or
                proof["challenge"]!=file_hash(folder/"loss-v1.json") or
                game=="toca3" and (state["screen_origin"],state["screens"])!=(origin,screens) or
                proof["verified"]!={n:file_hash(root/n/"minute-v1.json") for n in state["runs"]}):
            raise ValueError("different split control or interruption")
        failed=root/(proof.get("worker") or proof["verify"])
        if any(file_hash(failed/n)!=h for n,h in proof["sources"].items()):
            raise ValueError("changed focus evidence")
    return archive/f"split-{len(logs)+1}.log"


def next_log(root,game,variant,retry):
    """A retry names one reviewed rejection. It never resumes a partial plan."""
    from pilot_manifest import file_hash
    digest=builds()[variant][game]
    if variant=="split": return split_log(root,game,digest,retry)
    archive=root/"private-controls"/digest[:12]
    selection(root,game,variant)
    prior=list(root.glob("toca-"+prefix(game,variant)+"-*"))
    logs=list(archive.glob(variant+"-*.log"))
    if retry is None:
        if logs or prior: raise RuntimeError("inspect the existing series before retrying "+game+":"+variant)
        return archive/(variant+"-1.log")
    if (len(prior)!=1 or logs!=[archive/(variant+"-1.log")] or
            any(prior[0].glob("*-decision-*.json")) or (prior[0]/"audit-v1.json").exists()):
        raise ValueError("expected exactly one interrupted series and restoration log")
    receipt,=prior[0].glob("rejected-*-v1.json")
    if file_hash(receipt)!=retry: raise ValueError("unreviewed rejection")
    proof=json.loads(receipt.read_bytes())
    series=prior[0]/"series.json"
    state=json.loads(series.read_bytes())
    # A host failure may leave the test build installed. In this case both
    # the failed runner and a later independent stock check must be intact.
    restoration=logs[0]
    if receipt.name=="rejected-memory-v1.json":
        if proof["runner"]!=file_hash(logs[0]): raise ValueError("different interrupted runner")
        restoration=prior[0]/"recovery-v1.log"
    if (proof["accepted"] is not False or state["complete"] is not False or
            proof["game"]!=game or state["game"]!=game or state["apk"]!=digest or
            proof["series"]!=file_hash(series) or proof["restoration"]!=file_hash(restoration) or
            proof["stock"]!=file_hash(root/f"{game}-vk-arm64.apk") or
            file_hash(archive/f"{game}-ordered.apk")!=digest):
        raise ValueError("different series, rejection, stock restoration or candidate")
    return archive/(variant+"-2.log")


def batch(args,journal):
    def record(task,event,**values):
        if journal:
            row=dict(time=datetime.now().astimezone().isoformat(),task=task,event=event,**values)
            print(json.dumps(row),file=journal,flush=True)
    reviewed=getattr(args,"reviewed",[])
    retries=dict(reviewed)
    if (len(retries)!=len(reviewed) or not retries.keys()<=set(args.tasks) or
            any(not sha for sha in retries.values()) or args.retry and reviewed):
        raise ValueError("one rejection per selected retry")
    failed=[]
    admit=before_conditioning if getattr(args,"wait_memory",False) else guard
    for task in args.tasks:
        retry=retries.get(task,args.retry)
        cmd=[sys.executable,"-B","-u",__file__,task,"--leased-task","--stage",str(args.stage),"--port",args.port,"--adb",args.adb]
        if retry: cmd+=["--retry",retry]
        try:
            record(task,"start",memory=admit(),retry=retry)
            code=subprocess.run(cmd).returncode
        except Exception as exc:
            record(task,"error",error=str(exc))
            raise
        record(task,"exit",code=code)
        if code: failed.append(task)
    if failed: raise RuntimeError(failed)


def run(args):
    # A previous task may have loaded a different revision of the challenge
    # validator. Keep a single interpreter per task, including its phone lease.
    if not args.leased_task:
        if len(set(args.tasks))!=len(args.tasks): raise ValueError("duplicate phone task")
        if args.retry is not None and (len(args.tasks)!=1 or not args.retry):
            raise ValueError("select a single reviewed retry")
        if getattr(args,"journal",None):
            with args.journal.open("x") as journal:
                return batch(args,journal)
        return batch(args,None)
    task,=args.tasks
    game,variant=task.split(":")
    with phone():
        guard()
        # A task may have waited hours. Load the runner and its archive tables
        # only after acquiring the slot, in the same process as the nested lease.
        from armsx2_run import connection
        from run_pilot import HERE,REPOS
        root=HERE.parents[1]/REPOS[game]/"local/android"
        log=next_log(root,game,variant,args.retry)
        preflight(connection(args))
        print("Starting",task,log,flush=True)
        with log.open("x",buffering=1) as stream,redirect_stdout(stream),redirect_stderr(stream):
            original=sys.argv
            try:
                sys.argv=[str(HERE/"toca_minute.py"),"--game",game,*selection(root,game,variant),"--stage",str(args.stage),
                          "--port",args.port,"--adb",args.adb]
                runpy.run_path(sys.argv[0],run_name="__main__")
            except Exception:
                traceback.print_exc()
                raise
            finally:
                sys.argv=original
    print(task,log.read_text(errors="replace")[-650:],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--leased-task",action="store_true",help=argparse.SUPPRESS)
    choices=None if "--leased-task" in sys.argv else [g+":"+v for v,group in builds().items() for g in group]
    p.add_argument("tasks",nargs="+",choices=choices)
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--retry",metavar="REJECTION_SHA256",help="Start one new plan after an audited rejection")
    p.add_argument("--reviewed",action="append",nargs=2,default=[],metavar=("TASK","REJECTION_SHA256"),
                   help="Bind a reviewed retry to a named task inside a batch")
    p.add_argument("--journal",type=Path,help="New JSONL file for batch memory, task starts and exit codes")
    p.add_argument("--wait-memory",action="store_true",help="Allow up to five minutes for memory recovery before starting each child")
    run(p.parse_args())
