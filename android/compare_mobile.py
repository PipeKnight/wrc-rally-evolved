"""Compare local Android probe windows. Use guest rate, never surface redraws."""
import argparse
import csv
from pathlib import Path
import sys
from run_pilot import HERE, REPOS, ROUTES, validate
from screen_run import audio_window
from timing_report import report
from wait_report import summarize

def row(game, folder):
    route=ROUTES[game]
    validate(route)
    a,b=route.get("moving",(route["start"],route["limit"]))
    data=(folder/"timing.log").read_text(encoding="utf-8-sig",errors="replace")
    profile=report(data.splitlines(),a,b)
    path=folder/"runtime-waits.txt"
    log=path.read_text(errors="replace") if path.exists() else ""
    if "[arch-summary]" in log:
        raise ValueError("use frontend_summary.py for an instrumented VU probe")
    waits=summarize(log.splitlines(),a,b) if path.exists() else {}
    budget=1000/route["hz"]
    return dict(game=game,run=folder.name,start=a,end=b,hz=route["hz"],
                steps_s=profile["fields_per_s"],budget_ms=round(budget,3),
                wall_ms=profile["wall_ms"],speedup_needed=round(profile["wall_ms"]/budget,2),
                main_cpu_ms=profile["main_cpu_ms"],render_cpu_ms=profile["render_cpu_ms"],
                worst_ms=profile["worst_ms"],wait_fields=waits.get("fields"),
                ring_ms=waits.get("ring_ms"),present_ms=waits.get("present_wait_ms"),
                download_ms=waits.get("download_wait_ms"),download_waits=waits.get("download_waits"),
                sample_count=profile["sampled_passes"],gpu_ms_per_sampled_pass=profile["gpu_sample_ms_per_pass"],
                audio_xruns=audio_window(data,a,b))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs",nargs="+",help="game=run-folder within local/android")
    args=parser.parse_args()
    rows=[]
    for spec in args.runs:
        game,_,name=spec.partition("=")
        if game not in REPOS or not name.startswith(("run-","screen-")) or "/" in name or "\\" in name:
            parser.error("Use game=run-YYYYMMDD-HHMMSS or game=screen-YYYYMMDD-HHMMSS")
        rows.append(row(game,HERE.parents[1]/REPOS[game]/"local/android"/name))
    writer=csv.DictWriter(sys.stdout,fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
