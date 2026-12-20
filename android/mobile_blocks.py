"""Identify the paced windows where time is lost on the private Android ports."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys
from run_pilot import HERE, REPOS, ROUTES
from screen_run import audio_window
from timing_report import report
from wait_report import summarize

def mobile_markers(lines, start, end):
    # Counts are sparse. A missing marker does not imply a batch count of zero.
    marks = [int(m[1]) for line in lines if (m:=re.search(
        r"^\[mobile32\] field=(\d+) batches=\d+", line))]
    return sum(start <= field < end for field in marks) if marks else None

def blocks(game, folder):
    route = ROUTES[game]
    first, last = route.get("moving", (route["start"],route["limit"]))
    text = (folder/"timing.log").read_text(encoding="utf-8-sig",errors="replace")
    lines = text.splitlines()
    report(lines,first,last)  # Reject mixed PIDs and unpaced intervals.
    waits_path = folder/"runtime-waits.txt"
    waits = waits_path.read_text(errors="replace").splitlines() if waits_path.exists() else []
    if any(line.startswith("[arch-summary]") for line in waits):
        raise ValueError("use frontend_summary.py for an instrumented VU probe")
    if (folder/"run.json").is_file():
        cmd = json.loads((folder/"run.json").read_text())["command"]
        flags = {cmd[n+1]:cmd[n+2] for n,k in enumerate(cmd) if k=="-e"}
        if flags.get("trace","0") != "0":
            raise ValueError("serialized trace cannot be used for pacing")
        if flags.get("native32")=="1" and mobile_markers(waits, first, last) is None:
            raise ValueError("no batch routing evidence for native32")
    for start in range(first,last,100):
        end = start+100
        cost = report(lines,start,end)
        try:
            w = summarize(waits,start,end)
        except ValueError as exc:
            if str(exc)!="no complete wait windows":
                raise
            w = {}
        yield dict(game=game,run=folder.name,first=start,end=end,
                   steps_s=cost["fields_per_s"],target=route["hz"],
                   wall_ms=cost["wall_ms"],p95_ms=cost["worst_block_p95_ms"],
                   main_cpu_ms=cost["main_cpu_ms"],render_cpu_ms=cost["render_cpu_ms"],
                   wait_fields=w.get("fields"),ring_ms=w.get("ring_ms"),
                   read_ms=w.get("download_wait_ms"),present_ms=w.get("present_wait_ms"),
                   mobile_markers=mobile_markers(waits,start,end),
                   vu_fallbacks=cost["vu1_interpreted"],xruns=audio_window(text,start,end))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs",nargs="+",help="game=run-YYYYMMDD-HHMMSS")
    results=[]
    for run in parser.parse_args().runs:
        game,_,name=run.partition("=")
        if game not in REPOS or not re.fullmatch(r"(?:run|screen)-[0-9]{8}-[0-9]{6}",name):
            parser.error("expected a known game and a local run ID")
        results.extend(blocks(game,HERE.parents[1]/REPOS[game]/"local/android"/name))
    writer=csv.DictWriter(sys.stdout,fieldnames=results[0].keys())
    writer.writeheader()
    writer.writerows(results)
