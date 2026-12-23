"""Bind the adjacent-command experiment to its stock VIF1, shadow and Android decoder."""
import json
from pathlib import Path
import sys

from pilot_manifest import file_hash
from profile_frontend import once
from sound_audit import check_vif1
import toca_bundle as bundle
import toca_bundle_arm as arm


HOST={"toca2":("dtm","e03d70376ea83cc0c186f23ac9a9f477c924cb390d3fb0e5fc4ccfb52c5f4397",
               (15187157,17740375,15189941,4375174,0,154790012)),
      "toca3":("osc","52d1be8e8dd2f820b5165af2598da63484e2546f3d6401d7d4fcbbfd8a15c6d5",
               (18020286,11368411,789,17939958,5325170,141471493))}
ARM="1436c58d55fc277c0e746303cf766e1f6e829e7dabc80d9afa263d0e2fd839da"
LINKED={"toca2":"e4059e678662a27d51d823324cb5bfd98e4088d0c77c57e4c6701542845876a0",
        "toca3":"373cd29875ef0d140e55068c1e447504569f6c20b6a74625e4c2a723ab4e9394"}
MUTATIONS={"toca2":"d1209d1fdd115e5a0138e0d94931a78dd4dfe12584b1441d1c720bc2f7edb711",
           "toca3":"17eaa738e1155cb8d9a1311362d5cff7300f35684f0e04c5d971134789cae480"}


def counters(game,enabled):
    if type(enabled)!=bool: raise ValueError("invalid serial bundle arm")
    return {k:v*enabled for k,v in zip(bundle.NAMES,HOST[game][2],strict=True)}


def receipt(log,game,enabled):
    lines=[line for line in log.splitlines() if line.startswith(("[bundle-","[toca-bundle]"))]
    if len(lines)!=2 or lines[0]!="[bundle-object] "+arm.OBJECT:
        raise ValueError("wrong bundle object or trace")
    return bundle.receipt(log,enabled,counters(game,enabled))


def host_control(stage,minute):
    from toca_frontend import RECEIPTS
    import toca_split
    game=minute.game
    key,shadow,_=HOST[game]
    root=stage/"ordered-host"
    folder=root/f"{key}-bundle-v2-60s"
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    proof=root/(arm.NAME+".json")
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or file_hash(proof)!=ARM or
            file_hash(root/f"{key}-patterns-v1-60s/audit-v1.json")!=bundle.PATTERNS[key] or
            file_hash(control)!=RECEIPTS[key] or file_hash(root/"arm-unpack-v1.json")!=arm.PRIOR):
        raise ValueError("unverified serial bundle comparison")
    data=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    build=json.loads(proof.read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    if (build["sources"]!=bundle.sources(stage/"engine/runtime/src") or
            any(launch[n]!=h for n,h in build["sources"].items()) or
            build["object"]!=arm.OBJECT or file_hash(root/(arm.NAME+"-vif.cpp.o"))!=arm.OBJECT or
            launch["minute"]!=minute.source or launch["patterns"]!=bundle.PATTERNS[key] or
            launch["inputs"][f"{key}-bundle-v2"]!=file_hash(root/f"{key}-bundle-v2") or
            data["game"]!=game or data["census"]!=RECEIPTS[key] or
            data["geometry"]!=toca_split.clearance(stage,minute) or
            any(data[k]!=base[k] for k in ("game","starts","unpacks","geometry")) or
            any(data["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in data["sources"].items()) or
            data["fast"]!=bundle.coverage(log,base["blocks"]) or
            any(data["fast"][k]!=v for k,v in counters(game,True).items())):
        raise ValueError("different bundle workload, inputs or command journal")
    return dict(shadow=shadow,arm=ARM,counts=counters(game,True))


def clearance(stage,minute):
    from sound_audit import BUNDLE_APKS
    result=host_control(stage,minute)
    game=minute.game
    digest=BUNDLE_APKS[game]
    root=bundle.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    proof=root/"linked-bundle-v2.json"
    if (file_hash(proof)!=LINKED[game] or file_hash(root/"bundle-mutations-v2.json")!=MUTATIONS[game] or
            arm.linked(stage,root/(game+"-ordered.apk"),digest,save=False)!=json.loads(proof.read_bytes())):
        raise ValueError("unverified Android VIF1 decoder")
    return dict(result,linked=LINKED[game],mutations=MUTATIONS[game])


def android(work,game):
    from toca_minute import Minute
    stage=Path.cwd()
    if not work.resolve(strict=True).is_relative_to(Path.home()): raise ValueError("non-native serial build")
    host_control(stage,Minute(game,stage))
    path=bundle.generate(stage/"engine/runtime/src",work)
    if file_hash(path)!=json.loads((stage/"ordered-host"/(arm.NAME+".json")).read_bytes())["unit"]:
        raise ValueError("wrong bundle decoder")
    path=work/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean bundle){")
    code=once(code,"    toca_sound::mode=mode;","    bundleRequested=bundle;\n    toca_sound::mode=mode;")
    a="    try {ps2::run();} catch(...) {finishRender();throw;}"
    code=once(code,a,f'''    if(toca_sound::mode){{
        if(geometryRequested || (bundleRequested && toca_sound::mode!=3)) std::abort();
        std::fprintf(stderr,"[bundle-object] {arm.OBJECT}\\n");
        toca_bundle::enabled=bundleRequested;
    }}
'''+a)
    path.write_text('#include "toca_bundle.hpp"\nstatic bool bundleRequested=false;\n'+code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean bundle);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaBundle","");
                    boolean bundle="1".equals(variant);
                    if((!bundle && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       args.containsKey("tocaPath1") || args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||
                       args.containsKey("tocaRole") || args.containsKey("tocaRam") || args.containsKey("tocaEndurance") ||
                       (bundle && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid serial bundle arm");
                    tocaSound(cell,detail,inject,bundle);'''))


if __name__=="__main__":
    android(Path(sys.argv[1]),sys.argv[2])
