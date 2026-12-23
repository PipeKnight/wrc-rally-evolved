"""Compare every World Tour lighting dispatch to run_fast without duplicating GIF delivery."""
import argparse
from collections import Counter
import json
from pathlib import Path

import pilot_rig
from pilot_manifest import build_inputs,file_hash
from profile_frontend import once
from rig_report import records
from timing_report import report


KEYS={"1D10":"007ACDE9EEAA5056","2410":"F2B7FD5E9106CC15",
      "2428":"860C318C959A57F5","2A90":"12A1334E9D068822"}


def generate(base,out):
    pilot_rig.generate(base,out)
    vu=(base/"vu_micro.cpp").read_text()
    vu=once(vu,"bool g_reference_dry = false;",r"""bool g_reference_dry = false;
struct LightingRun {
    std::uint32_t field,entry;
    std::uint64_t key;
    unsigned calls,kicks,cached,slow,regs,mem,at_kick,chain;
};
struct LightingShadow {
    struct Kick { std::uint32_t address; std::uint8_t data[16384]; };
    std::vector<Kick> kicks;
    size_t cursor=0;
    LightingRun* active=nullptr;
    std::map<std::pair<unsigned,unsigned>,LightingRun> rows;
    Vu0Regs after;
    std::uint8_t mem[16384];
    bool invalid=false;
    void kick(std::uint32_t address,const std::uint8_t* data){
        if(!active) return;
        if(g_reference_dry){
            if(kicks.size()>=1024){ invalid=true; return; }
            auto& k=kicks.emplace_back();
            k.address=address;
            std::memcpy(k.data,data,sizeof k.data);
        }else{
            ++active->kicks;
            if(cursor>=kicks.size() || kicks[cursor].address!=address ||
                std::memcmp(kicks[cursor].data,data,16384)) ++active->at_kick;
            ++cursor;
        }
    }
} lighting;""")
    vu=once(vu,"    if (g_reference_dry) return;",
            "    lighting.kick(address,u.data);\n    if (g_reference_dry) return;")
    anchor="void interpret(int unit, std::uint32_t pc) {"
    vu=once(vu,anchor,r"""static void shadow_begin(std::uint64_t key,bool cached){
    const auto pc=g_vu1_entry;
    if(!toca_efu_program(g_vu1_code,pc)) return;
    if(lighting.active || g_reference_dry || g_capture || g_chained>=0 || !toca_efu_enabled()){
        lighting.invalid=true;
        return;
    }
    const auto field=unsigned(frame_count()/100*100);
    auto& row=lighting.rows[{field,pc}];
    if(row.calls && row.key!=key) lighting.invalid=true;
    row.field=field; row.entry=pc; row.key=key;
    ++row.calls;
    ++(cached ? row.cached : row.slow);
    lighting.kicks.clear();
    lighting.cursor=0;
    lighting.active=&row;
    Vu0Regs before;
    std::uint8_t mem[16384];
    std::memcpy(&before,&g_vu1,sizeof before);
    std::memcpy(mem,g_vu1_mem,sizeof mem);
    g_reference_dry=true;
    run_fast(1,pc);
    g_reference_dry=false;
    std::memcpy(&lighting.after,&g_vu1,sizeof lighting.after);
    std::memcpy(lighting.mem,g_vu1_mem,sizeof lighting.mem);
    std::memcpy(&g_vu1,&before,sizeof before);
    std::memcpy(g_vu1_mem,mem,sizeof mem);
}
static void shadow_end(){
    auto* r=lighting.active;
    if(!r) return;
    r->regs+=std::memcmp(&lighting.after,&g_vu1,sizeof lighting.after)!=0;
    r->mem+=std::memcmp(lighting.mem,g_vu1_mem,sizeof lighting.mem)!=0;
    r->at_kick+=lighting.cursor!=lighting.kicks.size();
    r->chain+=g_chained>=0;
    lighting.active=nullptr;
}
void shadow_report(){
    for(const auto& item:lighting.rows){
        const auto& r=item.second;
        std::fprintf(stderr,"[vu-shadow] field=%u pc=%04X key=%016llX calls=%u kicks=%u cached=%u slow=%u regs=%u mem=%u at_kick=%u chain=%u invalid=%d\n",
            r.field,r.entry,(unsigned long long)r.key,r.calls,r.kicks,r.cached,r.slow,r.regs,r.mem,
            r.at_kick,r.chain,int(lighting.invalid || lighting.active || g_reference_dry));
    }
}
"""+anchor)
    for space,key,cached in ((" "*16,"e.key","true"),(" "*12,"g_entries[g_vu1_entry>>3].key","false")):
        anchor="\n"+space+"g_vu1_entry = pc & 16383u;"
        vu=once(vu,anchor,anchor+"\n"+space+f"shadow_begin({key},{cached});")
    anchor="        if (g_chained < 0) break;"
    vu=once(vu,anchor,"        shadow_end();\n"+anchor)
    (out/"vu_micro.cpp").write_text("#include <map>\n"+vu)
    host=out/"game.cpp"
    anchor='    if(probeEnv && !rig::finish()) return "Invalid rig output";'
    host.write_text("namespace ps2::vu { void shadow_report(); }\n"+
                    once(host.read_text(),anchor,anchor+"\n    if(probeEnv) ps2::vu::shadow_report();"))


def audit(path,reference):
    m,rows,_,_=records(path)
    ref,expected,_,_=records(reference)
    apk=path.parent/"private-controls/joint/toca3-vu-shadow.apk"
    if (m["variant"]!="vu-shadow" or ref["variant"] not in ("rig","vu-probe")
            or m["game"]!="toca3" or not m.get("joint_vu") or not ref.get("joint_vu")
            or file_hash(apk)!=m["apk"] or m["observed"]["state"]!="loaded frame 5100"
            or build_inputs(apk,"toca3",None)["libpilot_sha256"]!=m["inputs"]["libpilot_sha256"]
            or any(m[k]!=ref[k] for k in ("observed","route","route_id","command","scale","surface","audio"))
            or any(m["inputs"][k]!=ref["inputs"][k] for k in ("initial_state_sha256","staged_archives_sha256"))):
        raise ValueError("unmatched shadow APK or World Tour control")
    def wire(p):
        return [s.split()[::2] for s in (p/"rig-polls.txt").read_text().splitlines()]
    def shots(p):
        return {f.name:file_hash(f) for f in p.glob("test-*.png")}
    limit=m["route"]["limit"]
    if (list(rows)!=list(range(5101,limit+1)) or rows.keys()!=expected.keys()
            or any(r[4]!=expected[f][4] or r[6:10]!=expected[f][6:10] for f,r in rows.items())
            or wire(path)!=wire(reference) or len(wire(path))!=len(rows)
            or shots(path)!=shots(reference) or len(shots(path))!=len(rows)//50):
        raise ValueError("shadow execution changed steering, images or guest time")
    lines=(path/"runtime-waits.txt").read_text(errors="replace").splitlines()
    lib=m["inputs"]["staged_archives_sha256"]["arm64-v8a-toca3-vu-joint.a"]
    if lines.count("[vu-joint] sha256="+lib)!=1: raise ValueError("missing compiled archive")
    start=m["route"]["start"]
    counts=Counter()
    measured=Counter()
    calls={}
    for line in lines:
        if not line.startswith("[vu-shadow] "): continue
        fields=dict(x.split("=") for x in line.split()[1:])
        pc=fields.pop("pc")
        if KEYS[pc]!=fields.pop("key"): raise ValueError("different lighting program")
        row={k:int(v) for k,v in fields.items()}
        f=row.pop("field")
        if ((f,pc) in calls or f not in range(5100,limit,100) or not row["calls"]
                or row["calls"]!=row["cached"]+row["slow"] or row["kicks"]!=row["calls"]
                or any(row[k] for k in ("regs","mem","at_kick","chain","invalid"))):
            raise ValueError(line)
        calls[f,pc]=row["calls"]
        counts.update(row)
        if f>=start: measured.update(row)
    if {pc for f,pc in calls}!=KEYS.keys() or {f for f,pc in calls}!=set(range(5100,limit,100)):
        raise ValueError("incomplete lighting coverage")
    if ref["variant"]=="vu-probe":
        prior=Counter()
        for line in (reference/"vu-programs.txt").read_text().splitlines():
            f,pc,key,miss,chain,bound,registered,efu,timed,n,*_=map(int,line.split())
            if efu and timed: prior[f,f"{pc:04X}"]+=n
        if prior!={k:v for k,v in calls.items() if k[0]>=start}: raise ValueError("different lighting counts")
    def misses(p):
        data=(p/"timing.log").read_text().splitlines()
        return [report(data,f,f+100)["vu1_interpreted"] for f in range(start,limit,100)]
    if misses(path)!=misses(reference): raise ValueError("fallback count changed")
    result=dict(reference=reference.name,apk=m["apk"],lib=lib,images=len(shots(path)),
                fields=len(rows),total=counts,measured=measured,misses=misses(path),
                calls={f"{f}/{pc}":v for (f,pc),v in calls.items()})
    (path/"shadow-audit.json").write_text(json.dumps(result,indent=2)+"\n")
    print(path.name,reference.name,counts,measured,flush=True)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("reference",type=Path)
    parser.add_argument("game",nargs="?")
    parser.add_argument("mode",nargs="?")
    args=parser.parse_args()
    if args.game=="toca3" and args.mode=="audit": generate(args.path,args.reference)
    elif not args.game: audit(args.path,args.reference)
    else: parser.error("unexpected shadow build")
