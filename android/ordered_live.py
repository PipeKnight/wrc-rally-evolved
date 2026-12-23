"""Replay a fixed phone-authored TOCA recording using one ordered-probe APK."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

from armsx2_run import connection
from android_rgb import ordered_report
from gs_series import CLUT_CONTROL, COLUMN_CONTROL, DTM_CONTROL, MATCHED_CONTROL, device_suite, matched_suite, PREFIX_CONTROL, SWEEP_CONTROL, TILE_CONTROL, TOUR_CONTROL, WORLD_CONTROL
from gs_series import INSET_CONTROL, LANE_CONTROL, inset_population, lane_population, ordered_receipt, palette_coverage, receipt, sweep_population
from gs_series import FEEDBACK_INSET, FEEDBACK_JOIN, FEEDBACK_PREFIX, FEEDBACK_TRIALS, OVERLAY_CONTROL, TOCA3_TRIALS, TOUR_JOIN, TOUR_MODES, TOUR_RING, overlay_population
from gs_series import DUAL_CONTROL,RAW_CONTROL,dual_population,raw_population
from ordered_series import BASELINES, ORDER, differences, driver_info, driver_suite, increment_arms, screen_conditions, settings
from pilot_manifest import file_hash
from rig_report import SPEED_POLICY, records, same_route, paired_noise, speed_gate, validate_runs, world_tour_passes
from run_pilot import HERE, REPOS
from timing_report import report as timing_report
from verify_install import check


METRICS=("wall_ms","p95_ms","p99_ms","worst100_ms","poll_to_next_buffer_p95_ms")
ROUTES={"toca2":(8000,8700,9700,50),"toca3":(5100,5400,6400,60)}
CEILINGS=(2592000,2227200)
MAX_START_DECI_C=380
# The battery reading rose by 0.3 C between the final sample and the
# pre-launch snapshot in 134941. Leave this margin before starting Python.
READY_DECI_C=MAX_START_DECI_C-3
PREFIX_COVERAGE={
    "original":dict(batches=0,prims=0,sprites=0),
    "turn":dict(batches=47,prims=375024,sprites=574),
    "route":dict(batches=64,prims=510741,sprites=778),
}
FEEDBACK_COVERAGE={
    "original":dict(batches=104,prims=29772,t8h=104,ct32=0),
    "turn":dict(batches=165,prims=386415,t8h=104,ct32=61),
    "route":dict(batches=1992,prims=931544,t8h=1700,ct32=292),
}
FEEDBACK_PRESENTS="57d10425b0ad9831bc4d957fe70fb8160566960c253d3da69ef28021fd103d84"
FEEDBACK_UPLOADS={
    "original":(19641,34601,88401520,1383803,12571),
    "turn":(15348,26536,73823616,1156016,9568),
    "route":(358891,602555,1513018080,23684518,246768),
}
TOUR_COVERAGE={
    5480:dict(prefix=dict(batches=104,prims=354658,sprites=1352),tour=dict(batches=120,prims=374083)),
    6100:dict(prefix=dict(batches=50,prims=4579,sprites=629),tour=dict(batches=724,prims=991119)),
    "steering":dict(prefix=dict(batches=700,prims=137005,sprites=8602),tour=dict(batches=6613,prims=10502707)),
}
TOUR_PRESENTS={15:"110a96002778c4945e3ccba1206b3243657392a36ec9c83d1e9eac5534772bb0",
               47:"8281ffc8a3f244dd06ee861bd77ceb17683a73f331a8e4b061b3877c9e6cf8d3"}


def clut_population(first):
    loads={5480:227539,6100:269300,"steering":3452879}[first]
    return dict(width=1,loads=loads,groups=loads,fallback=0)


def column_population(first):
    batches,double={5480:(104,0),6100:(104,85),"steering":(1300,485)}[first]
    return dict(batches=batches,prims=16*(batches+double),double=double)


def tour_ring(ordered,first):
    """Freeze the cuts and work from the independent 15/36 runs on each tape."""
    loads,commands,cuts,blocks,epoch={
        5480:(227539,3843,69,[24,45]+[0]*8,"9c41712bad34254c4baad2a49709a521402131340bb7a24da3876cc62c7c5494"),
        6100:(269300,5507,104,[0]*6+[4,100,0,0],"43b18c9ed7a69c0204bb6a09d7ab2ebc4cf0512d4cd5ac57235662004228347a"),
        "steering":(3452879,58423,1039,[100]*6+[27,56,56,0],"82563d7cf811e28906466bd494ccb5b9658fa460b72de0a07a265653ddf8dbaf"),
    }[first]
    expected=dict(loads=loads,commands=commands,cuts=cuts,deferred=cuts)
    expected.update({f"f{5400+100*i}":n for i,n in enumerate(blocks)})
    if ordered.get("ring")!=expected or ordered.get("epochs",{}).get("sha256")!=epoch:
        raise ValueError("different TourRing cuts, CLUT loads or draw/decode work")


def tour_steering(ordered,counts):
    """The steering tape diverges from the straight PGS1 input at latch 5201."""
    mode=ordered["counters"]["mode"]
    if mode in TOUR_RING: tour_ring(ordered,"steering")
    digest=hashlib.sha256(json.dumps(counts,separators=(",",":")).encode()).hexdigest()
    if (mode not in (15,*WORLD_CONTROL) or digest!=TOUR_PRESENTS[47 if mode in TOUR_MODES else 15] or
            mode in TOUR_JOIN and ordered["upload"]["joined"]!=257698 or
            ordered.get("epochs",{}).get("sha256")!="82563d7cf811e28906466bd494ccb5b9658fa460b72de0a07a265653ddf8dbaf" or
            mode in CLUT_CONTROL and ordered["palette"]!=clut_population("steering") or
            mode in COLUMN_CONTROL and ordered["columns"]!=column_population("steering") or
            mode==52 and ordered["lanes"]!=lane_population("toca3") or
            mode==54 and ordered["inset"]!=inset_population("toca3") or
            mode==56 and ordered["overlay"]!=overlay_population("toca3") or
            mode in TOUR_MODES and any(ordered[k]!=v for k,v in TOUR_COVERAGE["steering"].items())):
        raise ValueError("unexpected World Tour steering, decode work or per-picture substitution")


def sweep_steering(ordered,counts):
    digest=hashlib.sha256(json.dumps(counts,separators=(",",":")).encode()).hexdigest()
    if (digest!="f6cfb0aea85b80caaa23e0571c4ac4e941786b87dee7edb7cfd4d44bea2e55e8" or
            ordered["counters"]["mode"] in SWEEP_CONTROL and ordered["sweep"]!=sweep_population(1700) or
            ordered["counters"]["mode"]==51 and ordered["lanes"]!=lane_population("toca2") or
            ordered["counters"]["mode"]==53 and ordered["inset"]!=inset_population("toca2") or
            ordered["counters"]["mode"]==55 and ordered["overlay"]!=overlay_population("toca2") or
            ordered["counters"]["mode"] in RAW_CONTROL and ordered["raw"]!=raw_population("toca2") or
            ordered["counters"]["mode"] in DUAL_CONTROL and ordered["dual"]!=dual_population("toca2")):
        raise ValueError("different Hockenheim coverage or page sweep population")


def feedback_coverage(ordered,window,counts=None):
    mode=ordered["counters"]["mode"]
    commands,records,pixels,squares,joins=FEEDBACK_UPLOADS[window]
    uploads=dict(commands=commands,records=records,pixels=pixels,squares=squares,linear=0,
                 joined=joins if mode in FEEDBACK_JOIN else 0,wraps=0)
    if (mode not in (43,*FEEDBACK_TRIALS) or ordered.get("feedback")!=FEEDBACK_COVERAGE[window] or
            ordered.get("upload")!=uploads or
            mode in FEEDBACK_INSET and ordered.get("inset")!=inset_population(
                {"original":8700,"turn":9350,"route":"toca2"}[window]) or
            mode in FEEDBACK_PREFIX and ordered.get("prefix")!=PREFIX_COVERAGE[window]):
        raise ValueError("different Hockenheim feedback or prefix population")
    if window=="route":
        digest=hashlib.sha256(json.dumps(counts,separators=(",",":")).encode()).hexdigest()
        if digest!=FEEDBACK_PRESENTS: raise ValueError("different per-picture feedback counts")


def condition_policy(*,cool_retry=False):
    # The DTM Inset control lost both CPU ceilings at 37.5 C. Reserve
    # headroom before every process in a retry, with the same hard limit.
    return dict(ceilings=list(CEILINGS),max_start_deci_c=MAX_START_DECI_C,
                ready_deci_c=362 if cool_retry else READY_DECI_C)


def condition_limits(policy):
    """Replay the recorded gate. Older sound and Motegi trials had implicit limits."""
    if policy==condition_policy(): return READY_DECI_C,MAX_START_DECI_C
    if policy==condition_policy(cool_retry=True): return 362,MAX_START_DECI_C
    legacy=dict(ceilings=list(CEILINGS),max_start_deci_c=362)
    if policy is None or policy==legacy: return 362,362
    if policy==dict(legacy,ready_deci_c=359): return 359,362
    raise ValueError("unexpected conditioning policy")


def check_sensor(path,ready=READY_DECI_C):
    """Old queued runners used the three-column format through the 19:28 live series."""
    stamp=re.search(r"-(\d{8}-\d{6})$",path.parent.name)
    legacy=stamp and stamp[1]<="20261221-192812"
    check_condition(path.read_text(),ready,require_status=not legacy)


def check_condition(text,ready=READY_DECI_C,*,require_status=False):
    """Keep the first qualifying sequence, including all preceding observations."""
    if ready not in (READY_DECI_C,359,362): raise ValueError("unexpected conditioning threshold")
    streak=0
    rows=text.splitlines()
    if not 3<=len(rows)<=91: raise ValueError("invalid conditioning interval")
    # Historical journals have three columns. Never infer a missing status
    # within a new journal, even if both CPU ceilings have recovered.
    width=len(rows[0].split())
    if width!=4 and (require_status or width!=3): raise ValueError("missing thermal status")
    for i,line in enumerate(rows,1):
        columns=line.split()
        if len(columns)!=width: raise ValueError("mixed thermal journals")
        middle,prime,temp,status=map(int,columns if width==4 else columns+["0"])
        if min(middle,prime,temp)<=0 or status not in range(7): raise ValueError("missing phone sensor")
        streak=streak+1 if (middle,prime)==CEILINGS and temp<=ready and status==0 else 0
        if streak==3 and i!=len(rows): raise ValueError("extra conditioning samples")
    if streak!=3: raise ValueError("phone did not return to the TOCA operating range")


def condition(adb,path,ready=READY_DECI_C):
    # Measure only between processes. Never discard or repeat a started trial.
    text=adb("shell",f"""
        cpu=/sys/devices/system/cpu/cpufreq
        n=0
        for i in $(seq 1 91); do
            a=$(cat "$cpu/policy3/scaling_max_freq") || exit 1
            b=$(cat "$cpu/policy7/scaling_max_freq") || exit 1
            t=$(dumpsys battery | awk '/temperature:/ {{ print $2 }}')
            status=$(dumpsys thermalservice | awk '/Thermal Status:/ {{ print $NF }}')
            echo "$a $b $t $status"
            if [ "$a $b $status" = "{CEILINGS[0]} {CEILINGS[1]} 0" ] && [ "$t" -le {ready} ]; then
                n=$((n+1))
            else n=0; fi
            if [ "$n" = 3 ]; then break; fi
            sleep 3
        done
    """)
    path.write_text(text+"\n")
    check_condition(text,ready,require_status=True)
    return file_hash(path)


def check_operating_range(m,maximum=MAX_START_DECI_C):
    if (not 0<int(m["before"]["battery_deci_c"])<=maximum or
            any(tuple(int(m[q][k]) for k in ("policy3_max_khz","policy7_max_khz"))!=CEILINGS
                or m[q]["thermal"]!="0" or m[q]["low_power"]!="0" for q in ("before","after"))):
        raise ValueError("TOCA operating range changed after conditioning")


def evaluate(aa,ab,game="toca2"):
    hz=ROUTES[game][-1]
    noise={k:paired_noise([m[k] for m in aa],k=="wall_ms") for k in METRICS}
    if noise["wall_ms"]>=5: raise ValueError("unstable live control")
    savings=differences([m["wall_ms"] for m in ab])
    a,b=[{k:median(m[k] for m,i in zip(ab,ORDER,strict=True) if i==arm) for k in METRICS} for arm in (0,1)]
    regressions=[k for k in METRICS[1:] if b[k]-a[k]>noise[k]]
    speed=speed_gate(hz,a["wall_ms"],b["wall_ms"],savings,noise["wall_ms"],regressions)
    return dict(control=a,candidate=b,savings=savings,median_savings=median(savings),noise=noise,
                regressions=regressions,remaining_ms=b["wall_ms"]-1000/hz,speed=speed,timing_pass=speed["timing_pass"])


def verify_gate(root,folder,digest,mode,game="toca2",*,road_marking=False,turn=False):
    series=json.loads((folder/"series.json").read_text())
    if series["apk"]!=digest or folder.resolve().parent!=root.resolve():
        raise ValueError("use a headless series from this build")
    ref=root/series["reference"]
    record=json.loads((ref/"run.json").read_text())
    expected=receipt((ref/"runtime-waits.txt").read_text(errors="replace"),"record")
    first=(5480 if road_marking else 6100) if game=="toca3" else 8700
    if turn:
        from pilot_gs import DTM_TURN,window
        if game!="toca2" or road_marking or window(record)!=(DTM_TURN,DTM_TURN+100):
            raise ValueError("wrong DTM turn producer")
        first=DTM_TURN
    if (record["game"]!=game or (expected["from"],expected["first"],expected["end"],expected["pictures"])
            !=(first-4,first,first+100,104)):
        raise ValueError("wrong GS driver verification window")
    checked={}
    suffix="-ordered-trace.apk" if series.get("timeline") else "-ordered.apk"
    apk=root/"private-controls"/digest[:12]/(game+suffix)
    if file_hash(apk)!=digest: raise ValueError("unverified renderer archive")
    suite,rgb_driver=driver_info(apk)
    if rgb_driver and ("condition" not in series or "micro_power" not in series):
        raise ValueError("missing RGB screen conditions")
    screen_conditions(folder,series,[json.loads((root/name/"run.json").read_text()) for name,_,_ in series["runs"]])
    micro_modes=list(map(int,series.get("micro",{})))
    if "rgb" in series and set(series["rgb"])!={str(i) for i in micro_modes if i not in (0,4)}:
        raise ValueError("unmatched RGB verification arms")
    if increment_arms(micro_modes[2:]) is not None:
        if mode not in micro_modes[2:] or micro_modes[:2]!=[0,4]:
            raise ValueError("unmatched incremental controls")
        # The baseline also needs the complete gate on this suite. Keep
        # the original promotion comparisons bound to their own archives.
        mode=micro_modes[-1]
    arms=(0,4,15,36) if mode==36 else (0,4,mode)
    if mode in MATCHED_CONTROL:
        from sound_audit import common_micro,present_screen
        foreground=(series.get("verify_only") and not series.get("paired") and
                    not series.get("dispatch_clock") and present_screen(game,digest,suite,micro_modes[2:]))
        if (not matched_suite(mode,suite) and not foreground or (mode in TOCA3_TRIALS)!=(game=="toca3")
                or game=="toca3" and not record.get("joint_vu")):
            raise ValueError("wrong TOCA producer or driver suite")
        arms=(0,4,MATCHED_CONTROL[mode],mode)
        if micro_modes!=list(arms): raise ValueError("unmatched micro suite")
    for i in arms:
        test,=[name for name,kind,m in series["runs"] if kind=="verify" and m==i]
        log=(root/test/"gs-replay.txt").read_text(errors="replace")
        meta=json.loads((root/test/"run.json").read_text())
        micro=(folder/f"micro-{i}.txt").read_text()
        if ordered_report(apk,log,first,i)!=series.get("rgb",{}).get(str(i)):
            raise ValueError("different CT32 acceptance receipt")
        if suite or (folder/f"result-{i}.txt").exists():
            lines=(folder/f"result-{i}.txt").read_text().splitlines()
            if (lines.count("INSTRUMENTATION_CODE: 0")!=1 or
                    lines.count("INSTRUMENTATION_RESULT: result=GS replay complete")!=1):
                raise ValueError(f"unverified instrumentation result for micro-{i}")
        if (meta["apk"]!=digest or meta["reference"]!=ref.name or meta["game"]!=game or
                meta["stream"]!=record["stream"] or meta["observed"]["driver"]!=record["observed"]["driver"] or
                meta["ordered"]!=ordered_receipt(log,i) or receipt(log,"verify")!=expected or
                ("column_rgb" in series["micro"][str(i)])!=rgb_driver or
                series["micro"][str(i)]!=ordered_receipt(micro,i,suite=suite) or "[micro-error]" in micro or
                "[micro] cases=43 comparisons=4 words=1048576 invalid=0" not in micro):
            raise ValueError("missing driver or TOCA verification")
        checked[i]=meta["ordered"]
    if mode in MATCHED_CONTROL:
        palette_coverage(checked)
        if mode in LANE_CONTROL:
            if turn or checked[mode]["lanes"]!=lane_population(first):
                raise ValueError("different CT16 lane replay")
        if mode in INSET_CONTROL:
            if turn or checked[mode]["inset"]!=inset_population(first):
                raise ValueError("different CT32/Z16S replay")
        if mode in OVERLAY_CONTROL:
            if turn or checked[mode]["overlay"]!=overlay_population(first):
                raise ValueError("different T8H overlay replay")
        if mode in RAW_CONTROL:
            if first!=8700 or checked[mode]["raw"]!=raw_population(first):
                raise ValueError("different raw CT32 replay")
        if mode in DUAL_CONTROL:
            if first!=8700 or checked[mode]["dual"]!=dual_population(first):
                raise ValueError("different dual T8 replay")
        if foreground:
            tests={i:series["micro"][str(i)] for i in arms}
            palette_coverage(common_micro(game,digest,suite,tests))
        elif mode in DTM_CONTROL or mode in WORLD_CONTROL or mode in FEEDBACK_TRIALS:
            palette_coverage({i:series["micro"][str(i)] for i in arms})
        if mode in FEEDBACK_TRIALS:
            for i in (43,mode): feedback_coverage(checked[i],"turn" if turn else "original")
        if mode in SWEEP_CONTROL:
            if first!=8700 or checked[mode]["sweep"]!=sweep_population(104):
                raise ValueError("different DTM sweep population")
        if mode in WORLD_CONTROL:
            if mode in TOUR_RING: tour_ring(checked[mode],first)
            if mode in TOUR_JOIN and checked[mode]["upload"]["joined"]!={5480:19673,6100:29841}[first]:
                raise ValueError("different World Tour upload population")
            if mode in TOUR_MODES and any(checked[mode][k]!=v for k,v in TOUR_COVERAGE[first].items()):
                raise ValueError("wrong World Tour capture population")
            if mode in CLUT_CONTROL and checked[mode]["palette"]!=clut_population(first):
                raise ValueError("wrong World Tour CLUT population")
            if mode in COLUMN_CONTROL and checked[mode]["columns"]!=column_population(first):
                raise ValueError("wrong World Tour column population")
        if mode in PREFIX_CONTROL and checked[mode]["prefix"]!=PREFIX_COVERAGE["turn" if turn else "original"]:
            raise ValueError("unexpected mixed sprite and triangle coverage")
        if mode in TOCA3_TRIALS and checked[mode].get("epochs",{}).get("first")!=expected["from"]:
            raise ValueError("no per-field World Tour control")
    if mode==36:
        palette_coverage(checked)
        if (not record.get("joint_vu") or not checked[mode]["ring"]["deferred"] or
                checked[mode].get("epochs",{}).get("first")!=expected["from"]):
            raise ValueError("ring split was not exercised on this corrected capture")
    if mode!=2 and checked[mode]["counters"]["accepted"]!=checked[4]["counters"]["forced"]:
        raise ValueError("forced fallback coverage differs")
    return record


def steering_reference(path,game,record):
    base=records(path)
    m,rows,polls,_=base
    checkpoint,start,end,hz=ROUTES[game]
    route=m["route"]
    if (m["game"]!=game or m["variant"]!="rig" or "recording_sha256" in m
            or (route["start"],route["limit"],route["hz"])!=(start,end,hz)
            or m["observed"]["state"]!=f"loaded frame {checkpoint}"
            or m["inputs"]["initial_state_sha256"]!=record["inputs"]["initial_state_sha256"]
            or m.get("joint_vu",False)!=record.get("joint_vu",False)
            or m["observed"]["driver"]!=record["observed"]["driver"]
            or list(rows)!=list(range(checkpoint+1,end+1)) or len(polls)!=end-start
            or "rig-input.txt" not in route):
        raise ValueError("expected the fixed steering replay from the verified checkpoint")
    if game=="toca3":
        from osc_route import inspect
        route_check=json.loads((path/"road-audit.json").read_text())
        author=path.parent/route_check["matched_recording"]
        if not inspect(path,author)["moving_on_track"]:
            raise ValueError("steering route did not stay on track")
    return base


def verify_reference(path,run,reference,base,images=False):
    m,fields,polls,metrics=run
    if m["surface"]=="ImageReader" and (
            "acquisition_error" in metrics or metrics["poll_to_next_buffer_samples"]!=len(polls)):
        raise ValueError(f"{path.name}: incomplete presentation FIFO")
    # The historical recording necessarily used a different executable.
    original=base[0]
    historic=dict(original,apk=m["apk"],inputs=dict(original["inputs"],libpilot_sha256=m["inputs"]["libpilot_sha256"]))
    same_route(path.name,(historic,*base[1:]),run)
    if (fields.keys()!=base[1].keys() or any(v[4]!=base[1][k][4] or v[6:10]!=base[1][k][6:10]
            for k,v in fields.items())):
        raise ValueError("lead-in or steering diverged")
    def wire(p):
        return [(s.split()[0],s.split()[2]) for s in (p/"rig-polls.txt").read_text().splitlines()]
    if wire(path)!=wire(reference): raise ValueError("wire mismatch including lead-in")
    if m["game"]=="toca3":
        _,start,end,_=ROUTES["toca3"]
        def passes(p):
            log=(p/"timing.log").read_text().splitlines()
            shots=[int(f.stem.split("-")[1]) for f in p.glob("test-*.png")]
            return [timing_report(log,f,f+100)["compute_passes"]-sum(f<shot<=f+100 for shot in shots)
                    for f in range(start,end,100)]
        if world_tour_passes(m,passes(path))!=passes(reference):
            raise ValueError("World Tour GPU pass counts differ after accounting for PNG readbacks")
    if images:
        from android_rgb import compare_pngs
        checkpoint,_,end,_=ROUTES[m["game"]]
        names={f"test-{n}.png" for n in [*range(checkpoint+50,end,50),end-1]}
        if any({f.name for f in p.glob("test-*.png")}!=names for p in (reference,path)):
            raise ValueError("incomplete diagnostic pictures")
        compare_pngs(reference,path,names,(511,447 if m["game"]=="toca3" else 511))


def live_screen(root,screen,digest,mode,game,baseline,road=None,turn=None):
    from sound_audit import FOREGROUND
    if digest in FOREGROUND:
        raise ValueError("the foreground probe cannot qualify a steering speed comparison")
    if mode in TILE_CONTROL:
        apk=root/"private-controls"/digest[:12]/(game+"-ordered.apk")
        if driver_suite(apk)!=device_suite(mode):
            raise ValueError("an obsolete or serial tile suite cannot qualify steering")
    if mode==36 and (baseline!=15 or game!="toca3"):
        raise ValueError("compare ring submissions to corrected World Tour mode 15")
    if mode in (34,35) and baseline!=26: raise ValueError("use mode 26 for palette timing")
    if (mode in MATCHED_CONTROL or baseline in (34,43,47)) and MATCHED_CONTROL.get(mode)!=baseline:
        raise ValueError("unmatched TOCA baseline")
    if (mode in PREFIX_CONTROL or mode in FEEDBACK_TRIALS)!=(turn is not None):
        raise ValueError("use both Hockenheim gates for turn experiments")
    record=verify_gate(root,screen,digest,mode,game)
    if not baseline:
        if road is not None: raise ValueError("road screen is for incremental World Tour comparisons")
        return record
    if baseline not in BASELINES or mode==baseline: raise ValueError("use a verified baseline and a distinct candidate")
    verify_gate(root,screen,digest,baseline,game)
    if turn:
        from dtm_turn import ORIGINAL,source
        from gs_screen_audit import audit
        primary=audit(screen)
        paired=audit(turn)
        if (primary["stream"]!=ORIGINAL.name or primary["sequence"] or primary["apk"]!=digest or
                paired["apk"]!=digest or not paired.get("improved") or
                any(v["modes"]!=[0,4,baseline,mode] for v in (primary,paired))):
            raise ValueError("need exact original and improved paired turn screens")
        source(root/paired["stream"])
    if game=="toca3":
        if not road: raise ValueError("also verify the road marking on this APK")
        for i in (baseline,mode):
            early=verify_gate(root,road,digest,i,game,road_marking=True)
            if (early["route_id"]!=record["route_id"] or early["inputs"]!=record["inputs"]
                    or early["observed"]["driver"]!=record["observed"]["driver"]):
                raise ValueError("different World Tour control builds")
        if mode in TOUR_RING:
            from gs_screen_audit import audit
            start,finish=map(audit,(road,screen))
            if (start["sequence"] or not finish.get("improved") or
                    any(v["modes"]!=[0,4,baseline,mode] for v in (start,finish))):
                raise ValueError("need a verified road and improved paired TourRing finish")
    elif road is not None:
        raise ValueError("unexpected road screen")
    return record


def run_series(args):
    adb=connection(args)
    game=getattr(args,"game","toca2")
    root=HERE.parents[1]/REPOS[game]/"local/android"
    _,start,end,_=ROUTES[game]
    timeline=getattr(args,"timeline",False)
    baseline=getattr(args,"baseline",0)
    road=getattr(args,"road",None)
    turn=getattr(args,"turn",None)
    if (turn or args.mode in WORLD_CONTROL or args.mode in DTM_CONTROL) and not getattr(args,"condition",False):
        raise ValueError("condition the TOCA trial")
    if baseline and timeline: raise ValueError("use the dedicated timeline comparison")
    digest=json.loads((args.screen/"series.json").read_text())["apk"]
    if not re.fullmatch("[0-9a-f]{64}",digest): raise ValueError("invalid APK digest")
    apk=root/"private-controls"/digest[:12]/(game+("-ordered-trace.apk" if timeline else "-ordered.apk"))
    if file_hash(apk)!=digest: raise ValueError("missing archived APK")
    record=live_screen(root,args.screen,digest,args.mode,game,baseline,road,turn)
    reference=getattr(args,"reference",None) or root/"run-20261221-021837"
    if reference.resolve().parent!=root.resolve(): raise ValueError("use the game's private reference")
    base=steering_reference(reference,game,record)
    folder=root/time.strftime("ordered-trace-%Y%m%d-%H%M%S" if timeline else "ordered-live-%Y%m%d-%H%M%S")
    folder.mkdir()
    command=[sys.executable,"-B",str(HERE/"run_pilot.py"),game,"--adb",args.adb,"--port",args.port,
             "--stage",str(args.stage),"--worker","--rig","--osc" if game=="toca3" else "--dtm",
             "--native32","--rig-state","load","--fast-until","4500" if game=="toca3" else "7700",
              "--inputs",str(reference/"rig-input.txt"),"--ordered-archive",digest,"--ordered"]
    if record.get("joint_vu"): command.insert(-1,"--joint-vu")
    paths=[]
    runs=[]
    rows=[]
    coverage={}
    operating=[]
    result=dict(game=game,reference=reference.name,screen=args.screen.name,apk=digest,candidate=args.mode,
                policy=SPEED_POLICY,runs=rows)
    if getattr(args,"condition",False):
        result["condition"]=dict(condition_policy(cool_retry=getattr(args,"cool_retry",False)),samples=[])
    if baseline:
        result["baseline"]=baseline
        if road: result["road"]=road.name
        if turn: result["turn"]=turn.name
    def save():
        (folder/"series.json").write_text(json.dumps(result,indent=2)+"\n")
    print(folder.name,digest,flush=True)
    def trial(mode,diagnostic=False):
        logfile=folder/f"trial-{len(rows)+1:02}.log"
        if "condition" in result:
            digest_before=condition(adb,logfile.with_suffix(".condition"),result["condition"]["ready_deci_c"])
            result["condition"]["samples"].append(digest_before)
            save()
        with logfile.open("w") as stream:
            subprocess.run([*command,str(mode),"--timeline" if timeline else "--waits" if diagnostic else "--clean"],
                           stdout=stream,stderr=subprocess.STDOUT,check=True)
        match=re.search(r"^"+game+r" ([0-9a-f]{64}) (run-\d{8}-\d{6})$",logfile.read_text(errors="replace"),re.M)
        if not match or match[1]!=digest: raise ValueError("unexpected build or result")
        p=root/match[2]
        m,fields,polls,metrics=records(p)
        if "condition" in result:
            check_operating_range(m)
            operating.append(m)
            settings(operating)
        if m["ordered"]["counters"]["mode"]!=mode: raise ValueError("wrong variant")
        if coverage.setdefault(mode,m["ordered"])!=m["ordered"]: raise ValueError("changed live path coverage")
        if args.mode in coverage: palette_coverage(coverage)
        if args.mode in WORLD_CONTROL:
            tour_steering(m["ordered"],[r[5] for r in fields.values()])
        if args.mode in DTM_CONTROL:
            sweep_steering(m["ordered"],[r[5] for r in fields.values()])
        if args.mode in FEEDBACK_TRIALS or mode==43:
            feedback_coverage(m["ordered"],"route",[r[5] for r in fields.values()])
        if mode in PREFIX_CONTROL and coverage[mode]["prefix"]!=PREFIX_COVERAGE["route"]:
            raise ValueError("different full-route prefix coverage")
        if m["apk"]!=digest: raise ValueError("manifest hash mismatch")
        verify_reference(p,(m,fields,polls,metrics),reference,base,diagnostic and not timeline)
        if timeline:
            from timeline_report import analyze
            data=analyze(p)
            (p/"timeline.json").write_text(json.dumps(data,indent=2)+"\n")
            print("timeline",p.name,data["avg"],data["total"],flush=True)
        elif not diagnostic:
            opts=m["command"].copy()
            if opts.count("ordered")!=1 or opts[opts.index("ordered")+1]!=str(mode):
                raise ValueError("unexpected live command")
            opts[opts.index("ordered")+1]="0"
            paths.append(p)
            runs.append((dict(m,command=opts),fields,polls,metrics))
            validate_runs(paths,runs)
            result["controls"]=settings([r[0] for r in runs])
        cpu=timing_report((p/"timing.log").read_text().splitlines(),start,end)
        rows.append(dict(name=p.name,mode=mode,diagnostic=diagnostic,metrics=metrics,profile=cpu))
        save()
        print(p.name,mode,metrics,cpu,flush=True)
    try:
        if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        if timeline:
            trial(0,True)
            trial(args.mode,True)
            return
        if baseline: trial(baseline,True)
        trial(args.mode,True)
        if args.diagnostic: return
        for _ in range(6): trial(baseline)
        aa=[r[3] for r in runs]
        if paired_noise([m["wall_ms"] for m in aa],True)>=5: raise ValueError("unstable A/A")
        for b in ORDER: trial(args.mode if b else baseline)
        result["comparison"]=evaluate(aa,[r[3] for r in runs[6:]],game)
        save()
        print(result["comparison"],flush=True)
    finally:
        check(adb,game,True)
    return folder


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screen",type=Path)
    parser.add_argument("--game",choices=ROUTES,default="toca2")
    parser.add_argument("--reference",type=Path,help="Fixed steering replay directory (required for TOCA 3)")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--mode",type=int,required=True,choices=(1,2,3,*range(5,max(MATCHED_CONTROL)+1)))
    parser.add_argument("--baseline",type=int,choices=BASELINES,default=0,help="A arm for incremental timing")
    parser.add_argument("--road",type=Path,help="Matching 5480 screen for incremental World Tour trials")
    parser.add_argument("--turn",type=Path,help="Paired 9350 screen for the Hockenheim prefix trial")
    parser.add_argument("--diagnostic",action="store_true")
    parser.add_argument("--condition",action="store_true",help="Require cool, matched CPU ceilings before each trial")
    parser.add_argument("--cool-retry",action="store_true",help="Reserve additional thermal headroom on every fresh trial")
    parser.add_argument("--timeline",action="store_true",help="Trace a control and candidate on the dedicated timeline APK")
    from device_slot import phone
    args=parser.parse_args()
    if args.cool_retry and not args.condition: parser.error("use --condition with --cool-retry")
    with phone():
        run_series(args)
