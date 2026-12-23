"""Use the verified serial-role code on an independently qualified short tape."""
import json
from pathlib import Path
import sys

from pilot_manifest import file_hash
from profile_frontend import once
from sound_audit import check_vif1
import toca_role
import toca_role_arm as arm


HOST={"toca2":("dtm","3d1d4ef38200101f68bdf4f28a7920e91c059974dcf9b08b8293c200ad34918f",11956483,2049235966,21790606),
      "toca3":("osc","4d3111fd91680df011182c0fa7ad7d96a4bae222caa5ed7da16df0802ed8cd69",11724856,1946756112,25497225)}
ARM="8c9d6e575869ccf37d34ea7926e2ca72590307703376d96613f625cd226106e3"
LINKED={"toca2":"c754a15c96ed81739b6e2bc093ad92e2744ad8b6c85dee7f869bcc5f625fe1e1",
        "toca3":"19025ae6208ea724a92e5eadcc3a66944df127f3d6958273ebf6ff55a132c7d6"}


def receipt(log,game,enabled):
    return toca_role.receipt(log,enabled,HOST[game][2:])


def validate(counts,game,enabled):
    keys=("transfers","words","gifs")
    if (type(enabled)!=bool or set(counts)!=set(keys) or
            any(type(counts[k])!=int or counts[k]!=v*enabled for k,v in zip(keys,HOST[game][2:],strict=True))):
        raise ValueError("unverified serial role counters")


def host_control(stage,minute):
    from toca_frontend import RECEIPTS
    import toca_split
    game=minute.game
    key,shadow,*counts=HOST[game]
    root=stage/"ordered-host"
    folder=root/f"{key}-role-v2-60s"
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    proof=root/(arm.NAME+".json")
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or file_hash(proof)!=ARM or
            file_hash(control)!=RECEIPTS[key]):
        raise ValueError("unverified serial role comparison")
    info=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    build=json.loads(proof.read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    if (any(launch[k]!=build[k] or launch[k]!=file_hash(toca_role.SRC/("toca_role."+ext))
            for k,ext in (("generator","py"),("helper","hpp"))) or
            launch["engine"]!=build["engine"] or launch["engine"]!=toca_role.ENGINE or
            any(file_hash(stage/"engine/runtime/src"/k)!=v for k,v in toca_role.ENGINE.items()) or
            build["objects"]!=arm.OBJECTS or info["game"]!=game or info["census"]!=RECEIPTS[key] or
            info["geometry"]!=toca_split.clearance(stage,minute) or
            any(info[k]!=base[k] for k in ("game","starts","unpacks","geometry")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=toca_role.coverage(log,base["blocks"],(folder/"geometry.txt").read_text()) or
            any(info["fast"][k]!=v for k,v in receipt(log,game,True).items())):
        raise ValueError("different role decisions, consumer stream or workload")
    return dict(shadow=shadow,arm=ARM,counts=counts)


def clearance(stage,minute):
    from sound_audit import ROLE_APKS
    result=host_control(stage,minute)
    game=minute.game
    digest=ROLE_APKS[game]
    folder=toca_role.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    result["linked"]=arm.linked(stage,folder/(game+"-ordered.apk"),digest)
    if result["linked"]!=LINKED[game]: raise ValueError("different linked serial role checks")
    return result


def android(work,game):
    from toca_minute import Minute
    stage=Path.cwd()
    if not work.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native serial build")
    host_control(stage,Minute(game,stage))
    toca_role.generate(stage/"engine/runtime/src",work)
    meta=json.loads((stage/"ordered-host"/(arm.NAME+".json")).read_bytes())
    if any(file_hash(work/(k+".cpp"))!=v for k,v in meta["units"].items()):
        raise ValueError("wrong VIF1 or ring unit")
    path=work/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean role){")
    code=once(code,"    toca_sound::mode=mode;","    roleRequested=role;\n    toca_sound::mode=mode;")
    a="            ps2::start_render_thread();"
    code=once(code,a,a+"""
            if(toca_sound::mode){
                if(geometryRequested) std::abort();
                ps2::gs::queue::serial_role::begin(roleRequested);
            }""")
    a="        if(consumer.joinable()) {drain=true;ps2::wake_render_thread();consumer.join();}"
    code=once(code,a,"""        if(consumer.joinable()){
            drain=true;
            ps2::wake_render_thread();
            consumer.join();
            if(toca_sound::mode) ps2::gs::queue::serial_role::finish();
        }""")
    path.write_text('#include "toca_role.hpp"\nstatic bool roleRequested=false;\n'+code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean role);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaRole","");
                    boolean role="1".equals(variant);
                    if((!role && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       args.containsKey("tocaPath1") || args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||
                       (role && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid serial role arm");
                    tocaSound(cell,detail,inject,role);'''))


if __name__=="__main__":
    android(Path(sys.argv[1]),sys.argv[2])
