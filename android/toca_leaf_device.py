"""Use the exact VUC1-tested VU1 object in an isolated serial minute comparison."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from device_slot import phone
from pilot_manifest import device,file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_leaf import LEAVES,SRC
from toca_leaf_arm import CONFIG,expected


ARM={"dtm":"51e1f4f04f19ce09c60c167e5c529e083f8b407415e86f6750512f12c6db07f3",
     "osc":"fc3653dcdcce607327f186625d6f6efdf97c14c89a8179ac9ec901097d8d5797"}
OBJECT={"dtm":"b9033db5fcb2336c10b1d9ddb841dafc186cffe2e0ef938bf0454dddcecfa538",
        "osc":"567419f4526fdc37954ccfb4f08396689df1301de467ccd1b47028f7da7f10f5"}
MATRIX_ARM={"dtm":"b791376d21944e4ffb144f868e0ded13297d9bd0215438ac8496843408880330",
            "osc":"acf2e87c91e338af3460e2a0bb2c7b3ba6cecad6c9f77e617cf46fa148ec2f08"}
MATRIX_OBJECT={"dtm":"9bd5d5ec8adcdf3c3ad84024957eba95ceb0646b2afe7f909027269a28677324",
               "osc":"f44e817678085943318cec17d371e00e3aabb43b03acd9aac943db9c5787a719"}
CLIP_ARM={"dtm":"b11e5f710c42528f5895ca35728d3734d363868380360f522427559aebc00a41",
          "osc":"3b28d91c507ae813869854be573126173ea62e9e9845175745f7f01d54981b30"}
CLIP_OBJECT={"dtm":"b4599037c7de72ee4812c924bb348393a901a854f1b439fcef3b2caad0126ea5",
             "osc":"f0fca5143b4b5af4e579583ca6a3b72bcd0d720c08396a212ace41c9b0b249d7"}
ESUM_ARM={"osc":"d2a7fc2c5f2801d55644f6a9f8582bb75c7da3652f2d1a9328f8a907009ce5f2"}
ESUM_OBJECT={"osc":"0aef5a36ad2d5c5114b869729a2bdcf9289aa30ff0b1da18b1d7c9746e1d2249"}
KEYS={v[0]:k for k,v in CONFIG.items()}


def variant(matrix,clip,esum=False):
    if sum((matrix,clip,esum))>1: raise ValueError("use a single VU1 comparison")
    if esum: return "esum",ESUM_ARM,ESUM_OBJECT
    if clip: return "clip",CLIP_ARM,CLIP_OBJECT
    if matrix: return "matrix",MATRIX_ARM,MATRIX_OBJECT
    return "leaf",ARM,OBJECT


def counters(game,enabled,*,matrix=False,clip=False,esum=False):
    key=KEYS[game]
    _,_,objects=variant(matrix,clip,esum)
    if key not in objects: raise ValueError("wrong VU1 route")
    if esum:
        import toca_esum
        ident,count=toca_esum.KEY,toca_esum.CALLS
    elif clip:
        from toca_clip import CLIPS
        ident,_,_,_,count,*_=CLIPS[key]
    else: ident,_,count,_=LEAVES[key]
    if type(enabled)!=bool: raise ValueError("invalid leaf selector")
    return dict(object=objects[key],key=ident,calls=count if enabled else 0,fallback=0)


def receipt(log,game,enabled,*,matrix=False,clip=False,esum=False):
    data=counters(game,enabled,matrix=matrix,clip=clip,esum=esum)
    lines=[line for line in log.splitlines() if line.startswith(("[leaf-object]","[toca-leaf]","[toca-box]","[toca-esum]"))]
    if lines!=[f'[leaf-object] {data["object"]}',f'[toca-leaf] {int(enabled)} {data["key"]} {data["calls"]} 0']:
        raise ValueError("wrong translated leaf, call count or fallback")
    return data


def build(stage,key,*,matrix=False,clip=False,esum=False):
    if key not in variant(matrix,clip,esum)[1]: raise ValueError("wrong VU1 route")
    game,_,_,control,corpus,shadow=CONFIG[key]
    root=stage/"ordered-host"
    folder=root/f"{key}-leaf-arm-v1"
    proof=folder/"audit-v1.json"
    archive="arm64-v8a-"+game+"-vu"+("-joint" if key=="osc" else "")+".a"
    if file_hash(proof)!=ARM[key]: raise ValueError("unmatched ARM64 leaf proof")
    meta=json.loads(proof.read_bytes())
    host=root/f"{key}-leaf-v1-60s"
    launch=json.loads((host/"launch.json").read_bytes())
    if (meta["control"]!=control or file_hash(stage/archive)!=control or meta["corpus"]!=corpus or
            meta["files"]["leaf.o"]!=OBJECT[key] or
            meta["shadow"]!=shadow or file_hash(host/"audit-v1.json")!=shadow or meta["portable"]!=expected(key) or
            meta["builder"]!=file_hash(SRC/"toca_leaf_arm.py") or meta["test"]!=file_hash(SRC/"test_toca_leaf.cpp") or
            launch["generator"]!=file_hash(SRC/"toca_leaf.py") or launch["helper"]!=file_hash(SRC/"toca_leaf.hpp") or
            any(file_hash(folder/n)!=meta["files"][n] for n in ("check-leaf","leaf.o"))):
        raise ValueError("changed VU control, differential or compiled packet")
    if esum:
        import toca_esum_arm as sums
        sums.shadow(stage)
        folder=root/"osc-esum-arm-v1"
        proof=folder/"audit-v1.json"
        meta=json.loads(proof.read_bytes())
        if (file_hash(proof)!=ESUM_ARM[key] or meta["parent"]!=ARM[key] or meta["control"]!=control or
                meta["corpus"]!=corpus or meta["portable"]!=sums.EXPECTED or meta["shadow"]!=sums.SHADOW or
                meta["files"]["leaf.o"]!=ESUM_OBJECT[key] or meta["builder"]!=file_hash(SRC/"toca_esum_arm.py") or
                meta["test"]!=hashlib.sha256(sums.test_source().encode()).hexdigest() or
                any(file_hash(folder/n)!=meta["files"][n] for n in ("check-leaf","leaf.o"))):
            raise ValueError("unmatched ESUM differential or compiled packet")
    elif clip:
        import toca_clip_arm as clipping
        clipping.shadow(stage,key)
        folder=root/f"{key}-clip-arm-v1"
        proof=folder/"audit-v1.json"
        meta=json.loads(proof.read_bytes())
        if (file_hash(proof)!=CLIP_ARM[key] or meta["parent"]!=ARM[key] or meta["control"]!=control or
                meta["corpus"]!=corpus or meta["portable"]!=clipping.expected(key) or
                meta["files"]["leaf.o"]!=CLIP_OBJECT[key] or meta["shadow"]!=clipping.SHADOW[key] or
                meta["builder"]!=file_hash(SRC/"toca_clip_arm.py") or meta["test"]!=file_hash(SRC/"test_toca_clip.cpp") or
                any(file_hash(folder/n)!=meta["files"][n] for n in ("check-leaf","leaf.o"))):
            raise ValueError("unmatched clipping differential or compiled packet")
    elif matrix:
        import toca_matrix_arm as bounded
        folder=root/f"{key}-matrix-arm-v1"
        proof=folder/"audit-v1.json"
        host=root/f"{key}-matrix-v1-60s"
        launch=json.loads((host/"launch.json").read_bytes())
        meta=json.loads(proof.read_bytes())
        if (file_hash(proof)!=MATRIX_ARM[key] or meta["parent"]!=ARM[key] or meta["control"]!=control or
                meta["corpus"]!=corpus or meta["portable"]!=bounded.expected(key) or
                meta["files"]["leaf.o"]!=MATRIX_OBJECT[key] or meta["shadow"]!=bounded.SHADOW[key] or
                file_hash(host/"audit-v1.json")!=bounded.SHADOW[key] or
                meta["builder"]!=file_hash(SRC/"toca_matrix_arm.py") or
                meta["test"]!=hashlib.sha256(bounded.test_source(key).encode()).hexdigest() or
                launch["matrix"]!=file_hash(SRC/"toca_matrix.py") or launch["transform"]!=file_hash(SRC/"toca_matrix.hpp") or
                any(file_hash(folder/n)!=meta["files"][n] for n in ("check-leaf","leaf.o"))):
            raise ValueError("unmatched matrix differential or compiled packet")
    return folder,archive,meta["files"]


def link(work,game,*,matrix=False,clip=False,esum=False):
    key=KEYS[game]
    link_packet(work,key,*build(Path.cwd(),key,matrix=matrix,clip=clip,esum=esum))
    if esum:
        path=work/"Probe.java"
        code=once(path.read_text(),"Invalid TOCA VU1 arm","Invalid World Tour ESUM arm")
        path.write_text(once(code,'args.containsKey("tocaUnpack") ||',
                             'args.containsKey("tocaUnpack") || args.containsKey("tocaPath1") ||\n'
                             '                       args.containsKey("tocaGroup") || args.containsKey("tocaHint") ||'))


def link_packet(work,key,folder,archive,files):
    if not folder.resolve().is_relative_to(Path.home()): raise ValueError("non-native VU object")
    path=work/"link.sh"
    lib=archive if key=="osc" else "$abi-$game-vu.a"
    path.write_text(once(path.read_text(),f'extra+=(-DPILOT_EXTRA_VU "{lib}")',
                         f'extra+=(-DPILOT_EXTRA_VU "{folder}/leaf.o" "{lib}")'))
    path=work/"game.cpp"
    code=once(path.read_text(),"void register_mobile_vu();","""void register_mobile_vu();
void register_leaf_vu();
void toca_leaf_report(bool);
static bool use_leaf=false;""")
    code=once(code,"jboolean detail,jboolean inject){","jboolean detail,jboolean inject,jboolean leaf){")
    code=once(code,"    toca_sound::mode=mode;","    use_leaf=leaf;\n    toca_sound::mode=mode;")
    code=once(code,"    register_mobile_vu();",f'''    std::fprintf(stderr,"[leaf-object] {files["leaf.o"]}\\n");
    if(use_leaf) register_leaf_vu();
    else register_mobile_vu();''')
    code=once(code,"    if(probeEnv) std::fflush(nullptr);",
              "    if(toca_sound::mode) toca_leaf_report(use_leaf);\n    if(probeEnv) std::fflush(nullptr);")
    path.write_text(code)
    path=work/"Probe.java"
    code=once(path.read_text(),"boolean detail,boolean inject);","boolean detail,boolean inject,boolean leaf);")
    path.write_text(once(code,"                    tocaSound(cell,detail,inject);",'''                    String variant=args.getString("tocaLeaf","");
                    boolean leaf="1".equals(variant);
                    if((!leaf && !"0".equals(variant)) || !"0".equals(args.getString("geometry")) ||
                       args.containsKey("tocaCore") || args.containsKey("tocaUnpack") ||
                       (leaf && (cell!=3 || path==0 || inject)))
                        throw new IllegalArgumentException("Invalid TOCA VU1 arm");
                    tocaSound(cell,detail,inject,leaf);'''))


def inputs(stage,key,*,matrix=False,clip=False,esum=False):
    game,stamp,_,control,corpus,_=CONFIG[key]
    folder,archive,files=build(stage,key,matrix=matrix,clip=clip,esum=esum)
    root=SRC.parents[1]/("toca-race-driver-"+game[-1])/"local/android"
    capture=root/("run-20261221-"+stamp)
    meta=json.loads((capture/"run.json").read_bytes())
    if (meta["game"]!=game or meta.get("joint_vu",False)!=(key=="osc") or
            meta["inputs"]["staged_archives_sha256"][archive]!=control or
            meta["vu_probe"]["vu-cases.bin"]!=corpus or file_hash(capture/"vu-cases.bin")!=corpus):
        raise ValueError("wrong mobile VUC1 capture")
    name,arms,_=variant(matrix,clip,esum)
    arm=arms[key]
    dest=root/"private-controls"/(name+"-arm-"+arm[:12])
    return dest,folder/"check-leaf",capture/"vu-cases.bin",dict(arm=arm,files=files,corpus=corpus,
                                                               manifest=file_hash(capture/"run.json"))


def expected_lines(key,matrix,clip=False,esum=False):
    if key not in variant(matrix,clip,esum)[1]: raise ValueError("wrong VU1 route")
    if esum:
        from toca_esum_arm import EXPECTED
        return EXPECTED
    if clip:
        import toca_clip_arm
        return toca_clip_arm.expected(key)
    if matrix:
        import toca_matrix_arm
        return toca_matrix_arm.expected(key)
    return expected(key)


def audit(stage,key,*,matrix=False,clip=False,esum=False):
    folder,_,cases,proof=inputs(stage,key,matrix=matrix,clip=clip,esum=esum)
    return verify_packet(folder,cases.name,proof,cases.parent/"run.json",expected_lines(key,matrix,clip,esum))


def verify_packet(folder,corpus,proof,reference,expected):
    from ordered_series import settings
    if corpus!=("box.bin" if "shadow" in proof else "vu-cases.bin"):
        raise ValueError("wrong VU test corpus")
    data=json.loads((folder/"run.json").read_bytes())
    identity=settings([data])
    original=json.loads(reference.read_bytes())["before"]
    lines=(folder/"trial.txt").read_text().splitlines()
    if (data["inputs"]!=proof or data["trial"]!=file_hash(folder/"trial.txt") or
            data["remote"]!={corpus:proof["corpus"],"check-leaf":proof["files"]["check-leaf"]} or
            any(identity[k]!=original[k] for k in ("model","android","build")) or
            sorted(lines)!=sorted(expected)):
        raise ValueError("wrong Android executable, corpus, device or mismatched VU state")
    target=folder/"audit-v1.json"
    save_audit(target,dict(inputs=proof,run=file_hash(folder/"run.json"),result=lines,device=identity))
    return dict(arm=proof["arm"],phone=file_hash(target),object=proof["files"]["leaf.o"])


def clearance(stage,minute,*,matrix=False,clip=False,esum=False):
    """Bind the ARM64 corpus test to the independently replayed serial workload."""
    from sound_audit import check_vif1
    from toca_frontend import RECEIPTS
    import toca_leaf
    import toca_split
    game=minute.game
    key=KEYS[game]
    root=stage/"ordered-host"
    proof=audit(stage,key,matrix=matrix,clip=clip,esum=esum)
    if esum:
        import toca_esum_arm,toca_esum_link
        info=toca_esum_arm.shadow(stage)
        if minute.grid or info["game"]!=game or info["geometry"]!=toca_split.clearance(stage,minute):
            raise ValueError("unmatched World Tour ESUM drive")
        return dict(proof,shadow=toca_esum_arm.SHADOW,linked=toca_esum_link.verify(stage))
    control=root/f"{key}-frontend-v1-60s/audit-v1.json"
    name,_,_=variant(matrix,clip)
    folder=root/f"{key}-{name}-v1-60s"
    baseline=json.loads(control.read_bytes())
    info=json.loads((folder/"audit-v1.json").read_bytes())
    log=(folder/"host.log").read_text(errors="replace")
    check_vif1(log,game)
    verify,shadow=toca_leaf.receipt,CONFIG[key][-1]
    if clip:
        import toca_clip,toca_clip_arm
        from toca_clip_link import linked
        proof["linked"]=linked(stage,game)
        verify,shadow=toca_clip.receipt,toca_clip_arm.SHADOW[key]
    if matrix:
        import toca_matrix,toca_matrix_arm
        verify,shadow=toca_matrix.receipt,toca_matrix_arm.SHADOW[key]
        if info["fast"]["transforms"]!=toca_matrix_arm.TRANSFORMS[key] or info["fast"]["original"]:
            raise ValueError("unexpected matrix coverage")
    if (minute.grid or file_hash(folder/"audit-v1.json")!=shadow or
            file_hash(control)!=RECEIPTS[key] or info["census"]!=RECEIPTS[key] or
            info["game"]!=game or info["geometry"]!=toca_split.clearance(stage,minute) or
            any(info[k]!=baseline[k] for k in ("starts","unpacks","geometry","game")) or
            any(info["sources"][k]!=baseline["sources"][k] for k in ("geometry.txt","frontend.txt","spu2.txt","rig-gif.bin")) or
            any(file_hash(folder/k)!=sha for k,sha in info["sources"].items()) or
            info["fast"]!=verify(log,key,baseline["blocks"])):
        raise ValueError("unmatched VU1 shadow, packet stream or drive")
    return dict(proof,shadow=shadow)


@phone()
def run_packet(adb,out,exe,cases,proof,expected):
    if (out/"run.json").exists(): return
    if cases.name!=("box.bin" if "shadow" in proof else "vu-cases.bin") or exe.name!="check-leaf":
        raise ValueError("wrong VU test inputs")
    out.mkdir(parents=True,exist_ok=True)
    if (out/"trial.txt").exists(): raise ValueError("inspect earlier differential before retrying")
    dest=adb("shell","mktemp","-d","/data/local/tmp/vuleaf.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/vuleaf\.[A-Za-z0-9]{8}",dest): raise ValueError(dest)
    try:
        remote={}
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            for path,h in ((exe,proof["files"]["check-leaf"]),(cases,proof["corpus"])):
                local=Path(tmp)/path.name
                shutil.copyfile(path,local)
                if file_hash(local)!=h: raise ValueError("changed local VU input")
                adb("push",local,dest+"/"+path.name)
                remote[path.name]=adb("shell","sha256sum",dest+"/"+path.name).split()[0]
                if remote[path.name]!=h: raise ValueError("changed remote VU input")
        adb("shell","chmod","700",dest+"/check-leaf")
        before=device(adb)
        text=adb("shell",f"{dest}/check-leaf < {dest}/{cases.name} 2>&1")
        after=device(adb)
        trial=out/"trial.txt"
        with trial.open("x") as f: f.write(text+"\n")
        if sorted(text.splitlines())!=sorted(expected): raise ValueError(text)
        save_audit(out/"run.json",dict(inputs=proof,remote=remote,before=before,after=after,trial=file_hash(trial)))
    finally:
        adb("shell","rm","-f",dest+"/check-leaf",dest+"/"+cases.name)
        adb("shell","rmdir",dest)


@phone()
def replay(args):
    from armsx2_run import connection
    adb=connection(args)
    options=dict(matrix=args.matrix,clip=args.clip,esum=args.esum)
    for key in args.keys:
        run_packet(adb,*inputs(args.stage,key,**options),expected_lines(key,**options))
        print(key,audit(args.stage,key,**options),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("keys",nargs="+",choices=CONFIG)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--adb",default="adb")
    p.add_argument("--port",default="5038")
    p.add_argument("--audit",action="store_true")
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--matrix",action="store_true",help="Use the guarded position schedule and its expanded corpus")
    mode.add_argument("--clip",action="store_true",help="Compare the clipping programs at every kick")
    mode.add_argument("--esum",action="store_true",help="Compare the timed World Tour ESUM program")
    args=p.parse_args()
    if args.esum and args.keys!=["osc"]: p.error("ESUM requires osc only")
    if args.audit:
        for key in args.keys: print(key,audit(args.stage,key,matrix=args.matrix,clip=args.clip,esum=args.esum))
    else: replay(args)
