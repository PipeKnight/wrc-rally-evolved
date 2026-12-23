"""Bind the short-route Android ring comparison to its two consumer-side differentials."""
import json
from pathlib import Path
import sys

from pilot_manifest import file_hash
from profile_frontend import once
from sound_audit import check_vif1
import toca_group
import toca_group_arm


HOST={"toca2":("dtm","0de3cda7893cc426bf9bd135285e805c0ae406d94ccb9de8d6894ce8e5f6e8c4",21790606,19439370544),
      "toca3":("osc","64cd6422e52fb8be06db4862af9e8a4ca926272384c1a591a7e5da2293ee2cc1",25497225,23368115184)}
ARM="5e55cdc170a08390b36f2811ec69d072318b69ca1accb54c2a625b7559635af3"
LINKED={"toca2":"856acb52e210c99dc4c2f984d2532f66613427157958f53d205c5e3e2bf64331",
        "toca3":"3327de7a6db2883139db559d514d7e7e93b798574d6f979cb10cafb749117a40"}


def receipt(log,game,enabled):
    data=toca_group.receipt(log,enabled,HOST[game][2:])
    # Each picture and each vblank is published separately, even if a
    # preceding held GIF batch has already reached its threshold.
    if enabled and data["publications"]-data["wake_only"]<2*(3700 if game=="toca2" else 3900):
        raise ValueError("missing serial picture or vblank publications")
    return data


def validate(counts,game,enabled):
    keys=("gifts","payload","publications","forced","wake_only")
    if set(counts)!=set(keys) or any(type(v)!=int for v in counts.values()):
        raise ValueError("incomplete ring counters")
    row=" ".join(str(counts[k]) for k in keys)
    if receipt(f"[toca-group] {int(enabled)} 16384 65536 {row}",game,enabled)!=counts:
        raise ValueError("unverified render ring")


def host_control(stage,minute):
    from toca_frontend import RECEIPTS
    import toca_split
    game=minute.game
    key,shadow,n,size=HOST[game]
    root=stage/"ordered-host"
    folder=root/f"{key}-group-v1-60s"
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    info=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    queue=toca_group.QUEUE
    arm=root/"arm-group-v1.json"
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or
            file_hash(control)!=RECEIPTS[key] or info["census"]!=RECEIPTS[key] or
            launch["generator"]!=file_hash(toca_group.SRC/"toca_group.py") or launch["queue"]!=queue or
            any(file_hash(stage/"engine/runtime/src/gs"/k)!=v for k,v in queue.items()) or
            file_hash(arm)!=ARM or file_hash(arm.with_suffix(".o"))!=toca_group_arm.OBJECT or
            json.loads(arm.read_bytes())["generator"]!=launch["generator"] or info["game"]!=game or
            info["geometry"]!=toca_split.clearance(stage,minute) or
            any(info[k]!=base[k] for k in ("game","starts","unpacks","geometry")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=receipt(log,game,True)):
        raise ValueError("unmatched render ring, consumer stream or workload")
    return dict(shadow=shadow,arm=ARM,gifts=n,payload=size)


def clearance(stage,minute):
    from sound_audit import GROUP_APKS
    result=host_control(stage,minute)
    game=minute.game
    digest=GROUP_APKS[game]
    folder=toca_group.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    result["linked"]=toca_group_arm.linked(stage,folder/(game+"-ordered.apk"),digest)
    if result["linked"]!=LINKED[game]: raise ValueError("unmatched grouped publication code")
    return result


def android(work,game):
    from toca_minute import Minute
    stage=Path.cwd()
    if not work.resolve(strict=True).is_relative_to(Path.home()):
        raise ValueError("non-native ring build")
    host_control(stage,Minute(game,stage))
    unit=toca_group.generate(stage/"engine/runtime/src",work)
    if file_hash(unit)!=json.loads((stage/"ordered-host/arm-group-v1.json").read_bytes())["unit"]:
        raise ValueError("different ring source")
    path=work/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean grouped){")
    code=once(code,"    toca_sound::mode=mode;","    groupRequested=grouped;\n    toca_sound::mode=mode;")
    a="            ps2::start_render_thread();"
    code=once(code,a,a+"""
            if(toca_sound::mode){
                if(geometryRequested) std::abort();
                ps2::gs::queue::group::begin(groupRequested);
            }""")
    a="        if(consumer.joinable()) {drain=true;ps2::wake_render_thread();consumer.join();}"
    code=once(code,a,"""        if(consumer.joinable()){
            if(toca_sound::mode) ps2::gs::queue::group::flush();
            drain=true;
            ps2::wake_render_thread();
            consumer.join();
            if(toca_sound::mode) ps2::gs::queue::group::finish();
        }""")
    path.write_text(toca_group.DECL+"static bool groupRequested=false;\n"+code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean grouped);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaGroup","");
                    boolean grouped="1".equals(variant);
                    if((!grouped && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       args.containsKey("tocaPath1") || (grouped && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid serial render ring arm");
                    tocaSound(cell,detail,inject,grouped);'''))


if __name__=="__main__":
    android(Path(sys.argv[1]),sys.argv[2])
