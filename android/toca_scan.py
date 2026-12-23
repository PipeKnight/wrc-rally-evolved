"""Use the shadow-verified PATH1 scanner only on the matching private short route."""
import json
from pathlib import Path
import sys

from pilot_manifest import file_hash
from profile_frontend import once
from sound_audit import check_vif1
import toca_path1


HOST={"toca2":("dtm","dcb0cc0c921d6908ea3f8957cb750a30dea8b8414848c06ef798bb54f45cfb84",19847421),
      "toca3":("osc","916e8e9a334ba8ac7360f15926f17db7cd50c010c2fcd6b7de74398b42302837",23721536)}


def clearance(stage,minute):
    from toca_frontend import RECEIPTS
    import toca_split
    game=minute.game
    key,shadow,n=HOST[game]
    root=stage/"ordered-host"
    folder=root/f"{key}-path1-v1-60s"
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    info=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    src=toca_path1.SRC
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or
            file_hash(control)!=RECEIPTS[key] or info["census"]!=RECEIPTS[key] or
            launch["generator"]!=file_hash(src/"toca_path1.py") or launch["helper"]!=file_hash(src/"toca_path1.hpp") or
            launch["probe"]!=file_hash(src/"pilot_gs.py") or launch["gif"]!=toca_path1.GIF or
            file_hash(stage/"engine/runtime/src/gs/gif.cpp")!=toca_path1.GIF or
            info["game"]!=game or info["geometry"]!=toca_split.clearance(stage,minute) or
            any(info[k]!=base[k] for k in ("game","starts","unpacks","geometry")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=toca_path1.receipt(log,base["blocks"]) or info["fast"]["accepted"]!=n):
        raise ValueError("unmatched PATH1 scanner, shadow or reference")
    return dict(shadow=shadow,accepted=n,helper=launch["helper"])


def receipt(log,game,enabled):
    n=HOST[game][2] if enabled else 0
    rows=[line for line in log.splitlines() if line.startswith("[toca-path1]")]
    if type(enabled)!=bool or rows!=[f"[toca-path1] {int(enabled)} {n}"]:
        raise ValueError("wrong PATH1 arm or silent scan count")
    return n


def android(work,game):
    from toca_minute import Minute
    stage=Path.cwd()
    if not work.resolve(strict=True).is_relative_to(Path.home()):
        raise ValueError("non-native scanner build")
    clearance(stage,Minute(game,stage))
    path=work/"gif.cpp"
    path.write_text(toca_path1.patch(path.read_text()))
    path=work/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean scan){")
    code=once(code,"    toca_sound::mode=mode;","    toca_path1::enabled=scan;\n    toca_sound::mode=mode;")
    anchor="    if(probeEnv) std::fflush(nullptr);"
    code=once(code,anchor,r'''    if(toca_sound::mode) std::fprintf(stderr,"[toca-path1] %u %llu\n",
        unsigned(toca_path1::enabled),(unsigned long long)toca_path1::accepted);
'''+anchor)
    path.write_text('#include "toca_path1.hpp"\n'+code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean scan);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaPath1","");
                    boolean scan="1".equals(variant);
                    if((!scan && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       (scan && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid PATH1 scanner arm");
                    tocaSound(cell,detail,inject,scan);'''))


if __name__=="__main__":
    android(Path(sys.argv[1]),sys.argv[2])
