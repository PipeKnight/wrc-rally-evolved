"""Use the sampled EE variants only with their original registration and fixed short drive."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from pilot_manifest import file_hash,staged_hashes
from profile_frontend import once
from sound_audit import check_vif1
import toca_ram as ram
import toca_ram_arm as arm


HOST={"toca2":("dtm","5a1d9c78f228d48df0af87e9a45ccf205b1ce2c887892ae01ff519d31074d5ff",
               "fb32b6376acc85d0972747d54497df5657cfabc678e27f2bba4deb830f320029",
               "32ec0f2be6fd82765634189672ed8ee76d88729b67842afa165ac880de5d1268"),
      "toca3":("osc","dda964a71b8229d39dcf48195f0dea981daea000f80a65542d3f12dcd4ee5c38",
               "9c08f6ab625d2d77c870eef4a8a11fc03cc4db7810d51b951bdb473fb06d99ef",
               "cbb697413139836fb1f823dc994cced4f6f3d7a2d113c4a23fcb71b70d07ee69")}
LINKED={"toca2":"aec297437f3d929086ba38a80aa853128bc7c98cfda9f61cabd4b59962722b21",
        "toca3":"fd68c0a463c998c9f96568dc5c6aa0238009168f6b9439a0f8ffe812eca75b4c"}


def validate(visits,game,enabled):
    digest=hashlib.sha256(json.dumps(visits,separators=(",",":")).encode()).hexdigest()
    if (type(enabled)!=bool or type(visits)!=list or len(visits)!=32 or
            any(type(n)!=int or n<=0 for n in visits) or digest!=HOST[game][3]):
        raise ValueError("unmatched EE selector visits")


def receipt(log,game,enabled):
    lines=[s for s in log.splitlines() if s.startswith("[ram-object]")]
    if lines!=["[ram-object] "+HOST[game][2]] or "[ram-check]" in log:
        raise ValueError("different EE code or instrumented build")
    visits=ram.receipt(log,enabled)
    validate(visits,game,enabled)
    return visits


def host_control(stage,minute):
    from toca_frontend import RECEIPTS
    import toca_split
    game=minute.game
    key,shadow,proof,visits=HOST[game]
    root=stage/"ordered-host"
    folder=root/f"{key}-ram-v1-60s"
    objects=arm.directory(stage,key)
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or file_hash(objects/"audit-v1.json")!=proof or
            file_hash(control)!=RECEIPTS[key]):
        raise ValueError("unverified EE or guest inputs")
    info=json.loads((folder/"audit-v1.json").read_bytes())
    base=json.loads(control.read_bytes())
    launch=json.loads((folder/"launch.json").read_bytes())
    meta=json.loads((objects/"audit-v1.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    validate(info["fast"]["visits"],game,True)
    inputs=meta["inputs"]
    if (launch["ram"]!=inputs or inputs["game"]!=game or inputs["units"]!=ram.selection(key) or
            inputs["generator"]!=file_hash(ram.SRC/"toca_ram.py") or inputs["helper"]!=file_hash(ram.SRC/"toca_ram.hpp") or
            inputs["memory"]!=file_hash(stage/"engine/runtime/src/memory.cpp") or
            meta["builder"]!=file_hash(ram.SRC/"toca_ram_arm.py") or meta["archive"]!=arm.ARCHIVES[key] or
            any(file_hash(objects/n)!=h for n,h in meta["files"].items()) or
            info["game"]!=game or info["census"]!=RECEIPTS[key] or info["geometry"]!=toca_split.clearance(stage,minute) or
            any(info[k]!=base[k] for k in ("game","starts","unpacks","geometry")) or
            any(info["sources"][k]!=base["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=ram.coverage(log,base["blocks"])):
        raise ValueError("different generated EE code or drive")
    return dict(shadow=shadow,arm=proof,visits=visits)


def clearance(stage,minute):
    from sound_audit import RAM_APKS
    from toca_ram_link import linked
    result=host_control(stage,minute)
    game=minute.game
    digest=RAM_APKS[game]
    root=ram.SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android/private-controls"/digest[:12]
    archive="arm64-v8a-"+game+"/libps2game.a"
    if staged_hashes(stage,[archive])[archive]!=arm.ARCHIVES[HOST[game][0]]:
        raise ValueError("different generated EE archive")
    result["linked"]=linked(stage,game,root/(game+"-ordered.apk"),digest)
    if result["linked"]!=LINKED[game]: raise ValueError("different linked EE code")
    return result


def android(work,game):
    from toca_minute import Minute
    stage=Path.cwd()
    key,_,proof,_=HOST[game]
    folder=arm.directory(stage,key)
    if not all(p.resolve(strict=True).is_relative_to(Path.home()) for p in (work,folder,stage)):
        raise ValueError("non-native EE link")
    host_control(stage,Minute(game,stage))
    meta=arm.check(stage,key)
    # Keep archive extraction and weak definitions in stock order. Replace
    # only each selected function name and leave its original entries intact.
    archive=stage/("arm64-v8a-"+game)/"libps2game.a"
    lib=work/"ee.a"
    shutil.copyfile(archive,lib)
    ar=stage/"android-ndk-r27c/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar"
    changed=[]
    additions=[]
    for u in meta["inputs"]["units"]:
        obj=work/f"unit_{u}.cpp.o"
        obj.hardlink_to(folder/f"orig_{u}.o")
        changed.append(obj)
        additions.append(folder/f"ram_{u}.o")
    subprocess.run([ar,"rcs",lib,*changed],check=True)
    if (subprocess.check_output([ar,"t",lib])!=subprocess.check_output([ar,"t",archive]) or
            any(subprocess.check_output([ar,"p",lib,obj.name])!=obj.read_bytes() for obj in changed)):
        raise ValueError("changed EE archive order or replacement")
    path=work/"link.sh"
    extra=" ".join(f'"{p}"' for p in additions)
    path.write_text(once(path.read_text(),'"$p/libps2game.a" "${extra[@]}"',
                         f'"{folder}/ee_select.o" "$tmp/ee.a" '+extra+' "${extra[@]}"'))
    path=work/"game.cpp"
    code=once(path.read_text(),"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean ram){")
    code=once(code,"    toca_sound::mode=mode;","    ramRequested=ram;\n    toca_sound::mode=mode;")
    code=once(code,"    try {ps2::run();} catch(...) {finishRender();throw;}",f'''    if(toca_sound::mode){{
        if(geometryRequested) std::abort();
        std::fprintf(stderr,"[ram-object] {proof}\\n");
        toca_ram::enabled=ramRequested;
    }}
    try {{ps2::run();}} catch(...) {{finishRender();throw;}}''')
    a="    if(probeEnv) std::fflush(nullptr);"
    code=once(code,a,"    if(toca_sound::mode) toca_ram::report();\n"+a)
    path.write_text('#include "toca_ram.hpp"\nstatic bool ramRequested=false;\n'+code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean ram);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaRam","");
                    boolean ram="1".equals(variant);
                    if((!ram && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") || args.containsKey("tocaLeaf") ||
                       args.containsKey("tocaPath1") || args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||
                       args.containsKey("tocaRole") || args.containsKey("tocaEndurance") ||
                       (ram && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid serial EE arm");
                    tocaSound(cell,detail,inject,ram);'''))


if __name__=="__main__":
    android(Path(sys.argv[1]),sys.argv[2])
