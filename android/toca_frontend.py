"""Reconcile VIF1 shapes and VU1 dispatches with the fixed one-minute packet streams."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import dtm_host as host
from gs_series import ordered_receipt
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit
from toca_distance import GAMES,sources
from toca_geometry import packets
from toca_minute import Minute
from toca_split import clearance
import toca_unpack


RECEIPTS={"dtm":"360d1632408f6fa0764d433701a6f27319dd4fe629f7541d60f97e5dcf320e29",
          "osc":"76be0c0f0a0963faa2eb45ccf5a4ffb6552f30c6be036d17046172dc575d9e29"}


def instrument(work):
    header='#include "toca_frontend.hpp"\n'
    main=work/"main.cpp"
    code=once(main.read_text(),"        rig::field(f);","        rig::field(f);\n        toca_frontend::boundary(f);")
    code=once(code,"    geometry::finish();","    geometry::finish();\n    toca_frontend::output.close();")
    main.write_text(header+code)
    vif=(host.BASE/"vif.cpp").read_text()
    a="    const std::uint32_t components = vn + 1;\n    const std::uint32_t bits = element_bits(vl);"
    vif=once(vif,a,a+"""
    if(unit==1 && !dry)
        toca_frontend::input(cmd,u.mode,u.mask,wl,cl,addr,num,unpack_words(cmd,u,num));""")
    vu=(host.BASE/"vu_micro.cpp").read_text()
    a="    g_kicks[g_kick_count++ & 7u]"
    vu=once(vu,a,"    if(count){ ++toca_frontend::kicks; toca_frontend::words+=count; }\n"+a)
    vu=once(vu,"    g_chaining = true;","    g_chaining = true;\n    bool chained=false;")
    a="        if (plain && !live::ready()) {"
    vu=once(vu,a,"        const auto before=interpreted_calls();\n"+a)
    a="        if (g_chained < 0) break;"
    vu=once(vu,a,"""        toca_frontend::dispatch(g_entries[(pc&16383u)>>3].key,pc&16383u,chained,interpreted_calls()!=before);
        chained=true;
"""+a)
    paths=[work/"vif.cpp",work/"vu_micro.cpp"]
    for path,text in zip(paths,(vif,vu)): path.write_text(header+text)
    return paths


def unpack_probe(work,*,stream=False,burst=False):
    paths=instrument(work)
    vif=paths[0]
    if burst:
        import toca_burst
        toca_burst.generate(host.BASE,work,shadow=True)
    elif stream:
        import toca_stream
        toca_stream.generate(host.BASE,work,shadow=True)
    else:
        vif.write_text(toca_unpack.patch(vif.read_text(),shadow=True))
    main=work/"main.cpp"
    code=once(main.read_text(),"    std::thread worker;",
              "    if(geometry::enabled) std::abort();\n    toca_unpack::enabled=true;\n    std::thread worker;")
    main.write_text('#include "toca_unpack.hpp"\n'+code)
    return paths


def census(text,queue,log,first,last,interpreted):
    """Include the restored picture and compare kicks to PATH1 before aggregating."""
    counts,starts=Counter(),0
    fields=[int(s.split()[2]) for s in queue.splitlines()[:-2]]
    if len(fields)!=last-first or first%100 or last%100: raise ValueError("wrong census extent")
    rows=iter(text.splitlines())
    line=next(rows,None)
    blocks=[]
    misses=0
    for a in range(first,last,100):
        begin=kicks=0
        for f in range(a+1,a+101):
            if not line: raise ValueError("missing frontend field")
            tag,i,n,k=line.split()
            if tag!="F" or int(i)!=f or int(n)<=0 or int(k)!=fields[f-first-1]:
                raise ValueError(f"{f}: producer/consumer disagreement")
            begin+=int(n)
            kicks+=int(k)
            line=next(rows,None)
        starts+=begin
        shapes={}
        while line and line.startswith("U "):
            op,mode,mask,wl,cl,num,usn,n,words,wrapped=map(int,line.split()[1:])
            key=f"{op:02X}/{mode}/{mask:08X}/{wl}/{cl}/{num}/{usn}"
            if not 1<=wl<=256: raise ValueError("invalid write length")
            size=16 if op&15==15 else ((op>>2&3)+1)*(32,16,8,16)[op&3]
            elements=num if cl>=wl else (num//wl)*cl+min(num%wl,cl)
            if (key in shapes or op not in range(96,128) or mode not in range(4) or
                    not 0<=cl<=256 or not 1<=num<=256 or usn not in (0,1) or not 0<=mask<2**32 or
                    mask and not op&16 or n<=0 or not 0<=wrapped<=n or words!=n*((elements*size+31)//32)):
                raise ValueError("bad VIF1 shape: "+key)
            counts[op]+=n
            shapes[key]=[n,words,wrapped]
            line=next(rows,None)
        programs={}
        while line and line.startswith("V "):
            key,pc,chain,miss,n,k,q=map(int,line.split()[1:])
            name=f"{key:016X}/{pc:04X}/{chain}/{miss}"
            if (name in programs or not 0<=key<2**64 or pc not in range(0,16384,8) or
                    chain not in (0,1) or miss not in (0,1) or n<=0 or not 0<=k<=q<=1024*k):
                raise ValueError("bad VU1 row: "+name)
            programs[name]=[n,k,q]
            begin-=n*(1-chain)
            kicks-=k
            misses+=n*miss
            line=next(rows,None)
        if not shapes or begin or kicks: raise ValueError(f"{a}: unmatched VIF1 starts or PATH1 kicks")
        blocks.append(dict(first=a,unpack=shapes,programs=programs))
    stats,=re.findall(r"^\[vif1\] ((?:[0-9A-F]{2}:\d+ ?)+)$",log,re.M)
    commands={int(k,16):int(n) for k,n in (s.split(":") for s in stats.split())}
    expected,=re.findall(r"^\[vif1\] (\d+) programs started on VU1,",log,re.M)
    if (line is not None or counts!={k:n for k,n in commands.items() if k>=96} or starts!=int(expected)
            or starts!=sum(commands.get(k,0) for k in (0x14,0x15,0x17)) or misses!=interpreted):
        raise ValueError("frontend totals differ from the stock host")
    return dict(starts=starts,interpreted=misses,unpacks=sum(counts.values()),blocks=blocks)


def run(key,build,capture,*,unpack=False,stream=False,leaf=False,matrix=False,path1=False,burst=False,clip=False,
        box=False,group=False,esum=False,role=False,ram=False,recip=False,normal=False,mask=False,position=False,
        patterns=False,bundle=False,fixed=False):
    if fixed:
        import toca_fixed
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram,recip,normal,mask,position,patterns,bundle)):
            raise ValueError("use an independent fixed-point comparison")
    if bundle:
        import toca_bundle
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram,recip,normal,mask,position,patterns)):
            raise ValueError("use an independent serial bundle comparison")
    if patterns:
        import toca_patterns
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram,recip,normal,mask,position)):
            raise ValueError("command census requires a stock decoder")
    if position:
        import toca_position
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram,recip,normal,mask)):
            raise ValueError("use a separate full-lane position comparison")
    if mask:
        if normal: raise ValueError("use only one VU1 cleanup mask")
        normal=True
    if normal:
        if mask: import toca_mask as toca_normal
        else: import toca_normal
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram,recip)):
            raise ValueError("use an independent VU1 cleanup comparison")
    if recip:
        import toca_recip
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role,ram)):
            raise ValueError("use an independent VU1 reciprocal comparison")
    if ram:
        import toca_ram
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum,role)):
            raise ValueError("use an independent generated EE comparison")
    if role:
        import toca_role
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box,group,esum)):
            raise ValueError("use an independent serial role comparison")
    if esum:
        import toca_esum
        if key!="osc" or any((unpack,stream,leaf,matrix,path1,burst,clip,box,group)):
            raise ValueError("use an independent World Tour ESUM comparison")
    if group:
        import toca_group
        if any((unpack,stream,leaf,matrix,path1,burst,clip,box)):
            raise ValueError("use an independent serial ring comparison")
    if box:
        import toca_box
        if key!="osc" or any((unpack,stream,leaf,matrix,path1,burst,clip)):
            raise ValueError("use an independent World Tour VU0 comparison")
    if clip:
        import toca_clip
        if any((unpack,stream,leaf,matrix,path1,burst)): raise ValueError("use a separate multi-kick comparison")
    if burst:
        import toca_burst
        if stream or unpack: raise ValueError("use a separate serial burst comparison")
        stream=True
    if path1:
        import toca_path1
        if unpack or stream or leaf or matrix: raise ValueError("use an independent scanner comparison")
    if matrix:
        import toca_matrix
        if leaf: raise ValueError("use a separate position transform comparison")
        leaf=True
    if leaf:
        import toca_leaf
        if unpack or stream: raise ValueError("use an independent VU1 comparison")
    if stream:
        import toca_stream
        unpack=True
    game,mode,ref,route,sample,_=GAMES[key]
    minute=Minute(game,host.BUILD.parent)
    stock=host.BUILD/f"{key}-geometry-v1-60s"
    proof=clearance(host.BUILD.parent,minute)
    control=host.BUILD/f"{key}-frontend-v1-60s/audit-v1.json"
    variant=next((k for k,v in dict(fixed=fixed,bundle=bundle,patterns=patterns,position=position,normal=normal,recip=recip,ram=ram,role=role,esum=esum,group=group,box=box,clip=clip,path1=path1,matrix=matrix,leaf=leaf,burst=burst,stream=stream,
                                    unpack=unpack).items() if v),"frontend")
    if variant!="frontend" and file_hash(control)!=RECEIPTS[key]: raise ValueError("wrong frontend census")
    version=2 if role or mask or bundle else 1
    binary=host.BUILD/f"{key}-{variant}-v{version}"
    folder=host.BUILD/(binary.name+"-60s")
    if build:
        if binary.exists() or folder.exists(): raise FileExistsError(binary)
        probe=(lambda work:unpack_probe(work,stream=stream,burst=burst)) if unpack else instrument
        if leaf: probe=lambda work:(toca_matrix if matrix else toca_leaf).shadow(work,key)
        if path1: probe=toca_path1.instrument
        if clip: probe=lambda work:toca_clip.shadow(work,key)
        if box: probe=toca_box.shadow
        if group: probe=toca_group.instrument
        if esum: probe=toca_esum.shadow
        if role: probe=toca_role.instrument
        if ram: probe=lambda work:toca_ram.shadow(work,key)
        if recip: probe=lambda work:toca_recip.shadow(work,key)
        if normal: probe=lambda work:toca_normal.shadow(work,key)
        if position: probe=lambda work:toca_position.shadow(work,key)
        if patterns: probe=toca_patterns.instrument
        if bundle: probe=toca_bundle.instrument
        if fixed: probe=lambda work:toca_fixed.shadow(work,key)
        host.build(binary.name,osc=key=="osc",geometry=True,frontend=probe)
    state,seed,_,_,_,hashes=sources(key,binary)
    iso,=(host.SRC.parents[1]/"Disc-Images"/ref.parents[2].name).glob("*.iso")
    prior=json.loads((stock/"serial/launch.json").read_text())
    if (any(not path.resolve().is_relative_to(Path.home()) for path in
            (folder,iso,binary,minute.tape,state,seed or stock)) or prior["minute"]!=minute.source or
            any(h!=prior["inputs"][k] for k,h in hashes.items() if k!=binary.name)):
        raise ValueError("different or non-native frontend inputs")
    command=[str(binary),str(iso),str(mode),"fixed",str(minute.window[2]),"serial"]
    if command[1:]!=prior["command"][1:]: raise ValueError("changed host drive")
    plan=dict(prior,command=command,inputs=hashes,geometry=proof)
    if fixed: plan.update(census=RECEIPTS[key],fixed=toca_fixed.inputs(host.BUILD.parent,key))
    if bundle:
        patterns_sha=file_hash(host.BUILD/f"{key}-patterns-v1-60s/audit-v1.json")
        if patterns_sha!=toca_bundle.PATTERNS[key]: raise ValueError("different pattern census")
        plan.update(census=RECEIPTS[key],patterns=patterns_sha,**toca_bundle.sources(host.BASE))
    if patterns:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_patterns.py"),
                    helper=file_hash(host.SRC/"toca_patterns.hpp"),vif=file_hash(host.BASE/"vif.cpp"))
    if recip: plan.update(census=RECEIPTS[key],recip=toca_recip.inputs(host.BUILD.parent,key))
    if normal: plan.update(census=RECEIPTS[key],normal=toca_normal.inputs(host.BUILD.parent,key))
    if position: plan.update(census=RECEIPTS[key],position=toca_position.inputs(host.BUILD.parent,key))
    if ram: plan.update(census=RECEIPTS[key],ram=toca_ram.inputs(host.BUILD.parent,key))
    if role:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_role.py"),
                    helper=file_hash(host.SRC/"toca_role.hpp"),
                    engine={k:file_hash(host.BASE/k) for k in toca_role.ENGINE})
        if plan["engine"]!=toca_role.ENGINE: raise ValueError("different role or thread lifecycle")
    if esum:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_esum.py"),
                    helper=file_hash(host.SRC/"toca_esum.hpp"),vu=file_hash(host.BASE/"vu_micro.cpp"),
                    unit=file_hash(host.BUILD/"osc-vu/vu1_000.cpp"),trace=file_hash(host.SRC/"toca_leaf.py"),
                    planes=file_hash(host.SRC/"toca_clip.hpp"),divide=file_hash(host.SRC/"toca_leaf.hpp"))
    if group:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_group.py"),
                    queue={name:file_hash(host.BASE/"gs"/name) for name in toca_group.QUEUE})
        if plan["queue"]!=toca_group.QUEUE: raise ValueError("different serial ring")
    if box:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_box.py"),
                    helper=file_hash(host.SRC/"toca_box.hpp"),vu=file_hash(host.BASE/"vu_micro.cpp"),
                    unit=file_hash(host.BUILD/"osc-vu/vu1_002.cpp"))
    if path1:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/"toca_path1.py"),
                    helper=file_hash(host.SRC/"toca_path1.hpp"),gif=file_hash(host.BASE/"gs/gif.cpp"),
                    probe=file_hash(host.SRC/"pilot_gs.py"))
    if leaf or clip:
        plan.update(census=RECEIPTS[key],generator=file_hash(host.SRC/("toca_clip.py" if clip else "toca_leaf.py")),
                    helper=file_hash(host.SRC/"toca_leaf.hpp"),vu=file_hash(host.BASE/"vu_micro.cpp"),
                     unit=file_hash(host.BUILD/f"{key}-vu/vu1_000.cpp"))
        if clip:
            plan.update(planes=file_hash(host.SRC/"toca_clip.hpp"),trace=file_hash(host.SRC/"toca_clip_check.hpp"))
        if matrix:
            plan.update(matrix=file_hash(host.SRC/"toca_matrix.py"),transform=file_hash(host.SRC/"toca_matrix.hpp"))
    if unpack:
        plan.update(census=RECEIPTS[key],decoder=file_hash(host.SRC/"toca_unpack.hpp"),
                    vif=file_hash(host.BASE/"vif.cpp"),generator=file_hash(host.SRC/"toca_unpack.py"))
        if stream: plan["stream"]=file_hash(host.SRC/"toca_stream.py")
        if burst: plan["burst"]=file_hash(host.SRC/"toca_burst.py")
    if capture:
        folder.mkdir()
        save_audit(folder/"launch.json",plan)
        env=dict(os.environ,VK_DRIVER_FILES="/usr/share/vulkan/icd.d/lvp_icd.json",
                 XDG_RUNTIME_DIR=str(host.BUILD),MESA_SHADER_CACHE_DIR=str(host.BUILD),LP_NUM_THREADS="6")
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work=Path(tmp)
            (work/state.name).symlink_to(state)
            (work/"rig-input.txt").symlink_to(minute.tape)
            if seed: shutil.copyfile(seed,work/"probe.ps2")
            with (folder/"host.log").open("x") as log:
                subprocess.run(command,env=env,cwd=work,stdout=subprocess.DEVNULL,stderr=log,check=True)
            for name in ("rig-fields.txt","rig-polls.txt","frontend.txt","geometry.txt","spu2.txt"):
                (work/name).replace(folder/name)
            if box: (work/"box.bin").replace(folder/"box.bin")
            if patterns: (work/"patterns.txt").replace(folder/"patterns.txt")
            if file_hash(work/"rig-gif.bin")!=sample or (work/"rig-recorded.txt").exists():
                raise ValueError("different GIF sample or live author")
            (folder/"rig-gif.bin").hardlink_to(stock/"serial/rig-gif.bin")
    baseline=json.loads((stock/"audit-v1.json").read_text())["matched"]
    log=(folder/"host.log").read_text(errors="replace")
    queue=(folder/"geometry.txt").read_text()
    if (json.loads((folder/"launch.json").read_text())!=plan or file_hash(folder/"rig-gif.bin")!=sample or
            file_hash(folder/"spu2.txt")!=minute.matched["spu2"] or "llvmpipe" not in log or
            log.splitlines().count("[host-stop] frame limit reached")!=1 or
            ordered_receipt(log,mode)!=minute.matched["coverage"] or packets(queue,minute.host,False)!=baseline):
        raise ValueError("changed frontend workload, PCM or packets")
    for name in ("rig-fields.txt","rig-polls.txt"):
        def fixed_rows(path):
            for line in (path/name).read_text().splitlines():
                f,*row=line.split()
                yield f,row[1:] if name=="rig-polls.txt" else row[3:]
        if list(fixed_rows(folder))!=list(fixed_rows(stock/"serial")): raise ValueError("different "+name)
    data=census((folder/"frontend.txt").read_text(),queue,log,minute.window[0],minute.window[2],baseline["interpreted"])
    if variant!="frontend":
        expected=json.loads(control.read_text())
        if any(value!=expected[k] for k,value in data.items()):
            raise ValueError("changed UNPACK shapes, VU1 dispatches or PATH1 traffic")
        from sound_audit import check_vif1
        check_vif1(log,game)
        if path1: fast=toca_path1.receipt(log,data["blocks"])
        elif patterns: fast=toca_patterns.coverage(log,data["blocks"],(folder/"patterns.txt").read_text())
        elif bundle: fast=toca_bundle.coverage(log,data["blocks"])
        elif fixed: fast=toca_fixed.coverage(log,key,data["blocks"])
        elif recip: fast=toca_recip.coverage(log,key,data["blocks"])
        elif normal: fast=toca_normal.coverage(log,key,data["blocks"])
        elif position: fast=toca_position.coverage(log,key,data["blocks"])
        elif ram: fast=toca_ram.coverage(log,data["blocks"])
        elif role: fast=toca_role.coverage(log,data["blocks"],queue)
        elif esum: fast=toca_esum.receipt(log,data["blocks"])
        elif group: fast=toca_group.receipt(log,True,(sum(baseline["paths"]),baseline["bytes"]))
        elif box: fast=toca_box.receipt(log,folder/"box.bin")
        elif clip: fast=toca_clip.receipt(log,key,data["blocks"])
        elif leaf: fast=(toca_matrix if matrix else toca_leaf).receipt(log,key,data["blocks"])
        else:
            verify=toca_burst.receipt if burst else toca_stream.receipt if stream else toca_unpack.receipt
            fast=verify(log,game,True)
        data=dict(census=RECEIPTS[key],fast=fast,
                  starts=data["starts"],unpacks=data["unpacks"])
    files=("launch.json","host.log","rig-fields.txt","rig-polls.txt","spu2.txt","geometry.txt","frontend.txt","rig-gif.bin")
    if box: files+=("box.bin",)
    if patterns: files+=("patterns.txt",)
    receipt=folder/"audit-v1.json"
    save_audit(receipt,dict(game=game,geometry=proof,sources={k:file_hash(folder/k) for k in files},**data))
    print(receipt,file_hash(receipt),data["starts"],data["unpacks"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("key",choices=GAMES)
    p.add_argument("--build",action="store_true")
    p.add_argument("--capture",action="store_true")
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--unpack",action="store_true",help="Compare the serial fast paths to each stock VIF1 write")
    mode.add_argument("--stream",action="store_true",help="Check the fused serial command loop against stock")
    mode.add_argument("--burst",action="store_true",help="Compare command lengths, fences and deferred starts with stock")
    mode.add_argument("--leaf",action="store_true",help="Check translated VU1 state before and after the last kick")
    mode.add_argument("--matrix",action="store_true",help="Compare bounded VU1 transforms with the original translation")
    mode.add_argument("--path1",action="store_true",help="Check complete silent PATH1 scans against the stock cursor")
    mode.add_argument("--clip",action="store_true",help="Compare the clipping programs at every kick and exit")
    mode.add_argument("--box",action="store_true",help="Check every World Tour VU0 corner dispatch")
    mode.add_argument("--group",action="store_true",help="Check serial GIF grouping against the consumer packet stream")
    mode.add_argument("--esum",action="store_true",help="Check World Tour VU1 P and CLIP scheduling at every kick")
    mode.add_argument("--role",action="store_true",help="Check each serial VIF and queue role shortcut against stock")
    mode.add_argument("--ram",action="store_true",help="Check the sampled generated EE units with direct main RAM accesses")
    mode.add_argument("--recip",action="store_true",help="Compare the hot VU1 quotients, kicks and exit images with stock")
    mode.add_argument("--normal",action="store_true",help="Check eager VU1 cleanup, kick images and exit state")
    mode.add_argument("--mask",action="store_true",help="Check the CMTST/UMAX version of eager VU1 cleanup")
    mode.add_argument("--position",action="store_true",help="Check guarded four-lane affine positions on the stock schedules")
    mode.add_argument("--patterns",action="store_true",help="Measure adjacent stock VIF1 runs without changing execution")
    mode.add_argument("--bundle",action="store_true",help="Check complete VIF1 sequences against the stock loop")
    mode.add_argument("--fixed",action="store_true",help="Compare VU1 FTOI0 and FTOI4 output vectors, kicks and exits")
    args=p.parse_args()
    run(args.key,args.build,args.capture,unpack=args.unpack,stream=args.stream,leaf=args.leaf,matrix=args.matrix,
        path1=args.path1,burst=args.burst,clip=args.clip,box=args.box,group=args.group,esum=args.esum,role=args.role,
        ram=args.ram,recip=args.recip,normal=args.normal,mask=args.mask,position=args.position,patterns=args.patterns,
        bundle=args.bundle,fixed=args.fixed)
