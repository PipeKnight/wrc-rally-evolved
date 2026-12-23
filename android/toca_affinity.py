"""Verify the placement guard on the EE thread, including failed foreground trials."""
from pathlib import Path
import re
import sys

from profile_frontend import once


APKS={"toca2":"0d69028d3b330ce4505c1e46f6476947ea5ae20457ae2efd26c4c01d5917b537"}
NATIVE="facd5a5281a5d2f474e2990e70e70adb147273561e4f0398b1f048f8f75c254e"


def android(work):
    path=work/"game.cpp"
    code=once(path.read_text(),'#include "toca_place.hpp"','#include "toca_cpu.hpp"\n#include "toca_affinity.hpp"')
    code=once(code,"    toca_place::Producer placement;","""    toca_place::Producer<toca_cpu::checkpoint,toca_sound::last>
        placement(toca_sound::mode!=0,toca_place::prime);""")
    path.write_text(once(code,"    const bool placement_ok=placement.finish();","""    const bool placement_ok=placement.finish(stop,stderr,[](const char* message){
        __android_log_print(ANDROID_LOG_INFO,"PS2Pilot","%s",message);
    });"""))
    path=work/"Probe.java"
    path.write_text(once(path.read_text(),'                    String core=args.getString("tocaCore","");','''                    for(String key: new String[]{"tocaUnpack","tocaLeaf","tocaPath1","tocaGroup","tocaHint",
                            "tocaRole","tocaRam","tocaEndurance"})
                        if(args.containsKey(key)) throw new IllegalArgumentException("Mixed placement trial");
                    String core=args.getString("tocaCore","");'''))


def receipt(text,pid,core,*,mask=None,stopped=False,failed=False):
    """Require one post-join message, between producer startup and halt."""
    startup,=re.finditer(r"\s(\d+)\s+(\d+) I PS2Pilot: Vulkan render worker online$",text,re.M)
    tid=int(startup[2])
    prefix=rf"\s{pid}\s+{tid} I PS2Pilot: "
    halt,=re.finditer(prefix+r"halt (.+)$",text,re.M)
    line,=re.finditer(prefix+r"affinity-v2 (.+)$",text,re.M)
    if (int(startup[1])!=pid or tid==pid or tid<=0 or not startup.end()<line.start()<halt.start() or
            text.count("affinity-v2")!=1 or core not in ("auto","7") or stopped and (failed or core!="auto") or
            halt[1]!=("TOCA presentation interrupted" if stopped else
                      "Invalid TOCA producer placement" if failed else "frame limit reached")):
        raise ValueError("unmatched placement thread, halt or diagnostic")
    result={}
    keys="tid request stop next cause field cpu errno initial armed fault final restore_errno restored"
    for key,item in zip(keys.split(),line[1].split(),strict=True):
        name,value=item.split("=")
        if key!=name: raise ValueError("wrong affinity marker")
        if key in ("initial","armed","fault","final","restored"):
            bits,count,error=map(int,value.split(":"))
            if not (0<=bits<256 and bits.bit_count()<=count<=1024 and error>=0 and not (error and count)):
                raise ValueError("impossible affinity mask")
            result[key]=dict(bits=bits,count=count,error=error)
        else: result[key]=value if key=="cause" else int(value)
    cause=result["cause"]
    if (result["tid"]!=tid or result["request"]!=(7 if core=="7" else -1) or result["stop"]!=int(stopped)
            or not 8001<=result["next"]<=11701 or min(result[k] for k in ("errno","restore_errno","field"))<0
            or (cause!="ok")!=failed):
        raise ValueError("different placement request or result")
    if failed:
        if cause not in ("get","allowed","initial","set","armed","field","cpu","outside","migration",
                         "final","count","restore","restored","journal"):
            raise ValueError("unknown placement failure")
        observed=result["cpu"]
        if (cause in ("set","armed","migration","restore") and core!="7" or
                cause in ("get","allowed","initial","set","armed") and
                (result["next"]!=8001 or result["field"]!=8000) or
                cause in ("get","set","restore") and not result["errno"] or
                cause=="migration" and (result["next"]!=result["field"] or not 0<=observed<7 or
                                        not result["initial"]["bits"]&(1<<observed)) or
                cause=="cpu" and 0<=observed<=7 or cause=="count" and result["next"]==11701 or
                cause=="restore" and result["errno"]!=result["restore_errno"]):
            raise ValueError("inconsistent affinity failure")
        return result
    initial=result["initial"]["bits"]
    target=128 if core=="7" else initial
    def exact(bits): return dict(bits=bits,count=bits.bit_count(),error=0)
    if (not 128<initial<=255 or mask is not None and mask!=initial or
            result["initial"]!=exact(initial) or result["restored"]!=exact(initial) or
            result["armed"]!=exact(target) or result["final"]!=exact(target) or
            result["fault"]!=exact(0) or result["field"] or result["cpu"]!=-1 or
            result["restore_errno"] or result["errno"] or
            (result["next"]>=8101 if stopped else result["next"]!=11701)):
        raise ValueError("unverified producer placement or restore")
    return result


def failed_trial(path,manifest,pid,core):
    """Keep the original log and a decoded refusal, even without the stderr transfer."""
    from pilot_manifest import file_hash
    from rig_report import save_audit
    if (manifest["game"]!="toca2" or manifest["apk"]!=APKS["toca2"] or
            manifest["inputs"]["libpilot_sha256"]!=NATIVE):
        raise ValueError("wrong diagnostic build")
    data=receipt((path/"timing.log").read_text(),pid,core,failed=True)
    sources={k:file_hash(path/k) for k in ("timing.log","result.txt","run.json","sound-display.json")}
    save_audit(path/"affinity-failed-v2.json",dict(accepted=False,pid=pid,diagnostic=data,sources=sources))
    print("Placement rejected",data,flush=True)


if __name__=="__main__":
    android(Path(sys.argv[1]))
