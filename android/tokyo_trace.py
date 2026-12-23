"""Compare individual Tokyo shader inputs, writes and native scanout on private cold routes."""
import argparse
from collections import Counter
from functools import partial
import gzip
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zipfile

from pilot_manifest import build_inputs,file_hash
from profile_frontend import once
from rig_report import save_audit
import tokyo_pixel as pixel
from tokyo_samples import journal
from tokyo_static import relink


TARGETS={2430:(358,0),5620:(175,368),9400:(395,306),10000:(516,392)}
ZERO_TARGETS={2700:(610,388),4950:(487,400),8650:(563,220),9660:(540,222),
              12600:(466,222),13000:(320,200),19900:(325,400)}
PROBES={"txrd2":TARGETS,"txrz":ZERO_TARGETS}
GPU_CPP="df6b15971b7ebf798ca07eaa268a343f2c3325b9f0f71c79f28d7fb1d11f6ef7"
BUILD="pc-20261221-075541"
PROBE="trace-v1"
LIMIT=10301
APK="061029dedd2cadd430f6c31e0cb09a6c49d8e25d652c2235d1e13cbb455a45f5"
ZERO_APK="6d0ca49f71ef7cdc568f2011019155d5d35d6ced469d24440fbb8580cc14f40d"
ARCHIVES={"txrd2":APK,"txrz":ZERO_APK}
BASES={"txrd2":pixel.DEVICE,"txrz":"run-20261221-160455"}
PAIRS={"txrd2":(pixel.ORACLE,pixel.REPEAT),"txrz":("pc-20261221-082737","pc-20261221-083011")}
WATCH={"txrd2":"desktop-interlaced-v1","txrz":"desktop-watch-v1"}
BUILDS={"txrd2":BUILD,"txrz":"battle-20261221-075002/round-cf08bce91f71"}
BACKENDS={"txrd2":GPU_CPP,"txrz":"5719ff0354beba43a8738ee86b343d79440c812b7d6fcd5e1f437a1ed97c1ce5"}
LIMITS={"txrd2":LIMIT,"txrz":20000}
ZERO_SAMPLES={
    2700:"b5c29db0bfedaf631cee44b74fa90d0ddf8d956911534cf666bb8e25f6a53fed",
    4950:"b08fc1aefa1586c8d504de0168b71def65285d79c0c896836efdba7c031cb146",
    8650:"95ce60da6fc0500b05921d53100e369d4622463341c4c08fccdf0122f5623980",
    9660:"e1813062e6670e3026e3c183d29d804cc0a4c6c8810c8cee637b04dfb3c56a3c",
    12600:"194d76ccd65c5990e6386ff7c525f4e76ac07e2be7ff11f89e04018db40d4d93",
    13000:"68e2daeca6ddce11e868180f2af75e1cf19a40d17490d112ab16d2fd06484013",
    19900:"26b465e98ce51abbac26ab0d355e33e4a7d620e72689576fb08b4f54ae22b02c"}
DESKTOP_SAMPLES={
    2430:"76c643bf26d582719301d6fac955441deee8c4377d078c53a38e9cf779be0b63",
    5620:"950bdec37575984f1b33b1c7ad913ba39f54bc7381effffb031bf7f9e9d8dc5c",
    9400:"d57309d7da66dbba32d085e44fe53eeecac6a81daf723b6325f4fdb253d84029",
    10000:"5b3d92db7f26bab8b6198f7584d2abd3290acd78f2446bc680f2cb0f58323002"}


def instrument(code,output=""):
    """Reserve 512 128-word records after VRAM. All GS addresses still wrap at 4 MiB."""
    alloc="g_vram = make_buffer(static_cast<std::uint64_t>(kMemorySize) * g_scale * g_scale,"
    if code.count(alloc)!=2: raise ValueError("unexpected VRAM allocation")
    code=code.replace(alloc,alloc[:-1]+" + 262144,")
    marker="    place_shapes();"
    code=once(code,marker,marker+r'''
    static unsigned trace_serial=0;
    ++trace_serial;
    for(unsigned i=0;i<g_commands.size();++i){
        const auto &c=g_commands[i];
        if(c.pipeline!=kRaster && c.pipeline!=kDisplay) continue;
        auto &r=g_param_records.at(c.param);
        if(g_scale!=1 || r[61] || r[62] || r[63]) std::abort();
        r[61]=trace_serial;
        r[62]=i;
        r[63]=static_cast<unsigned>(frame_count());
    }''')
    marker="    push_display(src, 0, param);\n    submit();\n    width = src.width * g_scale;"
    code=once(code,marker,"    g_param_records.at(param)[60]=1;\n"+marker)
    marker="    read_back(g_scratch, rgba.size() * 4, rgba.data());"
    return once(code,marker,marker+r'''
    std::vector<std::uint32_t> trace(65536);
    read_back(g_vram,262144,trace.data(),kMemorySize);
    if(trace[0]){
        if(trace[0]>511) std::abort();
        char path[256];
        std::snprintf(path,sizeof path,"TRACE_DIRsample-%u.bin",unsigned(frame_count()));
        auto *fp=std::fopen(path,"wb");
        const size_t words=128*(1+trace[0]);
        if(!fp || std::fwrite(trace.data(),4,words,fp)!=words || std::fclose(fp)) std::abort();
        std::fprintf(stderr,"[sample] %u records=%u\n",unsigned(frame_count()),trace[0]);
        std::fill(trace.begin(),trace.end(),0);
        wgpuQueueWriteBuffer(g_queue,g_vram,kMemorySize,trace.data(),262144);
    }'''.replace("TRACE_DIR",output))


def compile_probe(ninja,runtime,tmp,env,*,expected=GPU_CPP,transform=instrument):
    rows=subprocess.check_output([ninja,"-C",runtime.parent,"-t","commands",runtime.name],text=True).splitlines()
    cmd,=[r for r in rows if r.endswith("/gs/gpu/gpu.cpp")]
    cc=cmd.split(" -MD ")[0].split()
    original=Path(cmd.split(" -c ")[1])
    if file_hash(original)!=expected or not {"-DPS2_GPU","-ffp-contract=off","-O3","-mavx2"}<=set(cc):
        raise ValueError("unexpected GPU source or flags")
    path=tmp/"gpu.cpp"
    path.write_bytes(transform(original.read_text()).encode())
    obj=tmp/"gpu.obj"
    subprocess.run([*cc,"-I"+str(original.parent),"-c",path,"-o",obj],env=env,cwd=runtime.parent,check=True)
    return obj,dict(original=expected,command=cmd,runtime=file_hash(runtime),source=file_hash(path),object=file_hash(obj))


def check_build(core,folder,*,expected=GPU_CPP,transform=instrument):
    from tokyo_static import location
    original=location(folder.parent)[1]
    control=pixel.read(original/"build.json")
    info=pixel.read(folder/"build.json")
    source=core.runner.parents[2]/"runtime/src/gs/gpu/gpu.cpp"
    if (info["core"]!=core.metadata or info["runner"]!=file_hash(folder/"ps2run.exe") or
            info["probe"]["original"]!=file_hash(source) or file_hash(source)!=expected or
            info["probe"]["source"]!=pixel.digest(transform(source.read_text()).encode()) or
            any(info[k]!=control[k] for k in ("flags","sources","vectors","compiler"))):
        raise ValueError("different probe, game, compiler or static translation")
    return info["runner"]


def watch(source,*,interlaced=True,targets=TARGETS):
    if "arrayLength(&vram)" in source: raise ValueError("the trace tail would change addressing")
    if interlaced:
        # The four display records all have DBX=DBY=0 and double each source
        # line. Follow both the scanout word and the preceding full-height pass.
        points="\n".join(f"    if (f >= {f-3}u && f <= {f}u && x=={x}u && "
                         f"(y=={y//2}u || y=={y}u || y=={y+1}u)) {{ return {f}u; }}"
                         for f,(x,y) in targets.items())
    else:
        points="\n".join(f"    if (f >= {f-7}u && f <= {f+2}u && x=={x}u && y=={y}u) {{ return {f}u; }}"
                         for f,(x,y) in targets.items())
    source=once(source,"@compute @workgroup_size(8, 8)\nfn display",r"""
var<private> trace_at: u32;
fn target_field(x:u32,y:u32) -> u32 {
    let f=prm(63u);
POINTS
    return 0u;
}
fn put(i:u32,v:u32) {
    atomicStore(&vram[trace_at+i],v);
}
fn putf(i:u32,v:f32) {
    put(i,bitcast<u32>(v));
}
fn begin_sample(f:u32,stage:u32) {
    trace_at=0u;
    if (f==0u) { return; }
    let n=atomicAdd(&vram[1048576u],1u);
    if (n>=511u) { return; }
    trace_at=1048704u+128u*n;
    put(0u,f); put(1u,stage); put(2u,prm(63u)); put(3u,prm(61u)); put(4u,prm(62u));
}
@compute @workgroup_size(8, 8)
fn display""".replace("POINTS",points))
    marker="        scratch[at] = c;"
    source=once(source,marker,marker+r"""
        if (prm(60u)!=0u) {
            begin_sample(target_field(gid.x,gid.y),2u);
            if (trace_at!=0u) {
                let loc=locate(psm,prm(0u),prm(1u),prm(3u)+gid.x,prm(4u)+sy);
                put(5u,loc.word); put(6u,c); put(7u,load_at(loc,0u));
                for(var j=0u;j<19u;j++) { put(8u+j,prm(j)); }
            }
        }""")
    # Capture candidates before the edge and depth tests, including their
    # full primitive and setup. Record actual attributes only after early().
    marker="        shade_at(p, setups, mips, x, y, k, px, py);"
    source=once(source,marker,r"""        begin_sample(target_field(u32(x),u32(y)),1u);
        if (trace_at!=0u) {
            put(5u,pix_fl.word); put(6u,load_at(pix_fl,k)); put(7u,load_at(pix_zl,k));
            put(8u,(p-prims)/PRIM_WORDS); put(9u,pix_zl.word);
            for(var i=0u;i<28u;i++) { put(60u+i,data[p+i]); }
            for(var i=0u;i<40u;i++) { put(88u+i,data[setups+data[p]*SETUP_WORDS+i]); }
        }
"""+marker+r"""
        if (trace_at!=0u) {
            put(10u,load_at(pix_fl,k)); put(11u,load_at(pix_zl,k));
        }""")
    marker="            let inclusive = data[p + 27u];"
    source=once(source,marker,marker+r"""
            if (trace_at!=0u) { putf(12u,s0); putf(13u,s1); putf(14u,c2); }""")
    marker="            let tz = z_at(p, sum2(fat(p + 25u), fat(p + 26u), w1, w2));"
    source=once(source,marker,marker+r"""
            if (trace_at!=0u) { putf(15u,w2); put(16u,tz); put(17u,1u); }""")
    marker="    plot(s, x, y, k, at);"
    source=once(source,marker,r"""    if (trace_at!=0u) {
        put(18u,1u); put(19u,at.z);
        putf(20u,at.r); putf(21u,at.g); putf(22u,at.b); putf(23u,at.a);
        putf(24u,at.s); putf(25u,at.t); putf(26u,at.q); putf(27u,at.f);
        put(28u,s.flags); put(29u,s.modes); put(30u,s.mip); put(31u,s.tpsm);
    }
"""+marker)
    marker="    let top = lerp4(a, b, fx);"
    source=once(source,marker,r"""    if (trace_at!=0u) {
        put(32u,c00); put(33u,c10); put(34u,c01); put(35u,c11);
        putf(36u,fx); putf(37u,fy); put(38u,1u);
    }
"""+marker)
    marker="            let c = sample(l, lu, lv, k);"
    source=once(source,marker,marker+r"""
            if (trace_at!=0u) {
                putf(39u,lu); putf(40u,lv); put(41u,n); put(42u,c); put(43u,levels);
            }""")
    marker="        let tr = i32(t & 0xFFu);"
    source=once(source,marker,r"""        if (trace_at!=0u) {
            put(44u,t); putf(45u,u); putf(46u,v); put(47u,s.tw); put(48u,s.th);
        }
"""+marker)
    if interlaced:
        source=once(source,"begin_sample(target_field(gid.x,gid.y),2u);",
                    "if ((gid.y & 1u)==0u && target_field(gid.x,gid.y)==prm(63u) && ("+
                    " || ".join(f"(gid.x=={x}u && gid.y=={y}u)" for x,y in targets.values())+
                    ")) { begin_sample(prm(63u),2u); }")
        source=once(source,"put(8u,(p-prims)/PRIM_WORDS);","put(52u,u32(y)); put(8u,(p-prims)/PRIM_WORDS);")
    marker="        write_frame(s, fl, k, u32(r)"
    return once(source,marker,r"""        if (trace_at!=0u) {
            put(49u,1u); put(50u,mask);
            put(51u,u32(r) | (u32(g)<<8u) | (u32(b)<<16u) | (out_a<<24u));
        }
"""+marker)


def android(out,variant="pixel-trace",game="txrd2"):
    source=Path("engine/runtime/src/gs/gpu/gs.wgsl").read_bytes()
    obj=subprocess.check_output(["llvm-ar","p","gpu-engine/libps2runtime.a","gs_wgsl.cpp.o"])
    if pixel.digest(source)!=pixel.SOURCE or source not in obj: raise ValueError("unmatched mobile shader")
    if variant=="pixel-folded" and game=="txrd2":
        shader=pixel.shader(source.decode(),"edge-folded")
        (out/"gs_wgsl.cpp").write_text('extern const char kGsShader[]=R"GSW('+shader+')GSW";\n')
        return
    if variant!="pixel-trace": raise ValueError("unknown shader experiment")
    gpu=out/"gpu.cpp"
    text=instrument(gpu.read_text(),f"/sdcard/Android/data/org.pipeknight.{game}.pilot/files/")
    # The EE can be ahead of the renderer. Use consumer-side markers only.
    text=once(text,"r[63]=static_cast<unsigned>(frame_count());",
              "r[63]=c.pipeline==kDisplay ? ps2::picture_frame() : rig_render_field;")
    text=once(text,'sample-%u.bin",unsigned(frame_count())','sample-%u.bin",ps2::picture_frame()')
    text=once(text,'records=%u\\n",unsigned(frame_count())','records=%u\\n",ps2::picture_frame()')
    gpu.write_text(text)
    code=watch(source.decode(),targets=PROBES[game])
    (out/"gs_wgsl.cpp").write_text('extern const char kGsShader[]=R"GSW('+code+')GSW";\n')


def trace_apk(core,stage,digest):
    if core.game not in ARCHIVES or digest!=ARCHIVES[core.game]: raise ValueError("wrong Tokyo watch build")
    root=core.output
    control=root/(core.game+"-tokyo.apk")
    path=root/"private-controls"/digest[:12]/control.name
    meta=pixel.read(root/BASES[core.game]/"run.json")
    src=(stage/"engine/runtime/src/gs/gpu/gs.wgsl").read_bytes()
    if (file_hash(path)!=digest or file_hash(control)!=meta["apk"] or pixel.digest(src)!=pixel.SOURCE or
            build_inputs(path,core.game,stage)["staged_archives_sha256"]!=meta["inputs"]["staged_archives_sha256"]):
        raise ValueError("different trace, shader or EE/VU archives")
    with zipfile.ZipFile(path) as trial,zipfile.ZipFile(control) as base:
        native=trial.read("lib/arm64-v8a/libpilot.so")
        icon,=[p for p in base.namelist() if p.endswith("/pilot_icon.png")]
        if (trial.read(icon)!=base.read(icon) or trial.read("classes.dex")!=base.read("classes.dex") or
                native.count(watch(src.decode(),targets=PROBES[core.game]).encode())!=1 or
                f"org.pipeknight.{core.game}.pilot/files/sample-%u.bin".encode() not in native or
                b"[sample] %u records=%u" not in native):
            raise ValueError("missing instrumented renderer or different driver")
    return path


def sample_counts(text,targets=TARGETS):
    pairs=re.findall(r"^\[sample\] (\d+) records=(\d+)$",text,re.M)
    if ([int(f) for f,n in pairs]!=list(targets) or text.count("[sample]")!=len(pairs)
            or any(not 1<=int(n)<=511 for f,n in pairs)):
        raise ValueError("missing or duplicate pixel trace")
    return {f"sample-{f}.bin":int(n) for f,n in pairs}


def collect(folder,base,adb,game="txrd2"):
    hashes={}
    for name,n in sample_counts((folder/"runtime-waits.txt").read_text(),PROBES[game]).items():
        path=folder/name
        adb("pull",base+name,path)
        digest=file_hash(path)
        if not 0<n<=511 or path.stat().st_size!=(n+1)*512 or adb("shell","sha256sum",base+name).split()[0]!=digest:
            raise ValueError("incomplete pixel journal")
        hashes[name]=digest
    return hashes


def device(core,args):
    digest=ARCHIVES[core.game]
    return launch(core,args,trace_apk(core,args.stage,digest),"--tokyo-trace",digest)


def launch_files(folder):
    """Keep aborted thermal preflights. Never retry a process that actually ran."""
    from ordered_live import check_condition,check_operating_range
    for i in range(1,100):
        suffix="" if i==1 else f"-{i}"
        log=folder/f"pixel-device{suffix}.log"
        sensor=folder/f"pixel{suffix}.condition"
        if not log.exists(): return log,sensor
        if log.stat().st_size:
            text=log.read_text(errors="replace")
            failure="ValueError: TOCA operating range changed after conditioning"
            if not text.rstrip().endswith(failure): return log,sensor
            (game,digest,name),=re.findall(r"^(txrd2|txrz) ([0-9a-f]{64}) (run-\d{8}-\d{6})$",text,re.M)
            trial=folder.parents[1]/name
            manifest=trial/"run.json"
            m=pixel.read(manifest)
            if (text.count("Traceback (most recent call last):")!=1 or
                    'check_operating_range(dict(manifest,after=manifest["before"]))' not in text or
                    "INSTRUMENTATION_" in text or set(trial.iterdir())!={manifest} or
                    m["game"]!=game or m["apk"]!=digest or digest[:12]!=folder.name or
                    m.get("tokyo_folded",m.get("tokyo_trace"))!=digest or
                    {"after","observed"}&m.keys()):
                raise ValueError("unverified pixel launch interruption")
            check_condition(sensor.read_text())
            try: check_operating_range(dict(m,after=m["before"]))
            except ValueError as exc:
                if str(exc)!=failure.removeprefix("ValueError: "): raise
                save_audit(folder/f"pixel{suffix}.rejected.json",dict(name=name,manifest=file_hash(manifest),
                           log=file_hash(log),sensor=file_hash(sensor),before=m["before"],started=False))
                continue
            raise ValueError("cannot repeat an armed pixel probe")
        rows=sensor.read_text().splitlines()
        if len(rows)!=91 or any(not re.fullmatch(r"[1-9]\d* [1-9]\d* [1-9]\d*(?: [0-6])?",r) for r in rows):
            raise ValueError("incomplete pixel launch")
        try: check_condition(sensor.read_text())
        except ValueError as exc:
            if "did not return" in str(exc): continue
            raise
        raise ValueError("cannot repeat an armed pixel probe")
    raise ValueError("too many aborted thermal preflights")


def launch(core,args,path,flag,digest):
    from armsx2_run import connection
    from device_slot import phone
    from ordered_live import condition,check_operating_range
    from verify_install import check
    with phone():
        adb=connection(args)
        log,sensor=launch_files(path.parent)
        if sensor.exists(): raise ValueError("pixel launch already recorded")
        cmd=[sys.executable,"-B","-u",Path(__file__).with_name("run_pilot.py"),core.game,"--rig","--worker",
             "--native32","--waits","--fast-until",str({"txrd2":9100,"txrz":12300}[core.game]),
             flag,digest,"--install","--stage",args.stage,
             "--adb",args.adb,"--port",args.port]
        with log.open("x") as stream:
            condition(adb,sensor)
            try:
                status=subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT)
            finally:
                check(adb,core.game,True)
        text=log.read_text(errors="replace")
        print(text[-1200:])
        status.check_returncode()
        name,=re.findall(rf"^{core.game} {digest} (run-\d{{8}}-\d{{6}})$",text,re.M)
        trial=core.output/name
        check_operating_range(pixel.read(trial/"run.json"))
        print(trial,flush=True)
        return trial


def command(pc,phone,dest,work,code,runner,*,limit=LIMIT):
    config=pixel.plan(pc,phone,dest,work,code,limit)
    config["command"][0]=str(runner)
    config["runner"]=file_hash(runner)
    return config


def capture(pc,phone,dest,code,runner,*,limit=LIMIT):
    dest.mkdir()
    path=dest/"source.wgsl"
    path.write_bytes(code)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work=Path(tmp)
        for name in ("vu0","vu1","frames"): (work/name).mkdir()
        config=command(pc,phone,dest,work,code,runner,limit=limit)
        save_audit(dest/"plan.json",config)
        env={k:v for k,v in os.environ.items() if not k.startswith("PS2_")}
        with (work/"run.log").open("xb") as out:
            p=subprocess.run(config["command"],cwd=work,env=dict(env,**config["env"]),stdout=out,
                             stderr=subprocess.STDOUT,timeout=600)
        log=(work/"run.log").read_bytes()
        pixel.store(dest/"run.log.gz",log)
        pixel.store(dest/"source.wgsl.gz",code)
        path.unlink()
        if p.returncode: print(log[-1200:].decode(errors="replace"))
        p.check_returncode()
        pixel.check_log(log.decode(errors="replace"),code,dest,limit)
        if any(work.glob("vu?/*.bin")): raise ValueError("new VU program")
        for sample in sorted(work.glob("sample-*.bin")):
            print(sample.name,sample.stat().st_size//512-1,flush=True)
            pixel.store(dest/(sample.name+".gz"),sample.read_bytes())
        shots={}
        for f in pixel.read(pc/"plan.json")["route"]["shots"]:
            if f>=limit: continue
            name=f"frames/frame_{f:05}.ppm"
            original=(pc/name).read_bytes()
            trial=(work/name).read_bytes()
            diff=pixel.different(original,trial)
            if diff:
                pixel.store(dest/f"{f}.delta.gz",b"".join(i.to_bytes(4,"little")+trial[i:i+3] for i in sorted(diff)))
                print("probe differences",f,len(diff))
            shots[str(f)]=pixel.digest(trial)
        save_audit(dest/"pictures.json",shots)


def parse_trace(folder,counts,*,desktop,game="txrd2"):
    shots={}
    all_rows={}
    totals=Counter()
    suffix=".gz" if desktop else ""
    if {p.name for p in folder.glob("sample-*.bin*")}!={name+suffix for name in counts}:
        raise ValueError("missing or extra sample files")
    pinned=ZERO_SAMPLES if game=="txrz" else DESKTOP_SAMPLES
    for f,(x,y) in PROBES[game].items():
        name=f"sample-{f}.bin"
        blob=(folder/(name+suffix)).read_bytes()
        if desktop:
            blob=gzip.decompress(blob)
            if pixel.digest(blob)!=pinned[f]: raise ValueError("changed desktop journal")
            ppm=folder.parents[1]/PAIRS[game][0]/f"frames/frame_{f:05}.ppm"
            picture=ppm.read_bytes()[len(pixel.HEADER):]
        else:
            picture=pixel.phone_rgb(folder/f"test-{f}.png",640,448)
        i=3*(y*640+x)
        if picture[i:i+3]!=picture[i+1920:i+1923]: raise ValueError("different interlaced partner")
        rows,details=journal(blob,counts[name],f,(x,y),picture[i:i+3],game=game)
        totals.update(details["counts"])
        shots[f]=dict(**details,sha256=pixel.digest(blob))
        all_rows[f]=rows
    print(folder.name,dict(totals),flush=True)
    return all_rows,dict(samples=shots,totals=dict(totals))


def desktop_trace(pc,phone,dest,code,runner,*,game="txrd2"):
    plan=pixel.read(dest/"plan.json")
    work=Path(plan["command"][plan["command"].index("--game-dir")+1])
    log=gzip.decompress((dest/"run.log.gz").read_bytes()).decode(errors="replace")
    limit=LIMITS[game]
    frames=[f for f in pixel.read(pc/"plan.json")["route"]["shots"] if f<limit]
    if (work.parent!=dest or command(pc,phone,dest,work,code,runner,limit=limit)!=plan or
            gzip.decompress((dest/"source.wgsl.gz").read_bytes())!=code or
            len(frames)!={"txrd2":22,"txrz":33}[game] or list(dest.glob("*.delta.gz")) or
            pixel.read(dest/"pictures.json")!={str(f):file_hash(pc/f"frames/frame_{f:05}.ppm") for f in frames}):
        raise ValueError("different probe, shader, input or PPM")
    cycles=pixel.check_log(log,code,dest,limit)
    rows,result=parse_trace(dest,sample_counts(log,PROBES[game]),desktop=True,game=game)
    result.update(cycles=cycles,plan=file_hash(dest/"plan.json"),shader=pixel.digest(code),
                  log=file_hash(dest/"run.log.gz"),pictures=file_hash(dest/"pictures.json"))
    save_audit(dest/"writers-v1.json",result)
    return rows


def compare(field,left,right):
    # Other invocations may allocate record indices in either order. The
    # command and primitive index, spatial location and field are invariant.
    def keyed(rows):
        if not rows or any(a[:2]!=(field,1) for a in rows): raise ValueError("wrong pixel trace target or stage")
        return {(a[2],a[4],a[8],a[52]):a for a in rows}
    old,new=keyed(left),keyed(right)
    if old.keys()!=new.keys() or len(old)!=len(left) or len(new)!=len(right):
        raise ValueError(f"{field}: different raster population: {sorted(old.keys()^new.keys())[:5]}")
    offsets={new[k][3]-a[3] for k,a in old.items()}
    if len(offsets)!=1: raise ValueError("unmatched submission serials")
    groups=dict(primitive=range(60,88),setup=range(88,128),address=(5,9),edge=range(12,15),weight=(15,),
                depth=(16,17),plot=(18,19),color=range(20,24),stq=range(24,27),fog=(27,),
                material=range(28,32),uv=(39,40,45,46),taps=range(32,36),filter=(36,37,38),
                texture=(41,42,43,44,47,48),write=(49,50,51),before=(6,),after=(10,))
    counts=Counter()
    first={}
    for key in sorted(old):
        a,b=old[key],new[key]
        if all(r[89]!=r[93] or not r[88]&32 or r[95]>>8&3!=1 for r in (a,b)):
            groups["z_load_store"]=(7,11)
        else:
            groups.pop("z_load_store",None)
        for label,indices in groups.items():
            changed=[i for i in indices if a[i]!=b[i]]
            if not changed: continue
            counts[label]+=1
            first.setdefault(label,dict(at=key,words=[[i,a[i],b[i]] for i in changed]))
    return dict(records=len(old),serial_delta=offsets.pop(),different=dict(counts),first=first)


def device_samples(trial,manifest):
    game=manifest.get("game","txrd2")
    counts=sample_counts((trial/"runtime-waits.txt").read_text(),PROBES[game])
    if {name:file_hash(trial/name) for name in counts}!=manifest.get("pixel_samples"):
        raise ValueError("sample changed after device readback")
    return parse_trace(trial,counts,desktop=False,game=game)


def phone_trace(core,stage,stamp,trial,pc_rows):
    from ordered_live import check_condition,check_operating_range
    from ordered_series import settings
    from tokyo_device import records,verify
    from tokyo_series import wire
    trial=trial.resolve(strict=True)
    if trial.parent!=core.output or not re.fullmatch(r"run-\d{8}-\d{6}",trial.name):
        raise ValueError("wrong Tokyo trace folder")
    game=core.game
    digest=ARCHIVES[game]
    path=trace_apk(core,stage,digest)
    base=core.output/BASES[game]
    m,fields,_,_=records(trial)
    original,control,_,_=records(base)
    build=pixel.package(core,stage,stamp)
    if (any(original.get(k)!=v for k,v in build.items()) or m["tokyo_trace"]!=digest or m["apk"]!=digest or
            m["inputs"]!=build_inputs(path,core.game,stage) or m["tokyo_vu"]!=stamp or
            m["tokyo_media"]!=build["tokyo_media"] or m["observed"]!=original["observed"]):
        raise ValueError("wrong device build, archives, driver or DVD")
    launcher,condition=launch_files(path.parent)
    log=launcher.read_text(errors="replace")
    if re.findall(rf"^{game} ([0-9a-f]{{64}}) (run-\d{{8}}-\d{{6}})$",log,re.M)!=[(digest,trial.name)]:
        raise ValueError("wrong pixel trace launch")
    check_condition(condition.read_text(),require_status=trial.name!="run-20261221-172500")
    check_operating_range(m)
    controls=settings([original,m])
    result=verify(trial,core)
    end=m["route"]["limit"]
    start=m["route"]["moving"][0]-300
    if (end!={"txrd2":10400,"txrz":20000}[game] or list(fields)!=list(range(1,end+1)) or
            "acquisition_error" in result or any(result["cumulative"]) or
            wire(trial,end)!=wire(base,end) or any(row[4]!=control[f][4] or f>=start and row[5]!=control[f][5]
                                                   for f,row in fields.items())):
        raise ValueError("different guest, presentation or controller prefix")
    pictures={}
    for f in m["route"]["shots"]:
        name=f"test-{f}.png"
        if (trial/name).read_bytes()!=(base/name).read_bytes(): raise ValueError(f"probe changed {name}")
        pictures[f]=file_hash(trial/name)
    if game=="txrz" and trial.name=="run-20261221-172500":
        from tokyo_zero_samples import recover_writers
        proof=recover_writers(pc_rows)
        proof.update(reference=file_hash(base/WATCH[game]/"writers-v1.json"),pictures=pictures,controls=controls)
        target=trial/"sample-recovery-v1/writers-v1.json"
        save_audit(target,proof)
        print(target,file_hash(target))
        return
    rows,proof=device_samples(trial,m)
    changes={f:compare(f,pc_rows[f],rows[f]) for f in PROBES[game]}
    proof.update(controls=controls,condition=file_hash(condition),manifest=file_hash(trial/"run.json"),
                 reference=file_hash(base/WATCH[game]/"writers-v1.json"),
                 pictures=pictures,comparison=changes)
    save_audit(trial/"writers-v1.json",proof)
    for f,v in changes.items(): print(f,v["different"],v["first"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game",choices=PROBES,default="txrd2")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--build",action="store_true")
    parser.add_argument("--capture",action="store_true")
    parser.add_argument("--device",action="store_true")
    parser.add_argument("--audit",type=Path,help="Compare the mobile probe with the exact PC watchpoints")
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    args=parser.parse_args()
    game=args.game
    core,_,stamp=pixel.selection(game,args.stage)
    folder=core.output/BUILDS[game]/PROBE
    if args.build:
        folder.mkdir(exist_ok=True)
        relink(core,folder,6,vu=True,probe=partial(compile_probe,expected=BACKENDS[game]))
    print("verified probe",check_build(core,folder,expected=BACKENDS[game]))
    pc,phone=core.output/PAIRS[game][0],core.output/BASES[game]
    if pixel.desktop(core,stamp,pc)!=pixel.desktop(core,stamp,core.output/PAIRS[game][1]):
        raise ValueError("different desktop oracle")
    source=(args.stage/"engine/runtime/src/gs/gpu/gs.wgsl").read_bytes()
    if pixel.digest(source)!=pixel.SOURCE: raise ValueError("unexpected shader")
    code=watch(source.decode(),targets=PROBES[game]).encode()
    dest=phone/WATCH[game]
    if args.capture: capture(pc,phone,dest,code,folder/"ps2run.exe",limit=LIMITS[game])
    rows=desktop_trace(pc,phone,dest,code,folder/"ps2run.exe",game=game)
    if args.device: args.audit=device(core,args)
    if args.audit: phone_trace(core,args.stage,stamp,args.audit,rows)
