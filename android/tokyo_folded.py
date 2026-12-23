"""Isolate the folded third weight on the complete uninstrumented Drift 2 route."""
import argparse
from pathlib import Path
import re
import zipfile

import android_rgb
from ordered_live import check_condition,check_operating_range
from ordered_series import settings
from pilot_manifest import build_inputs,file_hash
from rig_report import save_audit
from tokyo_device import records,verify
import tokyo_pixel as pixel
from tokyo_series import wire
from tokyo_trace import TARGETS,launch


APK="1f6590c38b95b3bf18513ca36119a3f946906b791c1b5d41f398b414ae62e364"
NATIVE="673c0796fb58126a1a078b471619d4e4fd31ae8ce1a95500a67edb7041039262"
SHADER="ec12ff4632dcbc621156d0c011741a0e41597dc03fe9b5950e1ece40ac2ea1ed"


def folded_apk(core,stage,digest):
    if core.game!="txrd2" or digest!=APK: raise ValueError("use the isolated Drift 2 complement build")
    base=core.output/"txrd2-tokyo.apk"
    trial=core.output/"private-controls"/APK[:12]/base.name
    src=(stage/"engine/runtime/src/gs/gpu/gs.wgsl").read_bytes()
    code=pixel.shader(src.decode(),"edge-folded").encode()
    old=pixel.read(core.output/pixel.DEVICE/"run.json")
    if (pixel.digest(src)!=pixel.SOURCE or pixel.digest(code)!=SHADER or file_hash(trial)!=APK or
            file_hash(base)!=old["apk"] or build_inputs(trial,core.game,stage)!=dict(old["inputs"],libpilot_sha256=NATIVE)):
        raise ValueError("wrong mobile shader, APK or EE/VU archives")
    with zipfile.ZipFile(base) as control,zipfile.ZipFile(trial) as candidate:
        lib="lib/arm64-v8a/libpilot.so"
        native=candidate.read(lib)
        if (candidate.testzip() or candidate.namelist()!=control.namelist() or
                any(candidate.read(k)!=control.read(k) for k in control.namelist()
                    if k!=lib and not k.startswith("META-INF/")) or
                native.count(code)!=1 or src in native or b"[sample] %u records=%u" in native or
                src not in control.read(lib) or b"PS2_TXRD2_FOLIAGE_GUARD" not in native):
            raise ValueError("changed driver or unexpected shader instrumentation")
    return trial


def delta(ref,old,new,before):
    after=pixel.different(ref,new)
    changed=pixel.different(old,new)
    if not before^after<=changed or not changed<=before|after:
        raise ValueError("invalid RGB partition")
    return dict(different=len(after),fixed=len(before-after),added=len(after-before),
                different_again=len(before&after&changed),changed=len(changed))


def audit(core,stage,stamp,trial,archive):
    trial=trial.resolve(strict=True)
    base=core.output/pixel.DEVICE
    pc=core.output/pixel.ORACLE
    if trial.parent!=core.output or not re.fullmatch(r"run-\d{8}-\d{6}",trial.name) or trial==base:
        raise ValueError("wrong complement trial")
    control,fields,_,_=records(base)
    m,rows,_,_=records(trial)
    build=pixel.package(core,stage,stamp)
    if (any(control.get(k)!=v for k,v in build.items()) or m.get("tokyo_folded")!=APK or m["apk"]!=APK
            or m["inputs"]!=dict(control["inputs"],libpilot_sha256=NATIVE) or
            any(m[k]!=control[k] for k in ("core","route","route_id","tokyo_media","tokyo_vu","observed",
                                           "tokyo_moving","command","surface","audio","scale","variant")) or
            {"tokyo_trace","pixel_samples"}&m.keys() or list(trial.glob("sample-*.bin"))):
        raise ValueError("changed cold producer, flags or device")
    from tokyo_trace import launch_files
    log,condition=launch_files(archive.parent)
    check_condition(condition.read_text(),require_status=True)
    check_operating_range(m)
    controls=settings([control,m])
    if re.findall(r"^txrd2 ([0-9a-f]{64}) (run-\d{8}-\d{6})$",log.read_text(errors="replace"),re.M)!=[(APK,trial.name)]:
        raise ValueError("unmatched launch record")
    for path in (base,trial):
        proof=verify(path,core)
        if (any(proof["cumulative"]) or "acquisition_error" in proof or proof["endpoint_cycles"]!=147456071595
                or "generic_window" not in proof or proof["poll_fields"]!=900):
            raise ValueError("different cold endpoint, interpreter, FIFO or render work")
    def counts(p): return pixel.gpu_counts((p/"runtime-waits.txt").read_text())
    if (list(rows)!=list(range(1,30001)) or list(rows)!=list(fields) or
            any(r[4]!=fields[f][4] or f>=9100 and r[5]!=fields[f][5] for f,r in rows.items()) or
            counts(trial)!=counts(base) or wire(trial,30000)!=wire(base,30000)):
        raise ValueError("changed GIF, dispatch, EE clock or SIO2")
    shots={}
    visual={}
    watch={}
    for f,_,ref,old,before in pixel.pixels(pc,base,m["route"]["shots"]):
        path=trial/f"test-{f}.png"
        new=pixel.HEADER+pixel.phone_rgb(path,640,448)
        shots[f]=dict(png=file_hash(path),rgb=pixel.digest(new[len(pixel.HEADER):]),**delta(ref,old,new,before))
        visual[f]=dict(ppm=pixel.digest(ref),png=shots[f]["png"],
                       **android_rgb.measure(ref[len(pixel.HEADER):],new[len(pixel.HEADER):],640,448))
        if f in TARGETS:
            x,y=TARGETS[f]
            i=len(pixel.HEADER)+3*(y*640+x)
            watch[f]=[image[i:i+3].hex() for image in (ref,old,new)]
    totals={key:sum(row[key] for row in shots.values()) for key in ("different","fixed","added","different_again","changed")}
    if len(shots)!=43 or totals["different"]!=69096-totals["fixed"]+totals["added"]:
        raise ValueError("incomplete or different reference population")
    save_audit(trial/"folded-rgb-v1.json",dict(apk=APK,shader=SHADER,controls=controls,counts=counts(trial),
               manifest=file_hash(trial/"run.json"),control=file_hash(base/"picture-audit.json"),
               desktop=file_hash(base/"folded-30000-v1.json"),condition=file_hash(condition),log=file_hash(log),
               shots=shots,targets=watch,totals=totals,exact=not totals["different"]))
    rgb=android_rgb.record(trial,pc,(640,448),visual,require=False)
    print(trial.name,totals,watch,"outside",rgb["outside"],"max",rgb["maximum"],flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--stage",type=Path,required=True)
    cli.add_argument("--adb",default="adb")
    cli.add_argument("--port",default="5038")
    action=cli.add_mutually_exclusive_group()
    action.add_argument("--device",action="store_true")
    action.add_argument("--audit",type=Path)
    args=cli.parse_args()
    core,_,stamp=pixel.selection("txrd2",args.stage)
    archive=folded_apk(core,args.stage,APK)
    pc=core.output/pixel.ORACLE
    base=core.output/pixel.DEVICE
    if pixel.desktop(core,stamp,pc)!=pixel.desktop(core,stamp,core.output/pixel.REPEAT):
        raise ValueError("changed desktop pair")
    source=(args.stage/"engine/runtime/src/gs/gpu/gs.wgsl").read_bytes().decode()
    pixel.audit(pc,base,source,30000,folded=True)
    result=pixel.read(base/"folded-30000-v1.json")["variants"]["edge-folded"]
    if len(result["fields"])!=43 or result["results"]["pc"] or result["results"]["phone"]!=69096:
        raise ValueError("desktop complement does not preserve the full oracle")
    if args.device: args.audit=launch(core,args,archive,"--tokyo-folded",APK)
    if args.audit: audit(core,args.stage,stamp,args.audit,archive)
