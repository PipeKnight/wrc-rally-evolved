"""Join logical DTM draws across cache histories, preserving the raw clock keys separately."""
import argparse
from bisect import bisect_left
from collections import Counter,defaultdict
from contextlib import redirect_stdout
from functools import partial
import json
import os
from pathlib import Path
import re

import check_ordered_host
import dtm_host as host
from dtm_turn import ORIGINAL,source
from ordered_upload_audit import merge_ranges
from pilot_gs import DTM_CLOCKS,DTM_TURN
from pilot_manifest import file_hash
from profile_frontend import once
from rig_report import save_audit


ROOT=host.BUILD/"bridge"
LIVE="dtm-bridge"
REPLAY=ROOT/"replay"

# Setup word 22 is the current CLUT ring slot. Word 24 is a decoded-image
# address or the raw sentinel. Both depend on history before the capture.
# Log both for every setup; do not use the logical key for A/B timing.
TRACE=r"""
    if(@MARKER@>=8696 && @MARKER@<8800 || @MARKER@>=9346 && @MARKER@<9450){
        using U=std::uint32_t;
        static_assert(kSetupWords==40 && kPrimWords==28 && kMipWords==8 && kClutSlots==2048);
        const auto n=b.setups.size()/kSetupWords;
        const bool mip=mip_offset!=~0u;
        if(!n || lists.strips || g_split || (mip && b.mips.size()!=n*kMipWords)) std::abort();
        U key=2166136261u;
        std::vector<U> words;
        auto append=[&](const auto& v){
            for(size_t j=0;j<v.size();++j){
                key=(key^v.data()[j])*16777619u;
                words.push_back(v.data()[j]);
            }
        };
        append(b.prims);
        append(b.setups);
        if(mip) append(b.mips);
        auto* setup=words.data()+b.prims.size();
        for(size_t j=0;j<n;++j) setup[40*j+22]=setup[40*j+24]=0;
        unsigned char digest[32];
        if(!SHA256(reinterpret_cast<const unsigned char*>(words.data()),words.size()*4,digest)) std::abort();
        const auto& c=g_commands.back();
        const U flags=U(c.strips)|(U(mip)<<1)|(U(c.mip)<<2)|
                      (U(ordered_strip::promoted.batches!=feedback_before)<<4);
        std::fprintf(@OUT@,"[bridge] %u %llu %zu %u %zu %u %u ",@MARKER@,
                     (unsigned long long)g_serial,g_commands.size()-1,prims,n,flags,key);
        for(auto byte:digest) std::fprintf(@OUT@,"%02x",unsigned(byte));
        for(size_t j=0;j<n;++j)
            std::fprintf(@OUT@," %u %u",b.setups[40*j+22],b.setups[40*j+24]);
        std::fputc('\n',@OUT@);
    }
"""


def instrument(work,*,live):
    p=work/"gpu.cpp"
    code=TRACE.replace("@MARKER@","rig_render_field" if live else "ordered_strip::marker()")
    code=code.replace("@OUT@","stdout" if live else "stderr")
    anchor="    g_shape_params.push_back(param);"
    p.write_text("#include <openssl/sha.h>\n"+once(p.read_text(),anchor,code+anchor))


def parse(text,first):
    rows=[]
    prev=(0,0,-1)
    for line in text.splitlines():
        if not line.startswith("[bridge] "): continue
        _,f,s,i,n,count,flags,key,digest,*words=line.split()
        f,s,i,n,count,flags,key=map(int,(f,s,i,n,count,flags,key))
        if not first-4<=f<first+100: continue
        slots=list(map(int,words[::2]))
        offsets=list(map(int,words[1::2]))
        if ((f,s,i)<=prev or s<=0 or s<prev[1] or s==prev[1] and i<=prev[2] or
                not 0<=i<2048 or len(words)!=2*count or not 0<count<=n<=65536
                or not 0<=key<=0xffffffff or flags not in (0,1,3,5,6,7,21,23,25,27)
                or not re.fullmatch("[0-9a-f]{64}",digest)
                or not all(0<=v<2048 for v in slots)
                or not all(0<=v<12<<20 or v==0xffffffff for v in offsets)):
            raise ValueError(f"{f}/{s}/{i}: invalid setup journal")
        prev=f,s,i
        rows.append(dict(field=f,serial=s,index=i,prims=n,setups=count,flags=flags,signature=key,
                         digest=digest,slots=slots,offsets=offsets))
    if {r["field"] for r in rows}!=set(range(first-4,first+100)): raise ValueError("incomplete bridge")
    return rows


def compare(full,replay,first):
    """Only join in raster order. Report cache-dependent differences, including raw sampling."""
    shifts=set()
    serials=set()
    counts=[Counter(),Counter()]
    for a,b in zip(full,replay,strict=True):
        f=a["field"]
        if (any(a[k]!=b[k] for k in ("field","prims","setups","digest","flags")) or
                a["slots"]==b["slots"] and a["offsets"]==b["offsets"] and a["signature"]!=b["signature"]):
            raise ValueError(f"{f}/{a['index']}: changed draw inputs or pipeline")
        serials.add(a["serial"]-b["serial"])
        shifts.update((x-y)%2048 for x,y in zip(a["slots"],b["slots"],strict=True))
        residency=renamed=0
        for x,y in zip(a["offsets"],b["offsets"],strict=True):
            if x!=y:
                if 0xffffffff in (x,y): residency+=1
                else: renamed+=1
        counts[int(f>=first)].update(rasters=1,setups=a["setups"],index_changes=a["index"]!=b["index"],
            equal_raw=a["signature"]==b["signature"],residency_draws=bool(residency),
            residency=residency,relocated=renamed)
    if len(shifts)!=1 or len(serials)!=1: raise ValueError("inconsistent CLUT or submission origin")
    return dict(first=first,clut_delta=shifts.pop(),serial_delta=serials.pop(),lead=counts[0],main=counts[1])


def match_clock(replay,clock):
    """This join is physical. No relocation, selector change or cache adjustment allowed."""
    first=clock["first"]
    rows=[r for r in replay if first<=r["field"]<first+8]
    for r,d in zip(rows,clock["draws"],strict=True):
        flags=int(d["path"] not in ("fallback","inset"))|(d["table"]<<1)|(d["key"]<<2)|(int(d["path"] in ("prefix","feedback"))<<4)
        if r["flags"]!=flags or any(r[k]!=d[k] for k in ("field","serial","index","prims","setups","signature")):
            raise ValueError(f"{r['field']}/{r['index']}: physical replay signature mismatch")
    return len(rows)


def match_increment(draws,base,trial):
    """Reconstruct incremental selectors or command positions from the physical controls."""
    from ordered_clock_audit import matched
    if base["mode"]!=43 or trial["mode"] not in (58,59,60):
        raise ValueError("use a Feedback increment")
    matched(base,trial)
    count=match_clock(draws["43"],base)
    first=base["first"]
    def window(mode):
        return [r for r in draws[mode] if first<=r["field"]<first+8]
    original=window("43")
    if trial["mode"]==58:
        expected=[]
        for r,p in zip(original,window("46"),strict=True):
            # Mode 46 promoted only the mixed prefix. Keep all other
            # promotions from 43, including the independent T8H draws.
            if p!=dict(r,flags=p["flags"]) or p["flags"]&16 and (
                    r["flags"] not in (21,23) or p["flags"]!=r["flags"]+4):
                raise ValueError("prefix is not a physical subset of Feedback")
            expected.append(p if p["flags"]&16 else r)
    elif trial["mode"]==60:
        # matched() reversed all Feedback promotions and required a byte
        # match to the independent Inset-only descriptor stream.
        expected=[]
        for r,d in zip(original,trial["draws"],strict=True):
            if d["path"]=="inset" and r["flags"]!=6:
                raise ValueError("Inset replaced a non-fallback draw")
            expected.append(dict(r,flags=10) if d["path"]=="inset" else r)
    else:
        removed=defaultdict(list)
        ranges=merge_ranges(base["upload_plan"],trial["upload_plan"])
        if len(base["upload_positions"])!=len(base["upload_plan"]):
            raise ValueError("missing upload positions")
        for indices,position in zip(ranges,trial["upload_positions"],strict=True):
            serial,start=base["upload_positions"][indices.start]
            prior=removed[serial]
            if (position!=(serial,start-len(prior)) or
                    any(base["upload_positions"][i]!=(serial,start+j) for j,i in enumerate(indices))):
                raise ValueError("upload moved across a command or submission")
            prior.extend(range(start+1,start+len(indices)))
        expected=[dict(r,index=r["index"]-bisect_left(removed[r["serial"]],r["index"])) for r in original]
    if match_clock(expected,trial)!=count: raise ValueError("different raster population")
    return count


def prepare():
    ROOT.mkdir(exist_ok=True)
    if any((ROOT/f"{first}.json").exists() for first in (8700,DTM_TURN)):
        raise ValueError("use the archived bridge executables for rechecks")
    binary=host.build(LIVE,diagnostic=partial(instrument,live=True))
    target=host.drive(binary,26)
    coverage=host.producer(target,26)[0]
    if coverage!=json.loads((host.BUILD/"dtm-v7-26/turn.json").read_text())["coverage"]:
        raise ValueError("different full producer")
    wgpu,=[Path(s.split("=",1)[1]) for s in (host.BUILD/"CMakeCache.txt").read_text().splitlines()
           if s.startswith("PS2_WGPU_DIR:PATH=")]
    check_ordered_host.build(host.ENGINE,wgpu,host.BUILD,diagnostic=partial(instrument,live=False),name=REPLAY)
    print("bridge binaries",file_hash(binary),file_hash(REPLAY),flush=True)


def run(ref):
    first=8700 if ref.resolve()==ORIGINAL.resolve() else DTM_TURN
    if first==DTM_TURN: source(ref)
    os.environ["PS2_TILE_THREAD"]="0"
    modes=[0,26,43,46] if first==DTM_TURN else [0,26]
    if (ROOT/f"{first}.json").exists(): return audit(ref,first,modes)
    def inspect(mode,text,coverage):
        if first==DTM_TURN:
            # Retain all per-image comparisons and the final receipts, even
            # when the timed slice is in the middle of the PGS1 capture.
            rows=[s for s in text.splitlines() if not s.startswith("[bridge] ")]
            (ROOT/f"{window}-{mode}.receipt").write_text("\n".join(rows)+"\n")
        if not mode: return
        data="\n".join(s for s in text.splitlines() if s.startswith("[bridge] "))+"\n"
        parse(data,first)
        path=ROOT/f"{first}-{mode}.txt"
        if path.exists() and path.read_text()!=data:
            raise ValueError("different full replay across clock windows")
        if not path.exists(): path.write_text(data)
    for window in DTM_CLOCKS if first==DTM_TURN else (first,):
        with (ROOT/f"{window}.log").open("w") as stream,redirect_stdout(stream):
            check_ordered_host.test(REPLAY,modes,ref,True,inspect=inspect,clock=True,clock_first=window)
    return audit(ref,first,modes)


def replay_checks(ref,windows,modes,files):
    """Reconstruct the turn differential from raw Linux driver receipts."""
    import ordered_clock_audit as clock
    from gs_series import ordered_receipt,palette_coverage,receipt
    expected=receipt((ref/"runtime-waits.txt").read_text(),"record")
    reference=None
    arms={}
    for window in windows:
        for mode in modes:
            log=ROOT/f"{window}-{mode}.receipt"
            files.append(log)
            text=log.read_text()
            rows=[s.split() for s in text.splitlines() if s.startswith("[host-control] ")]
            if reference is None: reference=rows
            if ("llvmpipe" not in text or receipt(text,"verify")!=expected or rows!=reference or
                    len(rows)!=105 or any(len(r)!=8 or not re.fullmatch("[0-9a-f]{64}",r[-1]) for r in rows) or
                    any(r[1:3]!=["VRAM",str(f)] or r[4]!="4194304"
                        for f,r in enumerate(rows[:-1],DTM_TURN-4)) or
                    rows[-1][1:4]!=["/gs-end.bin",str(DTM_TURN+99),str(expected["commands"])]):
                raise ValueError(f"{window}/{mode}: different turn picture, state or command stream")
            coverage=ordered_receipt(text,mode)
            if arms.setdefault(mode,coverage)!=coverage: raise ValueError("different turn coverage")
            journal=check_ordered_host.clock_file(REPLAY,ref,mode,window,DTM_TURN)
            if not mode: files.append(journal)
            clock.verify(journal.read_bytes(),text,coverage,window,mode,period=1)
    palette_coverage(arms)


def compare_turn(full,raw):
    """Anchor the full producer to the material census, then check replay selection in draw order."""
    from dtm_check import MAP,TURN
    if set(raw)!={26,43,46} or any(len(v)!=len(full) for v in raw.values()):
        raise ValueError("incomplete turn comparison")
    expected={}
    for mode,name in ((26,MAP),(46,MAP),(43,"dtm-host")):
        log=host.BUILD/f"{name}-{mode}"
        data=json.loads((log/"turn.json").read_text())
        if file_hash(log/"raster.log")!=data["hashes"]["raster.log"]:
            raise ValueError("changed turn census")
        expected[mode]=data["batches"]
        if len(expected[mode])!=len(full): raise ValueError("incomplete turn census")
    changes=Counter()
    for j,(r,b) in enumerate(zip(full,expected[26],strict=True)):
        if any(r[k]!=b[k] for k in ("field","serial","index","prims","signature")):
            raise ValueError("bridge not from the full driving control")
        for mode,tag in ((43,"feedback"),(46,"prefix")):
            trial=expected[mode][j]
            promoted=bool(raw[mode][j]["flags"]&16)
            original=raw[26][j]
            table=original["flags"]&2
            flags=table+(25 if mode==46 else 21) if promoted else original["flags"]
            if (trial["path"] not in (b["path"],tag) or trial!=dict(b,path=trial["path"]) or
                    promoted!=(trial["path"]==tag) or promoted and original["flags"]!=table*3 or
                    raw[mode][j]!=dict(original,flags=flags)):
                raise ValueError(f"{mode}/{r['field']}/{r['index']}: changed promotion with different cache history")
            if promoted: changes.update({tag:1,tag+"_prims":r["prims"]})
    if ([a["field"] for a in raw[46] if a["flags"]&16]!=list(TURN) or
            changes!=dict(prefix=47,prefix_prims=375024,feedback=165,feedback_prims=386415)):
        raise ValueError("different mixed turn coverage")
    return changes


def audit(ref,first,modes):
    import ordered_clock_audit as clock
    live=host.BUILD/(LIVE+"-26")
    full=parse((live/"raster.log").read_text(),first)
    windows=DTM_CLOCKS if first==DTM_TURN else (first,)
    files=[host.BUILD/LIVE,REPLAY,live/"raster.log",*(ROOT/f"{w}.log" for w in windows)]
    raw={}
    keys={}
    controls={}
    for mode in modes[1:]:
        path=ROOT/f"{first}-{mode}.txt"
        raw[mode]=parse(path.read_text(),first)
        files.append(path)
        for w in windows:
            journal=check_ordered_host.clock_file(REPLAY,ref,mode,w,first)
            files.append(journal)
            r=clock.decode(journal.read_bytes(),w,mode,period=1)
            count=match_clock(raw[mode],r)
            if first==DTM_TURN:
                keys.setdefault(mode,{})[w]=count
                if mode==26: controls[w]=r
                else:
                    clock.matched(controls[w],r)
                    clock.matched(r,controls[w])
            else:
                keys[mode]=count
    result=compare(full,raw[26],first)
    if first==DTM_TURN:
        replay_checks(ref,windows,modes,files)
        result["promotions"]=compare_turn(full,raw)
    result.update(capture=ref.name,clock_rasters=keys,
                  hashes={str(p.relative_to(host.BUILD)):file_hash(p) for p in files})
    save_audit(ROOT/f"{first}.json",result)
    if first==DTM_TURN:
        rows={m:[{k:r[k] for k in ("field","serial","index","prims","setups","flags","signature")}
                 for r in data if any(f<=r["field"]<f+8 for f in DTM_CLOCKS)] for m,data in raw.items()}
        save_audit(ref/"dtm-bridge-v1.json",dict(summary=result,stream=json.loads((ref/"run.json").read_text())["stream"],
                                                draws=rows))
    print(result,flush=True)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare",action="store_true")
    parser.add_argument("--capture",type=Path,default=ORIGINAL)
    args=parser.parse_args()
    if args.prepare: prepare()
    run(args.capture)
