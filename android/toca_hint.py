"""Use one Android Performance Hint session for the EE producer, with matched work journals."""
from collections import Counter
from pathlib import Path
import re
import sys

from profile_frontend import once
from rig_report import quantile


SRC=Path(__file__).resolve().parent
WINDOW={"toca2":(8000,8700,11700,50),"toca3":(5100,5400,9000,60)}


def android(work):
    path=work/"game.cpp"
    code=once(path.read_text(),'#include "toca_cpu.hpp"','#include "toca_cpu.hpp"\n#include "toca_hint.hpp"')
    code=once(code,"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean hint){")
    code=once(code,"    toca_sound::mode=mode;","    toca_hint::enabled=hint;\n    toca_sound::mode=mode;")
    a="    PilotProfile metrics;"
    code=once(code,a,"""    toca_hint::Producer<toca_cpu::checkpoint,toca_sound::last,toca_sound::rate_hz>
        hint(toca_sound::mode!=0,toca_hint::enabled);
"""+a)
    a="        next+=std::chrono::nanoseconds(1000000000/(PAL_DISC?50:60));"
    code=once(code,a,"""        if(toca_sound::mode){
            const auto field=ps2::frames_run();
            if(field>=rig::rows.size()) hint.bad=true;
            else hint.complete(field,rig::rows[field].end,toca_sound::now);
            if(hint.bad){ps2::halt("TOCA performance hint failed");return;}
        }
"""+a)
    a="        std::this_thread::sleep_until(next);"
    code=once(code,a,a+"""
        if(toca_sound::mode && ps2::frames_run()<toca_sound::last) hint.begin(toca_sound::now());""")
    a="    try {ps2::run();} catch(...) {finishRender();throw;}"
    code=once(code,a,"""    if(toca_sound::mode) hint.begin(toca_sound::now());
    try {if(!hint.bad) ps2::run();} catch(...) {finishRender();throw;}""")
    a="    if(toca_sound::mode && stop){"
    code=once(code,a,"""    const bool hinted=hint.finish(stderr);
    if(!hinted && !stop){
        ps2::set_audio_sink({});
        if(audio) AAudioStream_close(audio);
        return "Invalid TOCA performance hint session";
    }
"""+a)
    path.write_text(code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean hint);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaHint","");
                    boolean hint="1".equals(variant);
                    if((!hint && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       args.containsKey("tocaPath1") || args.containsKey("tocaGroup") || (hint && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid serial performance hint arm");
                    tocaSound(cell,detail,inject,hint);'''))


def validate(game,enabled,data):
    checkpoint,first,last,hz=WINDOW[game]
    if (type(enabled)!=bool or data["fields"]!=last-checkpoint or data["target_ns"]!=10**9//hz-10**6 or
            data["reports"]!=(last-checkpoint)*enabled or data["tid"]<=0 or
            (data["preferred_ns"]<=0 if enabled else data["preferred_ns"]!=0) or
            [b["first"] for b in data["blocks"]]!=list(range(first,last,100))):
        raise ValueError("unverified producer hint session")
    for b in data["blocks"]:
        cores=b["cores"]
        if (not set(cores)<=set("01234567") or sum(cores.values())!=100 or min(cores.values())<=0 or
                not 0<b["work_ns"]<=b["wall_ns"] or min(b["call_ns"],b["tail_ns"])<0 or
                b["work_ns"]+b["call_ns"]>b["wall_ns"]+b["tail_ns"] or
                not 0<b["p95_ns"]<=b["worst_ns"]<=b["work_ns"] or not 0<=b["misses"]<=100):
            raise ValueError("invalid producer hint block")


def receipt(raw,game,enabled,rows,polls,timing,pid):
    checkpoint,first,last,_=WINDOW[game]
    parent,=re.findall(r"\s(\d+)\s+(\d+) I PS2Pilot: Vulkan render worker online$",timing,re.M)
    lines=[s for s in raw.splitlines() if s.startswith(("[toca-hint]","[hint-work]"))]
    if not lines or len(lines)!=last-checkpoint+1: raise ValueError("incomplete producer journal")
    tag,*values=lines[0].split()
    on,tid,target,preferred,n,sent=map(int,values)
    if (tag!="[toca-hint]" or on!=int(enabled) or pid==tid or tuple(map(int,parent))!=(pid,tid) or
            list(rows)!=list(range(checkpoint+1,last+1))):
        raise ValueError("different hint producer, clock or coverage")
    blocks=[]
    prev=0
    work=[]
    cores=Counter()
    calls=0
    for f,line,poll in zip(rows,lines[1:],polls.splitlines(),strict=True):
        tag,*values=line.split()
        field,start,elapsed,before,after,core=map(int,values)
        i,t,_=poll.split()
        if (tag!="[hint-work]" or field!=f or int(i)!=f-1 or not 0<=core<8 or
                not 0<start<=int(t)<start+elapsed==rows[f][1]<=before<=after or start<prev):
            raise ValueError("hint work does not bracket the guest poll or field end")
        prev=after
        if f<=first: continue
        work.append(elapsed)
        calls+=after-before
        cores[str(core)]+=1
        if f%100==0:
            # The final report is after this block's end. Attribute its cost
            # to this field, but check the full envelope up to that report.
            blocks.append(dict(first=f-100,wall_ns=rows[f][1]-rows[f-100][1],tail_ns=after-rows[f][1],
                               work_ns=sum(work),call_ns=calls,
                               p95_ns=quantile(work,.95),worst_ns=max(work),misses=sum(t>target for t in work),
                               cores=dict(sorted(cores.items()))))
            work.clear()
            cores.clear()
            calls=0
    result=dict(fields=n,tid=tid,target_ns=target,preferred_ns=preferred,reports=sent,blocks=blocks)
    validate(game,enabled,result)
    return result


if __name__=="__main__":
    android(Path(sys.argv[1]))
