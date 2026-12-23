"""Private WRC SS1 controller, stage station and camera probes."""
from pathlib import Path

from pilot_manifest import file_hash
from profile_frontend import once


CHECKPOINT="bd7691244cc957345b9019a7e6e83f9f7349d5e054f70ab939b0c7ae1674f9aa"
UNSEEN=14800


def directory(view):
    if view not in (0,1): raise ValueError("use the chase or alternate SS1 view")
    return f"wrc-ss1-{UNSEEN}-{view}/"


def replay_view(probe):
    anchor='                boolean ok=gsReplay(dir.getPath(),'
    return once(probe,anchor,f'''                String view=args.getString("ss1View","");
                if(!"0".equals(view) && !"1".equals(view)) throw new IllegalArgumentException("bad SS1 view");
                dir=new File(dir,"wrc-ss1-{UNSEEN}-"+view);
'''+anchor)


def views(out):
    """Capture a new SS1 section and record both workers on the same execution."""
    instrument(out)
    header=(Path(__file__).parent/"wrc_trace.hpp").read_text()
    header=once(header,"return f-14320u<8 || f-14460u<8;",f"return f-{UNSEEN}u<8;")
    (out/"wrc_trace.hpp").write_text(once(header,"1,14320,14460,8,12,",f"1,{UNSEEN},0,8,12,"))
    host=out/"game.cpp"
    code=once(host.read_text(),"if(wrc_matrix::check_stream) gs_probe::configure(rig::folder,14300,14400);",
              f'''if(wrc_record || !rig::clean || wrc_matrix::check_stream || wrc_matrix::mode!=7 ||
           rig::inputs.size()!=14901) return "Invalid fixed SS1 input";
        const char* dir=rig::inputs[14301].mask?"/{directory(1)[:-1]}":"/{directory(0)[:-1]}";
        gs_probe::configure(rig::folder+dir,{UNSEEN},{UNSEEN+8});''')
    host.write_text(once(code,"wrc_matrix::check_stream && !gs_probe::complete()","!gs_probe::complete()"))
    java=out/"Probe.java"
    java.write_text(replay_view(java.read_text()))


def instrument(out):
    # Use the normal six-column tape reader and writer, without the DTM seed,
    # circuit controller, matrix address or save-game logic.
    source=Path(__file__).parent
    header=(source/"pilot_rig.hpp").read_text()
    header=once(header,"    if(!road.empty()){","    if(wrc_record){")
    start=header.index("    if(dtm){\n        if(drive){")
    end=header.index("        std::ifstream in(",start)
    header=header[:start]+"""    wrc_record=drive;
    if(dtm || state || sample || bench || (clean && drive)) rig::invalid=true;
    {
"""+header[end:]
    (out/"pilot_rig.hpp").write_text("static bool wrc_record=false;\n"+header)
    (out/"wrc_stage.hpp").write_text((source/"wrc_stage.hpp").read_text())
    host=out/"game.cpp"
    code=once(host.read_text(),'#include "pilot_rig.hpp"','#include "wrc_stage.hpp"')
    code=once(code,"    ps2::set_pad_axis(2,p[0]);",
              "    ps2::set_pad_axis(2,p[0]);\n    if(probeEnv) wrc_stage::prepare(ps2::frames_run());")
    anchor="        rig::field(ps2::frames_run());"
    code=once(code,anchor,anchor+"\n        wrc_stage::field(ps2::frames_run());")
    code=once(code,"rig::capture_frame(f,ps2::g_options.max_frames)",
              "!rig::clean && (f%50==0 || f+1==ps2::g_options.max_frames)")
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    host.write_text(once(code,anchor,'    if(probeEnv && !wrc_stage::finish()) return "Invalid WRC route";\n'+anchor))
    java=out/"Probe.java"
    java.write_text(once(java.read_text(),"                clearFrame(limit-1);",
                         "                for(int f=13950;f<limit;f+=50) clearFrame(f);\n                clearFrame(limit-1);"))


def tape(limit,recording=None,camera=0):
    if limit not in (14600,14900) or camera not in (0,0x100,0x1000):
        raise ValueError("unexpected WRC stage length or view input")
    if recording:
        rows=recording.read_bytes().splitlines()
    else:
        rows=[f"{i} 0 128 128 {255 if i>13600 else 0} 0".encode() for i in range(1,limit+1)]
    if len(rows)!=limit: raise ValueError("wrong WRC tape length")
    for i,line in enumerate(rows,1):
        f,mask,x,y,gas,brake=map(int,line.split())
        if (f!=i or not 0<=x<=255 or y!=128 or not 0<=gas<=255 or not 0<=brake<=255
                or mask not in (0,0x100,0x1000) or (mask and not 14301<=f<=14310)
                or (f<=14300 and (x,gas,brake)!=(128,255 if f>13600 else 0,0))):
            raise ValueError(f"{i}: bad WRC input")
        if camera and 14301<=f<=14310:
            if mask: raise ValueError("the recording already switches view")
            rows[i-1]=f"{f} {camera} {x} {y} {gas} {brake}".encode()
    return b"\n".join(rows)+b"\n"


def prepare(adb,out,base,route,recording,camera):
    path=out/"rig-input.txt"
    path.write_bytes(tape(route["limit"],recording,camera))
    digest=file_hash(path)
    adb("push",path,base+path.name)
    if adb("shell","sha256sum",base+path.name).split()[0]!=digest:
        raise ValueError("different stage recording on the phone")
    route.update(name="SS1 steering",rtc=1700000000,start=14300,moving=[14300,route["limit"]])
    route[path.name]=digest


def collect(adb,out,base,meta,log,recording):
    count=meta["route"]["limit"]-13900
    line=f"[wrc-stage] first=13901 samples={count} author={int(recording)} invalid=0"
    if log.splitlines().count(line)!=1: raise ValueError("no valid WRC telemetry")
    name="wrc-stage.bin"
    adb("pull",base+name,out/name)
    digest=file_hash(out/name)
    if digest!=adb("shell","sha256sum",base+name).split()[0]:
        raise ValueError("stage telemetry transfer")
    meta["wrc_stage_sha256"]=digest
