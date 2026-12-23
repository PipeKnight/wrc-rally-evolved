"""Serialized private capture, headless validation and optional local GS timing."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import mean, median
import subprocess
import sys
import time

from pilot_manifest import device, file_hash, observed
from pilot_gs import DTM_CLOCKS,DTM_TURN,TOUR_MIXED,TOUR_OVERLAY,WINDOWS,window
from run_pilot import HERE, REPOS
from verify_install import check


def receipt(text,mode):
    rows=[line for line in text.splitlines() if line.startswith("[gs-stream] ")]
    if len(rows)!=1 or "[gs-error]" in text:
        raise ValueError([line for line in text.splitlines() if line.startswith("[gs-")][-4:])
    values=dict(kv.split("=") for kv in rows[0].split()[1:])
    if values.pop("mode")!=mode or values.get("invalid")!="0": raise ValueError(rows)
    return {k:int(v) for k,v in values.items()}


def ring_fields(lines,mode,totals,*,clio_end=None):
    """Audit the original epochs and actual palette-bearing submits independently."""
    rows=[list(map(int,line.split()[1:])) for line in lines if line.startswith("[ring-field] ")]
    if not rows: raise ValueError("missing palette ring journal")
    first=rows[0][0]
    if clio_end is not None:
        if first!=7100 or mode!=47 or not 7300<=clio_end<=90000:
            raise ValueError("wrong Clio Cup epoch range")
        n=clio_end-first
    else:
        n={5476:104,6096:104,5400:1000}.get(first)
    if len(rows)!=n: raise ValueError("incomplete palette ring interval")
    blocks=[0]*10
    work=[]
    for expected,row in enumerate(rows,first):
        f,loads,commands,cuts,deferred,submits,batches,prims,jobs,words=row
        if (f!=expected or not 0<commands<=loads or cuts!=(loads-1)//2046 or
                not 0<=deferred<=cuts or mode not in RING_CONTROL and deferred or submits!=1+cuts-deferred or
                not 0<batches<=prims or not 0<=jobs<=words or bool(jobs)!=bool(words)):
            raise ValueError(f"{expected}: invalid palette, draw or decode work")
        if clio_end is None: blocks[(f-5400)//100]+=deferred
        work.append([f,loads,commands,cuts,batches,prims,jobs,words])
    for i,k in enumerate(("loads","commands","cuts","deferred"),1):
        total=sum(r[i] for r in rows)
        if total>totals[k] or (n==104 or clio_end is not None) and total!=totals[k]:
            raise ValueError("ring totals disagree with the per-field journal")
    if clio_end is None and blocks!=[totals[f"f{f}"] for f in range(5400,6400,100)]:
        raise ValueError("misplaced deferred palette cut")
    return dict(first=first,count=n,jobs=sum(r[8] for r in rows),words=sum(r[9] for r in rows),
                sha256=hashlib.sha256(json.dumps(work,separators=(",",":")).encode()).hexdigest())


SPRITE_CONTROL={37:26,38:34,39:15}
UPLOAD_CONTROL={40:26,41:34,42:15}
FEEDBACK_CONTROL={43:26,44:34,45:15}
PREFIX_CONTROL={46:26}
TOUR_CONTROL={47:15}
CLUT_CONTROL={48:15}
SWEEP_CONTROL={49:26}
COLUMN_CONTROL={50:15}
LANE_CONTROL={51:26,52:15}
INSET_CONTROL={53:26,54:15}
OVERLAY_CONTROL={55:26,56:15}
TOUR_JOIN={57:47}
FEEDBACK_PREFIX={58:43}
FEEDBACK_JOIN={59:43}
FEEDBACK_V17={**FEEDBACK_PREFIX,**FEEDBACK_JOIN}
FEEDBACK_INSET={60:43}
TOUR_RING={61:47}
RAW_CONTROL={62:26}
DUAL_CONTROL={63:26}
RING_CONTROL={36:15,**TOUR_RING}
FEEDBACK_TRIALS={**FEEDBACK_V17,**FEEDBACK_INSET}
INSET_MODES={**INSET_CONTROL,**FEEDBACK_INSET}
INCREMENTS={**TOUR_JOIN,**FEEDBACK_TRIALS,**TOUR_RING}
TOUR_MODES=TOUR_CONTROL.keys() | TOUR_JOIN.keys() | TOUR_RING.keys()
UPLOAD_MODES={**UPLOAD_CONTROL,**TOUR_JOIN,**FEEDBACK_JOIN}
SUBSTITUTIONS={**LANE_CONTROL,**INSET_CONTROL,**OVERLAY_CONTROL,**RAW_CONTROL,**DUAL_CONTROL}
WORLD_CONTROL={**TOUR_CONTROL,**TOUR_JOIN,**TOUR_RING,**CLUT_CONTROL,**COLUMN_CONTROL,**{m:b for m,b in SUBSTITUTIONS.items() if b==15}}
DTM_CONTROL={**SWEEP_CONTROL,**{m:b for m,b in SUBSTITUTIONS.items() if b==26}}
PROMOTION_CONTROL={**FEEDBACK_CONTROL,**PREFIX_CONTROL,**TOUR_CONTROL}
MATCHED_CONTROL={**SPRITE_CONTROL,**UPLOAD_MODES,**FEEDBACK_PREFIX,**FEEDBACK_INSET,**PROMOTION_CONTROL,**CLUT_CONTROL,**SWEEP_CONTROL,**COLUMN_CONTROL,**SUBSTITUTIONS,**TOUR_RING}
TOCA3_TRIALS={m for m,b in MATCHED_CONTROL.items() if b in (15,47)}
MATCHED_SUITE={mode:suite for suite,group in ((4,SPRITE_CONTROL),(5,UPLOAD_CONTROL),(6,FEEDBACK_CONTROL),
                                             (7,PREFIX_CONTROL),(8,TOUR_CONTROL),(9,CLUT_CONTROL),(10,SWEEP_CONTROL),
                                             (11,COLUMN_CONTROL),(12,LANE_CONTROL),(13,INSET_CONTROL),(14,OVERLAY_CONTROL),
                                             (16,TOUR_JOIN),(17,FEEDBACK_V17),(18,FEEDBACK_INSET),(20,TOUR_RING),
                                             (21,RAW_CONTROL),(22,DUAL_CONTROL))
               for mode in group}
TILE_CONTROL={**SWEEP_CONTROL,**COLUMN_CONTROL,**SUBSTITUTIONS}
TILE_SUITE=15
COLUMN_SUITE=19
LATEST_SUITE=22


def matched_suite(mode,suite):
    """Keep serial clocks and the first threaded v15 clocks readable."""
    return (suite==MATCHED_SUITE[mode] or mode in TILE_CONTROL and MATCHED_SUITE[mode]<TILE_SUITE and suite==TILE_SUITE or
            mode in COLUMN_CONTROL and suite==COLUMN_SUITE)


def device_suite(mode):
    """A serial-only tile experiment cannot qualify a threaded device run."""
    if mode in COLUMN_CONTROL: return COLUMN_SUITE
    return max(TILE_SUITE,MATCHED_SUITE[mode]) if mode in TILE_CONTROL else MATCHED_SUITE[mode]


def sweep_population(fields):
    return dict(batches=fields,prims=16*fields,pages=128*fields)


def lane_population(first):
    # Independent COL1 counts. The straight finish tape includes six
    # 20-column draws which do not occur on the steering tape.
    batches,depth,blend,blocks={
        8700:(208,6656,2496,625664),5480:(208,3328,2912,535808),6100:(208,3328,2644,520800),
        "toca2":(3400,108800,41588,10290240),"toca3":(2600,41600,34488,6590528),
        "micro":(4,96,48,11040),
    }[first]
    return dict(batches=batches,prims=depth+blend,depth=depth,blend=blend,blocks=blocks)


def inset_population(first):
    batches,prims,setups,tiles,entries={
        8700:(624,82478,16947,24739,155309),5480:(520,86137,20310,21289,146879),
        9350:(624,58148,6826,27514,134792),
        6100:(536,82877,22041,20200,128326),"toca2":(10041,1333034,221859,409730,2392901),
        "toca3":(6591,1209087,323133,274434,2138981),"micro":(6,6,6,1536,1536),
    }[first]
    return dict(batches=batches,prims=prims,setups=setups,tiles=tiles,entries=entries)


def overlay_population(first):
    batches,prims,setups,tiles,entries={
        8700:(104,29772,1645,425984,982047),5480:(104,19407,2623,372736,400876),
        6100:(100,15511,1845,358400,382009),"toca2":(1700,402824,24009,6963200,15536080),
        "toca3":(1126,226543,35380,4035584,4416718),"micro":(2,160,4,7680,7808),
    }[first]
    return dict(batches=batches,prims=prims,setups=setups,tiles=tiles,entries=entries)


def raw_population(first):
    # RAW1 physical lists, after triangle half-plane rejection.
    batches,prims,sprites,setups,tiles,entries={
        8700:(104,3799,1248,819,194818,199366),
        "toca2":(1407,54470,16893,10076,2643240,2702815),
        "micro":(2,32,24,4,3746,3752),
    }[first]
    return dict(batches=batches,prims=prims,sprites=sprites,setups=setups,tiles=tiles,entries=entries)


def dual_population(first):
    # DUL1: retain the mixed checkpoint draw on the general shader.
    batches,prims,setups={8700:(104,61896,2941),"toca2":(1699,980821,41620),"micro":(2,64,4)}[first]
    return dict(batches=batches,prims=prims,setups=setups)


def palette_coverage(arms):
    """Preserve each experiment's original raster, palette and decode work."""
    for mode,control in (SUBSTITUTIONS|FEEDBACK_INSET).items():
        if mode not in arms: continue
        base=arms.get(control,{})
        tag,selected={12:("lanes",4),13:("inset",6),14:("overlay",2),18:("inset",6),
                      21:("raw",2),22:("dual",2)}[MATCHED_SUITE[mode]]
        if ("upload" not in base or ("ring" in base)!=(control==15) or
                mode in FEEDBACK_INSET and not {"feedback","specialized","decode"}<=base.keys()):
            raise ValueError(f"missing {tag} control")
        changes={"counters":dict(base["counters"],mode=mode),tag:arms[mode][tag]}
        test=tag+"_test"
        if test in base: changes[test]=dict(base[test],selected=selected)
        if arms[mode]!=dict(base,**changes):
            raise ValueError(f"{tag} substitution changed another path")
    for mode,control in COLUMN_CONTROL.items():
        if mode not in arms: continue
        if control not in arms or "ring" not in arms[control] or "upload" not in arms[control]:
            raise ValueError("missing World Tour column control")
        base=arms[control]
        changes=dict(counters=dict(base["counters"],mode=mode),columns=arms[mode]["columns"])
        if "columns_test" in base:
            changes["columns_test"]=dict(base["columns_test"],selected=3 if "column_tie" in base else 2)
        if "column_tie" in base:
            red=arms[mode].get("column_tie",{}).get("red")
            if red not in (122,123) or base["column_tie"]["red"] not in (122,123):
                raise ValueError("unexpected column rounding tie")
            changes["column_tie"]=dict(base["column_tie"],red=red)
        if "column_rgb" in base:
            if "column_rgb" not in arms[mode]: raise ValueError("missing matching column RGB differential")
            changes["column_rgb"]=arms[mode]["column_rgb"]
        if arms[mode]!=dict(base,**changes):
            raise ValueError("column substitution changed another path")
    for mode,control in SWEEP_CONTROL.items():
        if mode not in arms: continue
        if control not in arms or "upload" not in arms[control]:
            raise ValueError("missing DTM sweep control")
        base=arms[control]
        changes=dict(counters=dict(base["counters"],mode=mode),sweep=arms[mode]["sweep"])
        if "sweep_test" in base:
            changes["sweep_test"]=dict(base["sweep_test"],pages=36)
        if arms[mode]!=dict(base,**changes):
            raise ValueError("page sweep changed another path")
    for mode,control in CLUT_CONTROL.items():
        if mode not in arms: continue
        if control not in arms or "ring" not in arms[control] or "upload" not in arms[control]:
            raise ValueError("missing World Tour CLUT control")
        base=arms[control]
        counts=arms[mode]["palette"]
        allowed=dict(counters=dict(base["counters"],mode=mode),palette=counts)
        if "inherit" in base:
            allowed["inherit"]=dict(base["inherit"],groups=4101)
        if (counts["loads"]+counts["fallback"]!=base["ring"]["loads"] or
                arms[mode]!=dict(base,**allowed)):
            raise ValueError("CLUT grouping changed the World Tour workload")
    for mode,control in PROMOTION_CONTROL.items():
        if mode not in arms: continue
        if control not in arms and any(m in arms and mode==b for m,b in INCREMENTS.items()): continue
        if control not in arms or "upload" not in arms[control]:
            raise ValueError("missing decoded feedback control")
        base=arms[control]
        b=base["batches"]
        tag="feedback" if mode in FEEDBACK_CONTROL else "prefix"
        counts=arms[mode][tag]
        n=counts["batches"]
        adjusted=dict(b,eligible=b["eligible"]+n,selected=b["selected"]+counts["prims"],texture=b["texture"]-n)
        expected={tag:counts}
        if mode in TOUR_CONTROL:
            expected["tour"]=arms[mode]["tour"]
            if "tour_test" in base:
                if base["tour_test"]["selected"]: raise ValueError("unexpected control specialization")
                expected["tour_test"]=dict(base["tour_test"],selected=65)
        # A micro receipt also states which positive case took the new path.
        # The adversarial samples, comparisons and all negative cases stay equal.
        test=tag+"_test"
        if test in base:
            field,value=("sprites",128) if tag=="prefix" else ("promoted",2)
            if base[test][field]!=0: raise ValueError("unexpected promotion in the control")
            expected[test]=dict(base[test],**{field:value})
        if adjusted["texture"]<0 or arms[mode]!=dict(base,counters=dict(base["counters"],mode=mode),
                                                    batches=adjusted,**expected):
            raise ValueError("feedback must promote only complete texture-vetoed batches")
    if 43 in arms and 44 in arms and arms[43]["feedback"]!=arms[44]["feedback"]:
        raise ValueError("palette width changed feedback selection")
    for mode,control in FEEDBACK_PREFIX.items():
        if mode not in arms: continue
        base=arms.get(control,{})
        if not {"feedback","upload","specialized","decode"}<=base.keys():
            raise ValueError("missing decoded feedback control")
        subset=arms[mode]["prefix"]
        changes=dict(counters=dict(base["counters"],mode=mode),prefix=subset)
        if "prefix_test" in base: changes["prefix_test"]=dict(base["prefix_test"],sprites=128)
        if (subset["batches"]>base["feedback"]["ct32"] or subset["prims"]>base["feedback"]["prims"]
                or arms[mode]!=dict(base,**changes)):
            raise ValueError("prefix changed the underlying feedback population")
    for mode,control in UPLOAD_MODES.items():
        if mode not in arms: continue
        if control not in arms or "upload" not in arms[control]:
            raise ValueError("missing upload control")
        base=arms[control]
        joined=arms[mode]["upload"]["joined"]
        changes=dict(counters=dict(base["counters"],mode=mode),upload=dict(base["upload"],joined=joined))
        if "upload_test" in base:
            if base["upload_test"]["joined"] or joined!=3: raise ValueError("unexpected micro upload reduction")
            changes["upload_test"]=dict(base["upload_test"],joined=3)
        if (not joined or base["upload"]["joined"] or mode in TOUR_JOIN and not {"tour","prefix","ring"}<=base.keys()
                or mode in FEEDBACK_JOIN and "feedback" not in base
                or arms[mode]!=dict(base,**changes)):
            raise ValueError("different source uploads, raster, decode or CLUT work")
    for mode,control in SPRITE_CONTROL.items():
        if mode not in arms: continue
        if control not in arms: raise ValueError("missing sprite control")
        base=arms[control]
        counts=arms[mode]["sprite16"]
        if arms[mode]!=dict(base,counters=dict(base["counters"],mode=mode),sprite16=counts):
            raise ValueError("sprite substitution changed another path")
    if 37 in arms and 38 in arms and arms[37]["sprite16"]!=arms[38]["sprite16"]:
        raise ValueError("palette width changed sprite selection")
    for mode,control in RING_CONTROL.items():
        if mode not in arms: continue
        base=arms.get(control,{})
        if "ring" not in base or mode in TOUR_RING and not {"tour","prefix","upload"}<=base.keys():
            raise ValueError(f"the ring experiment needs instrumented mode {control}")
        ring=arms[mode]["ring"]
        if (arms[mode]!=dict(base,counters=dict(base["counters"],mode=mode),ring=ring) or
                any(ring[k]!=base["ring"][k] for k in ("loads","commands","cuts"))):
            raise ValueError(f"unmatched mode {control} workload or palette epochs")
    for mode in (34,35):
        if mode not in arms: continue
        if mode==34 and any(MATCHED_CONTROL.get(i)==34 for i in arms) and 26 not in arms: continue
        if 26 not in arms: raise ValueError("the palette experiment needs mode 26")
        base=arms[26]
        counts=arms[mode]["palette"]
        expected=dict(base,counters=dict(base["counters"],mode=mode),palette=counts)
        if arms[mode]!=expected or (mode==35 and counts["loads"]<=counts["groups"]):
            raise ValueError("unmatched mode 26 workload or no palette grouping")
    if 34 in arms and 35 in arms and any(arms[34]["palette"][k]!=arms[35]["palette"][k]
                                        for k in ("loads","fallback")):
        raise ValueError("different source palette loads")


def ordered_receipt(text,mode,*,suite=None,clio_end=None):
    if clio_end is not None and (mode!=47 or "[micro]" in text or "[gs-stream]" in text):
        raise ValueError("Clio epochs require a dedicated mode 47 drive")
    indexed_mode=28<=mode<=33
    if "[column-rgb" in text and ("[micro]" not in text or text.count("[column-rgb")!=1 or
                                   "[column-rgb-v2] " not in text or "[ordered-suite]" not in text):
        raise ValueError("misplaced column RGB differential")
    def row(tag):
        line,=[v for v in text.splitlines() if v.startswith(tag+" ")]
        parts=line.split()[1:]
        data={k:int(v) for k,v in (s.split("=") for s in parts)}
        if len(data)!=len(parts): raise ValueError("duplicate ordered counter: "+tag)
        return data
    t=row("[ordered]")
    if (t["mode"]!=mode or t["calls"]!=sum(t[k] for k in ("accepted","format","partial","unsupported","forced"))
            or t["kicks"]!=t["culled"]+t["sent"] or t["vertices"]<t["kicks"]+t["adc"]
            or bool(t["forced"])!=(mode==4) or bool(t["accepted"])!=(mode not in (0,2,4))
            or bool(t["sent"])!=bool(t["accepted"])):
        raise ValueError(f"unverified ordered path: {t}")
    info=dict(counters=t,device=row("[ordered-device]"))
    if mode>=7 or "[ordered-gpu]" in text:
        b=row("[ordered-gpu]")
        if (b["batches"]!=sum(b[k] for k in ("eligible","bounds","alias","texture"))+b.get("kind",0)+b.get("state",0)
                or bool(b["selected"])!=(mode in (7,8,10,11,12) or 14<=mode<=max(MATCHED_CONTROL)) or b["selected"]>b["prims"]):
            raise ValueError(f"unverified GPU path: {b}")
        info["batches"]=b
    if mode>=9:
        info["shader"]=row("[ordered-shader]")
        if info["shader"]!=dict(lean=int(mode>=10 and mode!=13),trusted=int(mode!=13),
                               tile=16 if mode==13 else 8,precise=1):
            raise ValueError("unexpected shader controls")
    if mode==36 or mode in TOCA3_TRIALS or "[ordered-ring]" in text:
        r=row("[ordered-ring]")
        blocks=[] if clio_end is not None else [f"f{f}" for f in range(5400,6400,100)]
        if (mode not in (15,36) and mode not in TOCA3_TRIALS or set(r)!={"loads","commands","cuts","deferred",*blocks} or
                min(r.values())<0 or not 0<r["commands"]<=r["loads"] or
                not sum(r[f] for f in blocks)<=r["deferred"]<=r["cuts"]<=r["loads"]//2046 or
                mode not in RING_CONTROL and r["deferred"]):
            raise ValueError("invalid palette epoch accounting")
        if "[micro]" in text and row("[ring-test]")!=dict(loads=4097,draws=3,cuts=2,deferred=int(mode in RING_CONTROL),invalid=0):
            raise ValueError("missing ring generation or forced submit checks")
        if "[ring-field]" in text or ("[micro]" not in text and
                (mode in TOCA3_TRIALS or mode==36 and "[gs-stream] mode=" not in text)):
            info["epochs"]=ring_fields(text.splitlines(),mode,r,clio_end=clio_end)
        info["ring"]=r
    elif "[ring-field]" in text:
        raise ValueError("unexpected World Tour ring journal")
    if MATCHED_SUITE.get(mode,0)>=5 or "[ordered-upload]" in text:
        counts=row("[ordered-upload]")
        if (set(counts)!={"commands","records","pixels","squares","linear","joined","wraps"} or
                not 0<=counts["wraps"]<=counts["commands"] or
                not 0<counts["commands"]<=counts["records"]<=counts["pixels"] or
                not 0<=counts["joined"]<counts["commands"]-counts["linear"]<=counts["squares"] or
                counts["linear"]<0 or bool(counts["joined"])!=(mode in UPLOAD_MODES)):
            raise ValueError("invalid upload groups")
        info["upload"]=counts
    if mode in (17,18,20,23,24,26) or MATCHED_CONTROL.get(mode) in (26,34,43) or 28<=mode<=35:
        specialized=row("[ordered-base]")
        if not (0<specialized["batches"]<=b["eligible"] and 0<specialized["prims"]<=b["selected"]):
            raise ValueError("unused or invalid level-zero specialization")
        if "[micro]" in text and "[material-test] cases=4 comparisons=1 words=1048576 specialized=4 invalid=0" not in text.splitlines():
            raise ValueError("missing modulate or filter checks")
        info["specialized"]=specialized
    if indexed_mode:
        indexed=row("[ordered-indexed]")
        if not (0<indexed["batches"]<=b["eligible"]-specialized["batches"] and
                indexed["batches"]<=indexed["prims"]<=b["selected"]-specialized["prims"]):
            raise ValueError("invalid indexed material coverage")
        info["indexed"]=indexed
    elif "[ordered-indexed]" in text:
        raise ValueError("unexpected indexed specialization")
    if mode in (32,33):
        solid=row("[ordered-solid]")
        if (not 0<solid["batches"]<=b["eligible"]-specialized["batches"]-indexed["batches"] or
                not solid["batches"]<=solid["prims"]<=b["selected"]-specialized["prims"]-indexed["prims"]):
            raise ValueError("invalid untextured coverage")
        info["solid"]=solid
    if mode in SPRITE_CONTROL:
        counts=row("[ordered-sprite16]")
        if (set(counts)!={"batches","prims","depth","blend","snapshot"} or
                not 0<counts["batches"]<=counts["prims"] or not 0<=counts["snapshot"]<=counts["batches"] or
                not 0<counts["depth"]<=counts["prims"] or not 0<counts["blend"]<=counts["prims"]):
            raise ValueError("invalid masked sprite coverage")
        info["sprite16"]=counts
    elif "[ordered-sprite16]" in text:
        raise ValueError("unexpected masked sprite substitution")
    if mode in SWEEP_CONTROL:
        counts=row("[ordered-sweep]")
        if (set(counts)!={"batches","prims","pages"} or
                not 0<counts["batches"]<=b["eligible"]-specialized["batches"] or
                not 2*counts["batches"]<=counts["prims"]<=b["selected"]-specialized["prims"] or
                counts["prims"]%2 or not counts["prims"]//2<=counts["pages"]<=256*counts["batches"]):
            raise ValueError("invalid page sweep coverage")
        info["sweep"]=counts
    elif "[ordered-sweep]" in text:
        raise ValueError("unexpected page sweep")
    if mode in COLUMN_CONTROL:
        counts=row("[ordered-columns]")
        if (set(counts)!={"batches","prims","double"} or not 0<=counts["double"]<=counts["batches"] or
                not 0<counts["batches"]<=b["batches"]-b["eligible"] or
                counts["prims"]!=16*(counts["batches"]+counts["double"])):
            raise ValueError("invalid World Tour column population")
        info["columns"]=counts
    elif "[ordered-columns]" in text:
        raise ValueError("unexpected column substitution")
    for tag,group,population in (("lanes",LANE_CONTROL,lane_population),("inset",INSET_MODES,inset_population),
                                 ("overlay",OVERLAY_CONTROL,overlay_population),("raw",RAW_CONTROL,raw_population),
                                 ("dual",DUAL_CONTROL,dual_population)):
        label=f"[ordered-{tag}]"
        if mode in group:
            counts=row(label)
            keys=(8700,"toca2") if group[mode]==26 else (5480,6100,"toca3")
            if mode in FEEDBACK_INSET: keys=(8700,9350,"toca2")
            if counts not in [population(k) for k in (("micro",) if "[micro]" in text else keys)]:
                raise ValueError(f"invalid {tag} coverage")
            info[tag]=counts
        elif label in text:
            raise ValueError(f"unexpected {tag} substitution")
    if mode in FEEDBACK_CONTROL or mode in FEEDBACK_TRIALS:
        counts=row("[ordered-feedback]")
        if (set(counts)!={"batches","prims","t8h","ct32"} or
                not 0<counts["batches"]<=counts["prims"]<=b["selected"] or
                not 0<=counts["ct32"]<=counts["batches"]<=b["eligible"] or
                not 0<counts["t8h"]<=counts["batches"]<=counts["ct32"]+counts["t8h"]):
            raise ValueError("invalid decoded feedback coverage")
        info["feedback"]=counts
    elif "[ordered-feedback]" in text:
        raise ValueError("unexpected feedback promotion")
    if mode in TOUR_MODES:
        tour=row("[ordered-tour]")
        if (set(tour)!={"batches","prims","promoted","mixed_prims","sprites"} or
                not 0<65*tour["batches"]<=tour["prims"]<=b["selected"]):
            raise ValueError("invalid tour triangle coverage")
        info["tour"]=dict(batches=tour["batches"],prims=tour["prims"])
    elif "[ordered-tour]" in text:
        raise ValueError("unexpected tour substitution")
    if mode not in PREFIX_CONTROL and mode not in FEEDBACK_PREFIX and "[ordered-prefix]" in text:
        raise ValueError("unexpected prefix promotion")
    if mode in PREFIX_CONTROL or mode in TOUR_MODES or mode in FEEDBACK_PREFIX:
        if mode in TOUR_MODES:
            counts=dict(batches=tour["promoted"],prims=tour["mixed_prims"],sprites=tour["sprites"])
            plain=info["tour"]
        else:
            counts=row("[ordered-prefix]")
            plain=info["specialized"]
        if (set(counts)!={"batches","prims","sprites"} or
                not 0<=counts["batches"]<=counts["sprites"]<=counts["prims"]-counts["batches"] or
                counts["prims"]>b["selected"]-plain["prims"] or
                counts["batches"]>b["eligible"]-plain["batches"] or
                counts["prims"]<65*counts["batches"] or bool(counts["batches"])!=bool(counts["prims"])):
            raise ValueError("invalid decoded prefix coverage")
        info["prefix"]=counts
    if "[micro]" in text and (mode>=28 or "[indexed-test]" in text):
        if row("[indexed-test]")!=dict(cases=10,comparisons=1,words=1048576,specialized=8 if indexed_mode else 0,invalid=0):
            raise ValueError("missing indexed mip, mask, blend or fallback checks")
    if suite is not None or any(k in text for k in ("[lod-test]","[mixed-test]","[ordered-suite]")) or (
            mode>=31 and "[micro]" in text):
        version=row("[ordered-suite]")
        if (version not in [dict(version=i) for i in range(2,LATEST_SUITE+1)] or
                suite is not None and version["version"]!=suite or mode>=31 and version["version"]<3 or
                version["version"]<MATCHED_SUITE.get(mode,0)):
            raise ValueError("incorrect driver suite")
        lod=row("[lod-test]")
        if ("[micro]" not in text or
                lod!=dict(samples=512,passed=342,switches=5,comparisons=2,words=1048576,
                          specialized=514 if indexed_mode else 0,invalid=0)):
            raise ValueError("missing LOD, wrap or pipeline transition checks")
        info["lod"]=lod
        if version["version"]>=3:
            mixed=row("[mixed-test]")
            if mixed!=dict(cases=50,comparisons=1,words=1048576,base=6 if mode in (31,32) else 0,
                           indexed=8 if mode in (31,32) else 0,solid=34 if mode in (32,33) else 0,invalid=0):
                raise ValueError("missing alpha policy or untextured checks")
            info["mixed"]=mixed
        elif "[mixed-test]" in text:
            raise ValueError("unexpected mixed receipt")
        if version["version"]>=4:
            sprite=row("[sprite16-test]")
            if (sprite!=dict(samples=24576,comparisons=6,words=1048576,specialized=4 if mode in SPRITE_CONTROL else 0,invalid=0)
                    or mode in SPRITE_CONTROL and info["sprite16"]!=dict(batches=4,prims=4,depth=1,blend=2,snapshot=1)):
                raise ValueError("missing CT16 mask, snapshot, depth or blend checks")
            info["sprite_test"]=sprite
        elif "[sprite16-test]" in text:
            raise ValueError("unexpected masked sprite tests")
        if version["version"]>=5:
            upload=row("[upload-test]")
            if (upload!=dict(records=13,comparisons=2,words=1048576,wraps=1,partial=1,joined=3 if mode in UPLOAD_MODES else 0,invalid=0)
                    or (mode in (15,26) or mode>=34)!=("upload" in info)):
                raise ValueError("missing mixed-width, overwrite or wrap checks")
            info["upload_test"]=upload
        elif "[upload-test]" in text:
            raise ValueError("unexpected upload tests")
        if version["version"]>=6:
            feedback=row("[feedback-test]")
            # The overlay cases add three 80-primitive decoded aliases.
            # Their fourth (64-primitive) batch keeps a raw texture.
            expected=(dict(batches=7,prims=1008,t8h=4,ct32=3) if version["version"]>=14 else
                      dict(batches=4,prims=768,t8h=1,ct32=3) if version["version"]>=7 else
                      dict(batches=2,prims=256,t8h=1,ct32=1))
            if (feedback!=dict(samples=32768,comparisons=4,words=1048576,
                                promoted=2 if "feedback" in info else 0,invalid=0) or
                    "feedback" in info and info["feedback"]!=expected):
                raise ValueError("missing native decoded, raw fallback or mask checks")
            info["feedback_test"]=feedback
        elif "[feedback-test]" in text:
            raise ValueError("unexpected feedback tests")
        if version["version"]>=7:
            prefix=row("[prefix-test]")
            if (prefix!=dict(samples=16640,comparisons=2,words=1048576,
                             sprites=128 if "prefix" in info else 0,invalid=0) or
                    "prefix" in info and info["prefix"]!=dict(batches=1,prims=256,sprites=128)):
                raise ValueError("missing mixed CT32 and MODULATE checks")
            info["prefix_test"]=prefix
        elif "[prefix-test]" in text:
            raise ValueError("unexpected prefix tests")
        if version["version"]>=8:
            trial=row("[tour-test]")
            if (trial!=dict(samples=257,comparisons=3,words=1048576,
                            selected=65 if mode in TOUR_MODES else 0,invalid=0) or
                    mode in TOUR_MODES and info["tour"]!=dict(batches=1,prims=65)):
                raise ValueError("missing tour threshold, alpha or mask checks")
            info["tour_test"]=trial
        elif "[tour-test]" in text:
            raise ValueError("unexpected tour tests")
        if version["version"]>=9 and (mode==15 or SUBSTITUTIONS.get(mode)==15 or mode in CLUT_CONTROL or mode in COLUMN_CONTROL):
            inherit=row("[inherit-test]")
            if (inherit!=dict(loads=4101,cuts=2,partial=4099,comparisons=1,words=1048576,
                              groups=4101 if mode in CLUT_CONTROL else 0,invalid=0) or
                    "ring" not in info or tuple(info["ring"][k] for k in ("loads","commands","cuts"))!=(10291,12,5)):
                raise ValueError("missing partial CLUT inheritance across two cuts")
            info["inherit"]=inherit
        elif "[inherit-test]" in text:
            raise ValueError("unexpected CLUT inheritance test")
        if version["version"]>=10:
            sweep=row("[sweep-test]")
            if (sweep!=dict(samples=221184,comparisons=3,words=1048576,
                            pages=36 if mode in SWEEP_CONTROL else 0,invalid=0) or
                    mode in SWEEP_CONTROL and info["sweep"]!=dict(batches=1,prims=6,pages=36)):
                raise ValueError("missing Z24, column, mask or scissor checks")
            info["sweep_test"]=sweep
        elif "[sweep-test]" in text:
            raise ValueError("unexpected sweep test")
        tie=version["version"]>=COLUMN_SUITE
        if tie:
            sample=row("[column-tie]")
            if sample not in [dict(pixels=229376,words=1048576,red=r,invalid=0) for r in (122,123)]:
                raise ValueError("missing unquantized column differential")
            info["column_tie"]=sample
        elif "[column-tie]" in text:
            raise ValueError("unexpected column differential")
        if "[column-rgb-v2]" in text:
            from android_rgb import LIMIT,allowance
            rgb=row("[column-rgb-v2]")
            if (not tie or set(rgb)!={"pixels","outside","max"} or
                    not 0<=rgb["outside"]<=rgb["pixels"]<=229376 or rgb["outside"]>allowance(512,448) or
                    not 0<=rgb["max"]<=255 or bool(rgb["pixels"])!=bool(rgb["max"]) or
                    bool(rgb["outside"])!=(rgb["max"]>=LIMIT)):
                raise ValueError("invalid unquantized plane comparison")
            info["column_rgb"]=rgb
        selected_columns=2+int(tie) if mode in COLUMN_CONTROL else 0
        if version["version"]>=11:
            sample=row("[columns-test]")
            if (sample!=dict(samples=917504,comparisons=4,words=1048576,
                             selected=selected_columns,invalid=0) or
                    mode in COLUMN_CONTROL and info["columns"]!=dict(batches=selected_columns,prims=(selected_columns+1)*16,double=1)):
                raise ValueError("missing GEQUAL, bilinear, overlay or mask checks")
            info["columns_test"]=sample
        elif "[columns-test]" in text:
            raise ValueError("unexpected column test")
        if version["version"]>=12:
            sample=row("[lanes-test]")
            if sample!=dict(samples=921600,comparisons=6,words=1048576,selected=4 if mode in LANE_CONTROL else 0,invalid=0):
                raise ValueError("missing CT16 lane, source, alpha or mask checks")
            info["lanes_test"]=sample
        elif "[lanes-test]" in text:
            raise ValueError("unexpected CT16 lane test")
        if version["version"]>=13:
            sample=row("[inset-test]")
            if sample!=dict(samples=131072,comparisons=8,words=1048576,selected=6 if mode in INSET_MODES else 0,invalid=0):
                raise ValueError("missing Z16S halfword, saturation or mask checks")
            info["inset_test"]=sample
        elif "[inset-test]" in text:
            raise ValueError("unexpected CT32/Z16S test")
        if version["version"]>=14:
            sample=row("[overlay-test]")
            if sample!=dict(samples=983280,comparisons=4,words=1048576,selected=2 if mode in OVERLAY_CONTROL else 0,invalid=0):
                raise ValueError("missing decoded T8H, signed blend, depth or raw fallback checks")
            info["overlay_test"]=sample
        elif "[overlay-test]" in text:
            raise ValueError("unexpected T8H overlay test")
        if version["version"]>=21:
            sample=row("[raw-test]")
            if sample!=dict(samples=585620,comparisons=5,words=1048576,selected=2 if mode in RAW_CONTROL else 0,invalid=0):
                raise ValueError("missing CT32 identity, suffix, UV, Z or FBA checks")
            info["raw_test"]=sample
        elif "[raw-test]" in text:
            raise ValueError("unexpected CT32 identity test")
        if version["version"]>=22:
            sample=row("[dual-test]")
            if sample!=dict(samples=128,comparisons=4,words=1048576,selected=2 if mode in DUAL_CONTROL else 0,invalid=0):
                raise ValueError("missing dual T8 blend, Z or alpha mask checks")
            info["dual_test"]=sample
        elif "[dual-test]" in text:
            raise ValueError("unexpected dual T8 test")
        if version["version"]>=TILE_SUITE:
            selected=4 if mode in LANE_CONTROL else 2 if mode in OVERLAY_CONTROL or mode in RAW_CONTROL else selected_columns
            if row("[tile-test]")!=dict(worker_selected=selected,invalid=0):
                raise ValueError("missing tile worker substitutions")
        elif "[tile-test]" in text:
            raise ValueError("unexpected tile worker receipt")
    if mode in (19,20,25,26) or MATCHED_CONTROL.get(mode) in (26,34,43) or 28<=mode<=35:
        counts=row("[ordered-decode]")
        if not counts["cross_slot"] or counts["words"]<counts["jobs"]:
            raise ValueError("missing CT32/CT24 reuse")
        if "[micro]" in text and "[decode-test] samples=96 slots=2 cross_slot=2 invalid=0" not in text.splitlines():
            raise ValueError("missing palette and TEXA checks")
        info["decode"]=counts
    if mode in (21,22,34,35) or MATCHED_CONTROL.get(mode)==34 or mode in CLUT_CONTROL:
        counts=row("[ordered-clut]")
        width=8 if mode in (22,35) else 1
        if (counts["width"]!=width or not 0<counts["groups"]<=counts["loads"]<=width*counts["groups"]
                or counts["fallback"]<0):
            raise ValueError("unverified palette prefix path")
        if "[micro]" in text and (not counts["fallback"] or
                mode in CLUT_CONTROL and counts!=dict(width=1,loads=10287,groups=10287,fallback=4) or
                "[clut-test] loads=2091 comparisons=4 words=1048576 invalid=0" not in text.splitlines()):
            raise ValueError("missing palette ring and fallback checks")
        info["palette"]=counts
    elif "[ordered-clut]" in text:
        raise ValueError("unexpected palette grouping")
    if mode>=23 and "[micro]" in text:
        if row("[taps-test]")!=dict(t8=65536,t4=65536,comparisons=2,words=1048576,invalid=0):
            raise ValueError("incomplete indexed bilinear checks")
    return info


def run(adb,root,game,apk,reference,mode,summary,ordered=None,core=None,profile=False,*,matrix=None,marker=None,cost=None,
        scene=None,clock=False,ordered_clock=False,upload=None,turn_clock=None,preflight=None):
    if upload is not None and (upload not in (0,1) or game!="wrc" or scene not in (0,4) or clock or ordered_clock):
        raise ValueError("use a matched SS1 raster arm without clocks for upload trials")
    if ordered_clock and (mode!="time" or ordered is None or ordered in RING_CONTROL or core is not None or profile or clock or
                          summary["first"] not in {"toca2":(8700,DTM_TURN),"toca3":(5480,6100)}.get(game,())):
        raise ValueError("ordered clocks need a separate TOCA process without verification readbacks")
    turn=game=="toca2" and summary["first"]==DTM_TURN
    if turn_clock is not None and not (ordered_clock and (turn and turn_clock in DTM_CLOCKS or
            game=="toca3" and summary["first"]==5480 and turn_clock==TOUR_MIXED and ordered in (15,47,57) or
            game=="toca3" and summary["first"]==6100 and turn_clock==TOUR_OVERLAY and ordered in (15,50))):
        raise ValueError("wrong TOCA clock window")
    if profile and (mode!="verify" or ordered is None or core is not None or game!="toca2"):
        raise ValueError("the raster profile needs the ordered Hockenheim oracle")
    package="org.pipeknight."+game+".pilot"
    base="/sdcard/Android/data/"+package+"/files/"
    path=adb("shell","pm","path",package).removeprefix("package:")
    if not re.fullmatch(r"/data/app/[a-zA-Z0-9_=.~+/\-]+/base\.apk",path): raise ValueError("unexpected apk path")
    digest=file_hash(apk)
    if digest!=adb("shell","sha256sum",path).split()[0]: raise ValueError("wrong installed replay")
    if marker is not None:
        if game!="wrc" or matrix!=3 or mode!="verify" or marker not in ("verify","restore","omit"):
            raise ValueError("WRC markers require a separate validation process")
    if cost is not None and (game!="wrc" or matrix!=3 or mode!="verify" or marker or cost not in (1,2)):
        raise ValueError("WRC cost diagnostics require unaltered validation")
    if scene is not None or clock:
        if (game!="wrc" or matrix!=3 or scene not in range(6) or marker or cost or core is not None or
                mode not in ("verify","time") or clock and mode!="time"):
            raise ValueError("SS1 pass clocks require a separate native replay without readbacks")
    out=root/time.strftime("gs-"+("clock" if ordered_clock else "profile" if profile else marker or mode)+"-%Y%m%d-%H%M%S")
    out.mkdir()
    cmd=["shell","am","instrument","-w","-e","gsReplay",mode,package+"/org.pipeknight.mobile.Probe"]
    if turn:
        if profile or window(json.loads((reference/"run.json").read_text()))!=(DTM_TURN,summary["end"]):
            raise ValueError("use the dedicated Hockenheim turn stream")
        base+="dtm-9350/"
        cmd[-1:-1]=["-e","gsFirst",str(DTM_TURN)]
    if game=="wrc" and summary["first"]==14460:
        base+="wrc-14460/"
        cmd[-1:-1]=["-e","gsFirst","14460"]
    if game=="sega":
        source=json.loads((reference/"run.json").read_text())
        first,end=window(source)
        if (first,end)!=(summary["first"],summary["end"]): raise ValueError("wrong Z24 replay window")
        if "segaEpoch" in source["command"]:
            if mode!="verify": raise ValueError("fixed Sega captures are validation controls")
            base+=f"sega-fixed-{first}/"
            cmd[-1:-1]=["-e","gsFirst",str(first),"-e","segaEpoch","1700000000"]
        elif first==11020:
            if mode!="verify": raise ValueError("use the short Z24 validation capture")
            base+="sega-11020/"
            cmd[-1:-1]=["-e","gsFirst","11020"]
    if game=="wrc" and summary["first"]==14800:
        from wrc_stage import directory
        live=json.loads((reference/"run.json").read_text())
        view=int(live["command"][live["command"].index("ss1View")+1])
        if window(live)!=(14800,14808) or (mode!="verify" and scene is None) or matrix!=3:
            raise ValueError("SS1 views require native coverage validation")
        base+=directory(view)
        cmd[-1:-1]=["-e","ss1View",str(view)]
    if ordered_clock: cmd[-1:-1]=["-e","orderedClock",str(turn_clock or summary["first"])]
    if ordered is not None: cmd[-1:-1]=["-e","ordered",str(ordered)]
    if cost is not None: cmd[-1:-1]=["-e","wrcCost",str(cost)]
    if scene is not None: cmd[-1:-1]=["-e","wrcPass",str(scene),"-e","wrcClock",str(int(clock))]
    if upload is not None: cmd[-1:-1]=["-e","wrcUpload",str(upload)]
    if matrix is not None:
        if game!="wrc" or matrix not in range(4) or ordered is not None:
            raise ValueError("use the four WRC GS-only modes")
        cmd[-1:-1]=["-e","wrcMatrix",str(matrix)]
    if profile: cmd[-1:-1]=["-e","gsProfile","1"]
    if core is not None: cmd[-1:-1]=["-e","gsCore",str(core)]
    manifest=dict(game=game,apk=digest,reference=reference.name,command=cmd,surface=None,audio=False,
                  before=device(adb),scale=1,mode=mode)
    if preflight is not None: manifest["preflight"]=preflight
    manifest["stream"]=json.loads((reference/"run.json").read_text())["stream"]
    def save():
        (out/"run.json").write_text(json.dumps(manifest,indent=2)+"\n")
    save()
    if ordered is not None or preflight is not None:
        from ordered_live import check_operating_range
        check_operating_range(dict(manifest,after=manifest["before"]))
    result=adb(*cmd)
    (out/"result.txt").write_text(result)
    manifest["after"]=device(adb)
    save()
    log=out/"gs-replay.txt"
    adb("pull",base+log.name,log)
    text=log.read_text(errors="replace")
    manifest["observed"]=observed("",text)
    save()
    if marker is not None: manifest["marker"]=marker
    actual=receipt(text,marker or mode)
    if profile:
        tick,=re.findall(r"^\[ordered-profile\] first=8700 end=8708 tick=([\d.eE+-]+)$",text,re.M)
        if not float(tick)>0: raise ValueError("uncalibrated GPU timestamps")
        manifest["profile"]={"tick_ns":float(tick)}
        for name in ("ordered-passes.txt","ordered-passes.txt.bin"):
            adb("pull",base+name,out/name)
            sha=file_hash(out/name)
            if not (out/name).stat().st_size or adb("shell","sha256sum",base+name).split()[0]!=sha:
                raise ValueError("incomplete command trace")
            manifest["profile"][name]=sha
    elif "[ordered-profile]" in text:
        raise ValueError("unexpected command profiling")
    if core is not None:
        if f"[gs-core] core={core} samples={summary['pictures']+1}" not in text.splitlines():
            raise ValueError("unverified replay affinity")
        manifest["core"]=core
    if ordered is not None:
        if mode=="time" and "[gs-rgb" in text: raise ValueError("verification readback during timing")
        manifest["ordered"]=ordered_receipt(text,ordered)
        print("ordered",manifest["ordered"]["counters"],flush=True)
        if ordered_clock:
            name="ordered-clock.bin"
            adb("pull",base+name,out/name)
            digest=file_hash(out/name)
            if adb("shell","sha256sum",base+name).split()[0]!=digest: raise ValueError("incomplete TOCA clock transfer")
            manifest["clock_sha256"]=digest
        elif "[ordered-clock]" in text:
            raise ValueError("unexpected command clock")
    if matrix is not None:
        from wrc_matrix import counters
        manifest["matrix"]=counters(text,matrix)
    if scene is not None:
        import wrc_pass
        manifest["scene"]=wrc_pass.counters(text,scene,clock)
        if clock:
            name="wrc-clock.bin"
            adb("pull",base+name,out/name)
            digest=file_hash(out/name)
            if adb("shell","sha256sum",base+name).split()[0]!=digest: raise ValueError("incomplete SS1 clock transfer")
            manifest["clock_sha256"]=digest
        elif "[wrc-clock]" in text: raise ValueError("unexpected pass clock")
    if upload is not None:
        import wrc_upload
        wrc_upload.counters(text,upload,summary["from"],summary["end"])
        manifest["upload"]=dict(policy=upload,sha256=file_hash(log))
    if (actual!=summary or "INSTRUMENTATION_CODE: 0" not in result.splitlines() or
        "INSTRUMENTATION_RESULT: result=GS replay complete" not in result.splitlines() or
        not manifest["observed"]["driver"] or not manifest["observed"]["native32"] or
        manifest["observed"]["submit_worker"] or manifest["observed"]["present"]):
        raise ValueError(f"{out.name}: incomplete headless replay: {result}")
    times=[x for x in text.splitlines() if x.startswith("[gs-time]")]
    if len(times)!=int(mode=="time"): raise ValueError("unexpected validation timing")
    if times:
        counters={k:int(v) for k,v in (p.split("=") for p in times[0].split()[1:])}
        if set(counters)!={"cpu_ns","wall_ns","process_ns","peak_kib"} or min(counters.values())<=0:
            raise ValueError("incomplete replay timing")
        n=actual["end"]-actual["first"]
        manifest["timing"]={k.replace("_ns","_ms"):round(v/n/1e6,5) if k.endswith("_ns") else v
                            for k,v in counters.items()}
    manifest["summary"]=actual
    save()
    print(out.name,mode,manifest.get("timing",actual),flush=True)
    return out,manifest


def repeats(adb,root,game,apk,ref,summary,core=None,block=1):
    out=root/time.strftime("gs-aa-%Y%m%d-%H%M%S")
    out.mkdir()
    trials=[]
    print(out.name,flush=True)
    (out/"design.json").write_text(json.dumps(dict(core=core,pairs=3,processes_per_arm=block,
         rule="all consecutive runs, arithmetic mean per arm, maximum peak RSS per arm"),indent=2)+"\n")
    for _ in range(6*block):
        trial=run(adb,root,game,apk,ref,"time",summary,core=core)
        trials.append(trial)
        (out/"runs.json").write_text(json.dumps([p.name for p,_ in trials],indent=2)+"\n")
    checks=("model","build","low_power","thermal","wakefulness","policy3_max_khz","policy7_max_khz")
    settings={tuple(m[q].get(k) for k in checks) for _,m in trials for q in ("before","after")}
    if len(settings)!=1 or len({(m["apk"],m["observed"]["driver"]) for _,m in trials})!=1:
        raise ValueError(f"{out.name}: controls changed, review before use")
    samples=[m["timing"] for _,m in trials]
    timings=[{k:(max if k=="peak_kib" else mean)(r[k] for r in samples[i:i+block])
              for k in samples[0]} for i in range(0,len(samples),block)]
    center={k:median(row[k] for row in timings) for k in timings[0]}
    noise=max(100*abs(b["wall_ms"]-a["wall_ms"])/a["wall_ms"] for a,b in zip(timings[::2],timings[1::2]))
    result=dict(median=center,noise_percent=round(noise,5),stable=noise<5,core=core,block=block,
                wall_ms=[r["wall_ms"] for r in timings],
                controls=dict(zip(checks,next(iter(settings)))))
    (out/"summary.json").write_text(json.dumps(result,indent=2)+"\n")
    print(out.name,result,flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",choices=WINDOWS)
    parser.add_argument("--adb",default="adb")
    parser.add_argument("--port",default="5038")
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--inputs",type=Path)
    parser.add_argument("--capture",type=Path,help="Verify an existing private capture already on the device")
    parser.add_argument("--gs-first",type=int,choices=(5480,6100,DTM_TURN,14460),help="Additional TOCA or WRC oracle")
    parser.add_argument("--joint-vu",action="store_true",help="Capture with the checked World Tour P/Q correction")
    parser.add_argument("--core",type=int,choices=range(8),help="Constrain only the headless replay thread")
    parser.add_argument("--block",type=int,choices=range(1,6),default=1,
                        help="Predeclare independent processes per A/A arm, with no exclusions")
    order=parser.add_mutually_exclusive_group()
    order.add_argument("--time",action="store_true",help="Add one diagnostic run after validation")
    order.add_argument("--aa",action="store_true",help="Measure three pairs of repeat runs after validation")
    args=parser.parse_args(argv)
    if args.block!=1 and not args.aa: parser.error("block size applies to --aa only")
    game=args.game
    second=args.gs_first==14460
    turn=args.gs_first==DTM_TURN
    if args.gs_first and (game!=("wrc" if second else "toca2" if turn else "toca3") or args.capture):
        parser.error("select an additional window for the matching game")
    if game=="toca2" and args.capture:
        turn=window(json.loads((args.capture/"run.json").read_text()))[0]==DTM_TURN
    if game=="wrc" and args.capture:
        second=window(json.loads((args.capture/"run.json").read_text()))[0]==14460
    root=HERE.parents[1]/REPOS[game]/"local/android"
    apk=root/f"{game}-gs-stream.apk"
    if second: apk=root/"wrc-window.apk"
    if turn: apk=root/"toca2-dtm-turn.apk"
    if args.joint_vu:
        if game!="toca3" or not args.gs_first: parser.error("select an original World Tour capture window")
        apk=root/"private-controls"/"joint"/apk.name
    base=f"/sdcard/Android/data/org.pipeknight.{game}.pilot/files/"
    if second: base+="wrc-14460/"
    if turn: base+="dtm-9350/"
    def adb(*cmd):
        return subprocess.check_output([args.adb,"-P",args.port,"-d",*map(str,cmd)],
                                       text=True,errors="replace",timeout=300).strip()
    if not args.capture and (game=="toca2")!=bool(args.inputs): parser.error("only TOCA 2 needs --inputs")
    if args.capture and args.capture.resolve().parent!=root.resolve(): parser.error("use the game's private run")
    try:
        ref=args.capture
        if not ref:
            route={"toca2":["--dtm","--rig-state","load","--inputs",str(args.inputs)],
                   "wrc":["--geometry","--end-at","14600"],"toca3":[],"sega":[],"rre":[]}[game]
            if second or turn: route+=["--gs-first",str(args.gs_first)]
            elif args.gs_first: route=["--osc","--rig-state","load","--gs-first",str(args.gs_first)]
            if args.joint_vu: route.append("--joint-vu")
            fast={"toca2":7700,"wrc":12900,"toca3":4500,"sega":9400,"rre":5500}[game]
            cmd=[sys.executable,"-B",str(HERE/"run_pilot.py"),game,"--stage",str(args.stage),
                 "--adb",args.adb,"--port",args.port,"--install","--worker","--native32","--rig",
                 "--gs-capture","--fast-until",str(fast),*route]
            proc=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            print(proc.stdout[-2400:],flush=True)
            proc.check_returncode()
            match=re.search(r"^(\w+) ([0-9a-f]{64}) (run-\d{8}-\d{6})$",proc.stdout,re.M)
            if not match or match[1]!=game or match[2]!=file_hash(apk): raise ValueError("invalid run receipt")
            ref=root/match[3]
        else:
            if "Success" not in adb("install","-r",apk): raise RuntimeError("installation failed")
        meta=json.loads((ref/"run.json").read_text())
        if meta["game"]!=game or meta["variant"]!="gs-stream" or meta["scale"]!=1 or "after" not in meta:
            raise ValueError("wrong capture")
        if set(meta["stream"])!={f"gs-{kind}.bin" for kind in ("begin","end","pictures","packets")}:
            raise ValueError("incomplete capture")
        for name,digest in meta["stream"].items():
            if file_hash(ref/name)!=digest or adb("shell","sha256sum",base+name).split()[0]!=digest:
                raise ValueError(f"{name}: mismatched device data")
        summary=receipt((ref/"runtime-waits.txt").read_text(errors="replace"),"record")
        first,end=window(meta)
        if (summary["from"],summary["first"],summary["end"],summary["pictures"])!=(first-4,first,end,end-first+4):
            raise ValueError("incorrect replay window")
        run(adb,root,game,apk,ref,"verify",summary,core=args.core)
        if args.time: run(adb,root,game,apk,ref,"time",summary,core=args.core)
        if args.aa: repeats(adb,root,game,apk,ref,summary,args.core,args.block)
        return ref
    finally:
        check(adb,game,True)


if __name__=="__main__":
    from device_slot import phone
    with phone():
        main()
