"""Audit raw device timestamp queries for TOCA without apportioning time by primitive count."""
from collections import Counter,defaultdict
import hashlib
import math
import struct

from pilot_manifest import file_hash
from gs_series import CLUT_CONTROL,COLUMN_CONTROL,INSET_CONTROL,LANE_CONTROL,MATCHED_CONTROL,SPRITE_CONTROL,FEEDBACK_CONTROL,PREFIX_CONTROL,PROMOTION_CONTROL,TOUR_CONTROL,SWEEP_CONTROL
from gs_series import FEEDBACK_TRIALS,FEEDBACK_PREFIX,FEEDBACK_INSET,INSET_MODES,INCREMENTS,UPLOAD_CONTROL
from gs_series import DUAL_CONTROL,OVERLAY_CONTROL,RAW_CONTROL,RING_CONTROL,SUBSTITUTIONS,TILE_CONTROL,TILE_SUITE,TOUR_JOIN,TOUR_MODES,UPLOAD_MODES,matched_suite
from pilot_gs import DTM_CLOCKS,TOUR_MIXED,TOUR_OVERLAY
import ordered_upload_audit as uploads


HEADER=struct.Struct("<8Id")
ROW=struct.Struct("<12I")
KINDS=("upload","copy_read","copy_write","load_clut","display","raster","resolve","snapshot","decode")
INDEXED=range(28,34)
PALETTE={26:0,34:1,35:8}
BASE=(17,18,20,23,24,37,38,40,41,43,44,51,53,55,*RAW_CONTROL,*DUAL_CONTROL,*PREFIX_CONTROL,*PALETTE,*INDEXED,*SWEEP_CONTROL,*FEEDBACK_TRIALS)
MODE_LIMIT={2:34,3:40,4:43,5:43,6:46,7:47,8:48,9:49,10:50,11:51,12:53,13:55,14:57,TILE_SUITE:57,16:58,17:60,18:61,19:61,20:62,21:63,22:64}
FEEDBACK_DESCRIPTORS={
    8700:"2efb8249ad12f2186eb90b664b598ec8b4f1b3faac17c929c566dbbd0837c356",
    9350:"c2b1b7d3cd038c583995738765a156a7c3a45f2a547c4f45f2e670d8d8e7bf95",
    9384:"8984ea160aa9fe6c2fe1352c47e7a22dcafe590a7c55e50956d7df4aee2b619c",
    9430:"c77022271a51affee3d5f76e46139b0c9a96cebbd632ba64d0d780bdbbeaf44f",
}
FEEDBACK_INCREMENT_DESCRIPTORS={
    58:{**FEEDBACK_DESCRIPTORS,9384:"d5097cda09d6e2c6a706042db4b4785b9dfaca058bc1fc04e53f36691bf84566"},
    59:{
        8700:"5cb0c583d5c7e91dd19fc6509df205e2b3c5ab456e850be6ef179516e3be93f7",
        9350:"4a5a51349a287bae365eeb74c02aa35ff38ba3ee0932919dca8d3b3f56f94046",
        9384:"0b5cbe16c3f9eb9d2e45b80dab90acab0095c7732e5ccdfcf951925d0c7d6075",
        9430:"6e38c47bfab90cb788ef5adfc7df3b4d161f02c0617760a55ec68783b59124a8",
    },
    # Apply only the disjoint selector changes from the independent
    # v15 Inset journals to the complete v17 Feedback descriptors.
    60:{
        8700:"5e23fe8529236d6456d7a8fcac497d98ceac31c3b2a401a32a9026972136c085",
        9350:"016bcb9dd73dace35e368292a64fb72245ae8693b301af18efb01956c7ffa1a9",
        9384:"5a03a90c5fb0ae7791271c4ee557897f32a5a901e6a2f3cd4a07b92a648906cc",
        9430:"5bd3c52920af8c07db8a4bc350d841440eda3a14bae266638fd82c18dd25e1a3",
    },
}
INSET_ONLY={
    8700:"d6ae57b908537f02991e7594c11e3ce3e22d8b578b2ad45899a3ad1a2cd70f24",
    9350:"501605965db31ab342e8ef4c87f7c418a1606ed7870fa0c4afdf8ce9de6f44e4",
    9384:"4ea113af920a3ec3d125038e60297ecaad042dff16cc430b466322d1ca188337",
    9430:"be8b93afe2994cec9719a9aab08b8cb4a61d10ed8a9536ddbb1a1b9a0a1aaf66",
}
# Hockenheim v7 mode 26, with only the first raster key per field changed
# from 1 to 2 in the expected candidate. Includes all upload source records.
SWEEP_DESCRIPTORS={26:"3744c30bee2edde067fb7780f2a8e7b5904deabbb643981230cd48279af1d706",
                   49:"ede7392b9051d2fb34da0394d3e7ca2dff71e98b546fa21515f62ad42c6aa513"}
ADRENO_PERIOD=52.083332062
# Marker order in the two corrected PGS1 captures. Zero denotes no prefix.
# The finish interval contains one field with ordinary substitutions only.
TOUR_POPULATION={
    5480:((135,155,155,147,165,149,159,159),(2,)*8,(7052,7046,7043,7062,7103,7105,7124,7112)),
    TOUR_MIXED:((6815,6826,6817,6772,6851,6530,6446,6082),(1,)*8,(485,477,483,510,488,487,487,445)),
    6100:((168,122,130,116,126,0,128,120),(9,11,11,11,11,12,12,12),
          (11147,11396,11471,11535,12024,12164,12106,11890)),
}
# Complete v8 label and upload records from the matched, unmodified private
# replay. The selector bits are included here, unlike the A/B workload hash.
TOUR_DESCRIPTORS={
    5480:"9bbdf109b074f2b273ce79e98a17fbd79b5b51589ba4796b7ca6a6a77e67e2f4",
    TOUR_MIXED:"258015ea5fdaadcb37705b08f1958a1dc8c99168face8ba63f192ff6deeb3c7d",
    6100:"827e410b25b5e449b183d796c26ab4edd3aec5e7ba153f246b97e733b6ce2822",
}
TOUR_UPLOAD_DESCRIPTORS={
    5480:"b1b4770c4778ff0200993fb89fb610773b01f3c5a8a191a5133f1cecad028cbc",
    TOUR_MIXED:"ea18fb5e553ca060d646e382e21d529e393ef90384dc67ddac6a50f9d20d89a2",
    6100:"706e0dc13a2f6d02cafb47996541b92a86ea67136473306e71b242d54ce5963a",
}
CLUT_BASE={
    5480:("3f3508ce4533c70b73b2323b074cab5fd1c8d21931d307f5d09b4dded360e8d2",312,19468,1436),
    6100:("6f47e2b0d457b9801564a7cf5e14e904594a4d633c9efdd09484b9743c805628",428,20545,1580),
}
CLUT_DESCRIPTORS={
    5480:"a2964cf6a3b3f5b9af5778a55656ab0e5cfdce78990b3b9dee0512c6c841cb96",
    6100:"67ede5af96f27546b60c6f689109b5c91ca18f5e07ac4554fb05b71ed37aabcc",
}
# Physical primitive/setup signatures from the two independent raw column
# journals. The first eight double-pass draws start at 6115, not 6100.
COLUMN_SIGNATURES={
    5480:(4214703796,717148665,1211482126,3450354811,3718579222,162995509,1695150517,2359707497),
    6100:(1485039138,1116809210,2857739030,3732907738,1650200072,1059306146,1011372266,2204327287),
    TOUR_OVERLAY:(717520612,57980280,1158152292,2903390333,704597521,2895321009,1959768442,3178380730),
}
# Keep the full label and upload records, changing only the selector on the
# eight COL1 matches. The first two controls also match the v9 device clocks.
COLUMN_DESCRIPTORS={
    5480:(CLUT_BASE[5480][0],"5140064cf619149ff97bee7d5439f01891b3b7da2d013dfcc52ca660e7d6b416"),
    6100:(CLUT_BASE[6100][0],"8d51fc3e92c8f88d7937be135000c3b2fe460e00c35a4d76c6fe91e8152dbe8a"),
    TOUR_OVERLAY:("874b4895f8be29d7062b7c562cab9420c104b31713d7cf95cb095dddef5ce739",
                  "d566d1197a67c716a7f9711a650884423fe2403fa09cc4f76974778ff24114f3"),
}
# Raw COL1 geometry joined to the original clocks. Only the two high-byte
# passes per field change selector. Smaller CT16 self-copies keep key 0.
LANE_DESCRIPTORS={
    8700:(SWEEP_DESCRIPTORS[26],"7c2161d2673dfea6e8a8a03a0dad068e73656501dfdc70c0653d922ac1b48275"),
    5480:(CLUT_BASE[5480][0],"8b459b725b4fe2d08d3a1ed48948c48f78006bba34179a40de07dfaaf07bf6d7"),
    6100:(CLUT_BASE[6100][0],"98e0b309299ebe54a8f6d9b751efb93018a11ba2385dcd5a77646686d2803136"),
}
# Reconstructed by toca_inset from the v12 control and the independent
# target/read census. Keep the physical mip bit when changing the key.
INSET_DESCRIPTORS={
    8700:(SWEEP_DESCRIPTORS[26],INSET_ONLY[8700]),
    5480:(CLUT_BASE[5480][0],"f89c6ea2c07ca2e4625d5e12f436edb8f49627efc2cc2e4323a7ae9a34294db5"),
    6100:(CLUT_BASE[6100][0],"a70e8bd08239ea6b0f1de088ab8b5af0f2c8ea5c9ec1ddc569e85cc740d069a9"),
}
# One decoded T8H prefix per field, including the original suffix and
# physical mip table. Derived from the control by toca_overlay.census().
OVERLAY_DESCRIPTORS={
    8700:(SWEEP_DESCRIPTORS[26],"5d00b9cdf94644ea6dfd4dcec3b10c359395143d186f4f3f6ba0c22dddc6a294"),
    5480:(CLUT_BASE[5480][0],"05b7cb4613506728a70545022f9f840f798324e8c3819598989adb134dc2ca3b"),
    6100:(CLUT_BASE[6100][0],"d3cf15411ba4c349d61e866a31aa2f5a6f2eca90c9c9fb4cb4033d9e7d9f7f9c"),
}


# Change only selector 1 -> 2 on the eight RAW1 dispatches of the v6 control.
RAW_DESCRIPTORS=(SWEEP_DESCRIPTORS[26],"bb7de817c75efce1cda94f56f388c6741f4ada371a5ba8c484b7376993f548e9")
DUAL_DESCRIPTORS=(SWEEP_DESCRIPTORS[26],"737b5bf446e3ea3f4ca2da98050f0030237ffca7953866367ccf337bd8161708")


def valid_arms(modes):
    # A deferred cut moves subsequent work into another queue submission.
    # Such runs use the independent field journal, not physical index joins.
    if set(modes)&RING_CONTROL.keys(): return False
    return bool(modes) and (set(modes)<=set(INDEXED) or
                            len(modes)==2 and MATCHED_CONTROL.get(modes[1])==modes[0] or
                            modes[0]==26 and len(modes)>1 and set(modes)<=PALETTE.keys())


def decode(data,first,mode,*,period=ADRENO_PERIOD):
    if len(data)<HEADER.size: raise ValueError("short TOCA clock")
    magic,v,begin,size,arm,inside,n,words,tick=HEADER.unpack_from(data)
    end=HEADER.size+ROW.size*n+8*words
    if ((magic,begin,size,arm)!=(0x31434f54,first,8,mode) or v not in MODE_LIMIT or inside!=1 or not n or
            mode not in range(MODE_LIMIT[v]) or mode in RING_CONTROL or mode in SWEEP_CONTROL and first!=8700 or
            mode in CLUT_CONTROL and first not in (5480,6100) or
            mode in COLUMN_CONTROL and first not in COLUMN_SIGNATURES or
            SUBSTITUTIONS.get(mode)==26 and first!=8700 or SUBSTITUTIONS.get(mode)==15 and first not in (5480,6100) or
            (mode in PREFIX_CONTROL or mode in FEEDBACK_TRIALS) and first not in (8700,*DTM_CLOCKS) or
            mode in TOUR_MODES and first not in (5480,TOUR_MIXED,6100) or
            not (first in (8700,5480,6100) or v>=5 and first in DTM_CLOCKS or
                 v>=8 and first==TOUR_MIXED and mode in (0,15,47,57) or
                 v>=11 and first==TOUR_OVERLAY and mode in (0,15,50)) or not 0<words<=131072 or
            not (math.isfinite(period) and period>0 and tick>0) or
            not 0<=len(data)-end<=(1<<24 if v>=4 else 0) or not math.isclose(tick,period,abs_tol=1e-5)):
        raise ValueError("invalid or pass-only TOCA clock")
    stop=HEADER.size+ROW.size*n
    labels=data[HEADER.size:stop]
    samples=struct.unpack_from(f"<{words}Q",data,stop)
    groups=defaultdict(Counter)
    fields=defaultdict(Counter)
    workload=hashlib.sha256()
    palette_work=hashlib.sha256()
    upload_work=hashlib.sha256()
    feedback_work=hashlib.sha256()
    upload_table=memoryview(data)[end:]
    plan=[]
    positions=[]
    consumed=0
    draws=[]
    cursor=serial=count=index=total_ticks=0
    last=first
    for row in ROW.iter_unpack(labels):
        f,s,i,total,kind,x,y,flags,prims,setups,signature,offset=row
        if (f not in (last,last+1) or not first<=f<first+8 or not s or kind>=len(KINDS) or
                not 0<=i<total<2048 or not x*y or flags>(31 if kind==5 and (mode in PROMOTION_CONTROL or mode in INCREMENTS) else 15) or
                (kind!=5 and not (v>=3 and kind in (3,8) or v>=4 and kind==0) and (flags or prims or setups or signature)) or
                (kind==5 and not 0<setups<=prims<=65536)):
            raise ValueError("invalid TOCA command")
        if i==0:
            if (serial and s!=serial+1) or index!=count or cursor!=offset or offset+total+1>words:
                raise ValueError("missing submission or timestamp range")
            values=samples[offset:offset+total+1]
            if not values[0] or values[-1]<=values[0] or any(a>b for a,b in zip(values,values[1:])):
                raise ValueError("reversed timestamps within TOCA submission")
            total_ticks+=values[-1]-values[0]
            fields[f]["submits"]+=1
            cursor=(offset+total+1+31)&~31
            index,serial,count,start=0,s,total,offset
        if s!=serial or i!=index or total!=count or offset!=start or (i and f!=last):
            raise ValueError("wrong order in TOCA pass")
        delta=values[i+1]-values[i]
        # Ignore the chosen pipeline but retain its physical inputs for a matched pair.
        physical=ROW.pack(*row[:7],flags&3 if kind==5 else flags,*row[8:])
        workload.update(physical)
        if v>=6:
            # Reconstruct the baseline selector, retaining the physical
            # table. An unmarked Tour substitution was already MOBILE32.
            original=flags
            if kind==5 and flags&16: original=(flags&2)*3
            elif kind==5 and mode in TOUR_MODES and flags in (9,11): original=1+(flags&2)*3
            feedback_work.update(ROW.pack(*row[:7],original,*row[8:]))
        label=KINDS[kind]
        if v>=4:
            if kind==0:
                consumed,pixels,spans=uploads.command(upload_table,consumed,row,upload_work,v)
                plan.append((setups if flags else 0,spans))
                if v>=17: positions.append((s,i))
                groups[label].update(records=prims,pixels=pixels,squares=flags*setups,linear=1-flags)
            else:
                # Exclude only the derived physical indices and query offsets.
                upload_work.update(struct.pack("<9I",f,s,*row[4:11]))
        if v>=3 and kind==3:
            width={21:1,22:8,38:1,41:1,44:1,48:1,**PALETTE}.get(mode,0) if setups else 0
            chunk=width or 16
            if (not 0<prims<2048 or setups>1 or flags!=width or y!=1 or x!=(prims+chunk-1)//chunk):
                raise ValueError("invalid TOCA palette loads, fallback or group count")
            groups[label].update(loads=prims,eligible=prims*setups,workgroups=x)
            # Only this join ignores CLUT group width. It retains the full
            # source signature, eligibility, raster selectors and decode jobs.
            palette_work.update(ROW.pack(*row[:5],(prims+15)//16,1,0,*row[8:]))
        else:
            palette_work.update(ROW.pack(*row))
        if v>=3 and kind==8:
            jobs=(prims+63)//64
            if flags or not prims or (x,y)!=(min(1024,jobs),(jobs+1023)//1024):
                raise ValueError("invalid TOCA decode dimensions")
            groups[label]["words"]+=prims
        if kind==5:
            mobile,table,key=flags&1,(flags>>1)&1,(flags>>2)&3
            if flags&16 and (mode in PREFIX_CONTROL or mode in TOUR_MODES or mode in FEEDBACK_PREFIX and key==2):
                if not mobile or key!=2 or prims<=64 or setups<2:
                    raise ValueError("prefix needs a marked mixed MOBILE32 batch")
                label="prefix"
            elif mode in TOUR_MODES and key==2:
                if not mobile or prims<=64: raise ValueError("invalid Tour triangle substitution")
                label="tour"
            elif flags&16:
                if not mobile or key!=(1 if mode in BASE else table):
                    raise ValueError("feedback promotion needs the general mobile pipeline")
                label="feedback"
            elif mode in SPRITE_CONTROL and not mobile and key==2 and not table:
                label="sprite16"
            elif mode in DUAL_CONTROL and key==2:
                if (flags,i,x,y,setups)!=(11,87,1024,3,23):
                    raise ValueError("unmatched dual T8 dispatch")
                label="dual"
            elif mode in RAW_CONTROL and key==2:
                if (flags,x,y)!=(10,1024,2) or not 12<=prims<=64 or setups<2:
                    raise ValueError("unmatched raw CT32 dispatch")
                label="raw"
            elif mode in OVERLAY_CONTROL and key==2:
                if (flags,x,y)!=(10,1024,4) or prims<=64 or setups<2:
                    raise ValueError("unmatched decoded T8H dispatch")
                label="overlay"
            elif mode in INSET_MODES and key==2:
                if flags!=10 or y!=1 or x>256:
                    raise ValueError("unmatched CT32/Z16S dispatch")
                label="inset"
            elif mode in LANE_CONTROL and key==2:
                options=((2,24,1),(4,64,2)) if first==8700 else ((2,28,1),(4,32,1))
                if (flags,x)!=(8,1024) or (y,prims,setups) not in options:
                    raise ValueError("unmatched CT16 lane dispatch")
                label="lanes"
            elif mode in COLUMN_CONTROL and key==2:
                passes=2 if first==TOUR_OVERLAY else 1
                if ((flags,x,y,prims,setups)!=(8,1024,4,16*passes,passes) or
                        signature!=COLUMN_SIGNATURES[first][f-first]):
                    raise ValueError("unmatched World Tour column dispatch")
                label="columns"
            elif mode in SWEEP_CONTROL and key==2:
                if (flags,i,x,y,prims,setups)!=(9,0,1024,4,16,16):
                    raise ValueError("different full-page DTM clear")
                label="sweep"
            elif ((not mobile or mode not in BASE) and key!=table or
                    key==2 and mode not in INDEXED or key==3 and mode not in (32,33)):
                raise ValueError("invalid TOCA pipeline")
            else:
                label=("base","general","indexed","solid")[key] if mobile and mode in BASE else (
                    "mobile" if mobile else "fallback")
            draws.append(dict(field=f,serial=s,index=i,path=label,table=table,key=key,prims=prims,
                              setups=setups,signature=signature,ticks=delta))
            groups[label]["tables"]+=table
            groups[label]["zero_ticks"]+=int(not delta)
        groups[label].update(commands=1,ticks=delta,prims=prims if kind==5 else 0)
        fields[f].update(commands=1,ticks=delta,rasters=int(kind==5))
        index+=1
        last=f
    if (index!=count or cursor!=words or consumed!=len(upload_table) or list(fields)!=list(range(first,first+8)) or
            not all(r["rasters"] for r in fields.values()) or sum(g["ticks"] for g in groups.values())!=total_ticks):
        raise ValueError("incomplete TOCA clock")
    for g in groups.values(): g["ms_per_field"]=g["ticks"]*tick/8e6
    extra={}
    if v>=4:
        workload.update(upload_table)
        palette_work.update(upload_table)
        extra=dict(upload_workload=upload_work.hexdigest(),upload_plan=plan)
        if v>=17: extra["upload_positions"]=positions
    if v>=6:
        feedback_work.update(upload_table)
        extra["feedback_workload"]=feedback_work.hexdigest()
    return dict(first=first,mode=mode,version=v,inside=inside,commands=n,words=words,tick=tick,
                palette_workload=palette_work.hexdigest() if v>=3 else None,
                descriptors=hashlib.sha256(labels+data[end:]).hexdigest(),workload=workload.hexdigest(),**extra,
                ms_per_field=total_ticks*tick/8e6,groups=dict(groups),fields=dict(fields),draws=draws)


def verify(data,log,coverage,first,mode,*,period):
    result=decode(data,first,mode,period=period)
    line,=[v for v in log.splitlines() if v.startswith("[ordered-clock] ")]
    prefix="[ordered-clock] "+("version=%d "%result["version"] if result["version"]>=3 else "")
    if line!=prefix+("first={first} inside={inside} commands={commands} words={words} "
              "tick={tick:.12g} invalid=0").format(**result):
        raise ValueError("wrong TOCA clock receipt")
    for tag in ("base","indexed","solid","sprite16","feedback","prefix","tour","sweep","columns","lanes","inset","overlay","raw","dual"):
        row=result["groups"].get(tag)
        if row:
            full=coverage["specialized" if tag=="base" else tag]
            if row["prims"]>full["prims"] or row["commands"]>full["batches"]:
                raise ValueError("clock exceeds full replay coverage")
    if mode in BASE or mode in PROMOTION_CONTROL or mode in TOUR_JOIN or mode in CLUT_CONTROL or mode in COLUMN_CONTROL or mode in SUBSTITUTIONS:
        # ordered-gpu counts only batches that reached mobile_target32's
        # eligibility check. Other raster formats also use the fallback.
        full=coverage["batches"]
        eligible=[v for v in result["draws"] if v["path"] not in ("fallback","sprite16","columns","lanes","inset","overlay","raw")]
        if len(eligible)>full["eligible"] or sum(v["prims"] for v in eligible)>full["selected"]:
            raise ValueError("clock exceeds verified MOBILE32 coverage")
    if result["version"]>=3:
        jobs=result["groups"].get("decode")
        if jobs and "decode" in coverage:
            if jobs["words"]>coverage["decode"]["words"] or jobs["commands"]>coverage["decode"]["jobs"]:
                raise ValueError("clock exceeds verified decode coverage")
        if mode in (34,35) or MATCHED_CONTROL.get(mode)==34 or mode in CLUT_CONTROL:
            pal=result["groups"].get("load_clut")
            full=coverage["palette"]
            if (not pal or not 0<pal["eligible"]<=full["loads"] or
                    pal["loads"]-pal["eligible"]>full["fallback"]):
                raise ValueError("clock exceeds verified palette coverage")
    if result["version"]>=4 and "upload" in coverage:
        full=coverage["upload"]
        g=result["groups"].get("upload")
        if (not g or g["commands"]>full["commands"]-full["joined"] or
                any(g[k]>full[k] for k in ("records","pixels","squares","linear"))):
            raise ValueError("clock exceeds verified upload coverage")
    return result


def read(path,manifest,first,mode):
    data=path/"ordered-clock.bin"
    if file_hash(data)!=manifest["clock_sha256"]: raise ValueError("changed TOCA queries")
    return verify(data.read_bytes(),(path/"gs-replay.txt").read_text(),manifest["ordered"],
                  first,mode,period=ADRENO_PERIOD)


def tour_population(trial):
    first=trial["first"]
    for f,(size,count,total) in enumerate(zip(*TOUR_POPULATION[first],strict=True),first):
        rows=[r for r in trial["draws"] if r["field"]==f]
        mixed=[r["prims"] for r in rows if r["path"]=="prefix"]
        plain=[r["prims"] for r in rows if r["path"]=="tour"]
        if mixed!=([size] if size else []) or (len(plain),sum(plain))!=(count,total):
            raise ValueError(f"{f}: missing or misplaced World Tour substitution")


def tour_dispatch(clocks,first):
    a,b=clocks[15],clocks[47]
    if (a["first"]!=first or b["first"]!=first or b["version"]!=8 or
            b["descriptors"]!=TOUR_DESCRIPTORS[first]):
        raise ValueError("different World Tour physical replay or window")
    matched(b,a)
    return dict(first=first,workload=a["feedback_workload"],descriptors=b["descriptors"],
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=matched(a,b))


def tour_upload_dispatch(clocks,first):
    a,b=clocks[47],clocks[57]
    if a["first"]!=first or b["first"]!=first: raise ValueError("wrong Tour upload window")
    matched(b,a)
    return dict(first=first,workload=a["upload_workload"],descriptors=b["descriptors"],
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=matched(a,b))


def clut_dispatch(clocks,first):
    a,b=clocks[15],clocks[48]
    control,commands,loads,groups=CLUT_BASE[first]
    if (a["first"]!=first or b["first"]!=first or a["descriptors"]!=control or
            b["palette_workload"]!=control or b["descriptors"]!=CLUT_DESCRIPTORS[first] or
            a["version"]!=9 or b["version"]!=9):
        raise ValueError("different World Tour CLUT workload")
    for r,n in ((a,groups),(b,loads)):
        g=r["groups"]["load_clut"]
        if (g["commands"],g["loads"],g["eligible"],g["workgroups"])!=(commands,loads,loads,n):
            raise ValueError("changed CLUT command or workgroup population")
    matched(b,a)
    return dict(first=first,workload=control,descriptors=b["descriptors"],workgroups=[groups,loads],
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=matched(a,b))


def column_dispatch(clocks,first):
    a,b=clocks[15],clocks[50]
    signatures=[d["signature"] for d in b["draws"] if d["path"]=="columns"]
    if (first not in COLUMN_DESCRIPTORS or (a["mode"],b["mode"])!=(15,50) or
            (a["first"],b["first"])!=(first,first) or tuple(signatures)!=COLUMN_SIGNATURES[first] or
            (a["descriptors"],b["descriptors"])!=COLUMN_DESCRIPTORS[first]):
        raise ValueError("different World Tour column stream or selectors")
    matched(b,a)
    return dict(first=first,workload=a["workload"],descriptors=b["descriptors"],signatures=signatures,
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=matched(a,b))


def substitution_dispatch(clocks,first,mode):
    control=SUBSTITUTIONS[mode]
    if not {control,mode}<=clocks.keys(): raise ValueError("missing substitution clock arms")
    a,b=clocks[control],clocks[mode]
    if (a["mode"],b["mode"],a["first"])!=(control,mode,first):
        raise ValueError("wrong substitution clock arms")
    matched(b,a)
    return dict(first=first,workload=a["workload"],descriptors=b["descriptors"],
                gpu_ms=[a["ms_per_field"],b["ms_per_field"]],matched=matched(a,b))


def lane_dispatch(clocks,first):
    return substitution_dispatch(clocks,first,51 if first==8700 else 52)


def inset_dispatch(clocks,first):
    return substitution_dispatch(clocks,first,53 if first==8700 else 54)


def overlay_dispatch(clocks,first):
    return substitution_dispatch(clocks,first,55 if first==8700 else 56)


def raw_dispatch(clocks,first):
    return substitution_dispatch(clocks,first,62)


def dual_dispatch(clocks,first):
    return substitution_dispatch(clocks,first,63)


def matched(left,right):
    """Compare complete dispatches only, where all physical descriptors match."""
    for r in (left,right):
        if r["mode"] in TILE_CONTROL and not matched_suite(r["mode"],r["version"]):
            raise ValueError("unexpected tile material clock version")
    dual=left["mode"] in DUAL_CONTROL or right["mode"] in DUAL_CONTROL
    if dual:
        trial,base=(left,right) if left["mode"] in DUAL_CONTROL else (right,left)
        rows=[(r["field"],r["serial"],r["index"],r["prims"]) for r in trial["draws"] if r["path"]=="dual"]
        if ((base["mode"],base["first"],trial["first"])!=(26,8700,8700) or
                (base["descriptors"],trial["descriptors"])!=DUAL_DESCRIPTORS or
                rows!=[(8700+i,5+i,87,n) for i,n in enumerate((551,560,563,562,560,578,571,570))]):
            raise ValueError("different dual T8 clock, population or selectors")
    raw=left["mode"] in RAW_CONTROL or right["mode"] in RAW_CONTROL
    if raw:
        trial,base=(left,right) if left["mode"] in RAW_CONTROL else (right,left)
        rows=[(r["field"],r["index"],r["prims"]) for r in trial["draws"] if r["path"]=="raw"]
        if ((base["mode"],base["first"],trial["first"])!=(26,8700,8700) or
                (base["descriptors"],trial["descriptors"])!=RAW_DESCRIPTORS or
                rows!=[(8700+i,157,n) for i,n in enumerate((48,45,48,41,43,42,41,46))]):
            raise ValueError("different DTM raw prefix clock, population or selectors")
    overlay=left["mode"] in OVERLAY_CONTROL or right["mode"] in OVERLAY_CONTROL
    if overlay:
        trial,base=(left,right) if left["mode"] in OVERLAY_CONTROL else (right,left)
        first=trial["first"]
        rows=[r for r in trial["draws"] if r["path"]=="overlay"]
        if (trial["mode"]!=(55 if first==8700 else 56) or base["mode"]!=OVERLAY_CONTROL[trial["mode"]] or
                first!=base["first"] or first not in OVERLAY_DESCRIPTORS or
                (base["descriptors"],trial["descriptors"])!=OVERLAY_DESCRIPTORS[first] or
                [r["field"] for r in rows]!=list(range(first,first+8)) or
                sum(r["prims"] for r in rows)!={8700:2186,5480:1548,6100:919}[first]):
            raise ValueError("different T8H clock, population or selectors")
    inset=left["mode"] in INSET_CONTROL or right["mode"] in INSET_CONTROL
    if inset:
        trial,base=(left,right) if left["mode"] in INSET_CONTROL else (right,left)
        first=trial["first"]
        rows=[r for r in trial["draws"] if r["path"]=="inset"]
        if (trial["mode"]!=(53 if first==8700 else 54) or base["mode"]!=INSET_CONTROL[trial["mode"]] or
                first!=base["first"] or first not in INSET_DESCRIPTORS or
                (base["descriptors"],trial["descriptors"])!=INSET_DESCRIPTORS[first] or
                [r["field"] for r in rows]!=[f for f in range(first,first+8) for _ in range(6 if first==8700 else 5)] or
                sum(r["prims"] for r in rows)!={8700:8049,5480:6894,6100:4677}[first]):
            raise ValueError("different CT32/Z16S clock, population or selectors")
    lanes=left["mode"] in LANE_CONTROL or right["mode"] in LANE_CONTROL
    if lanes:
        trial,base=(left,right) if left["mode"] in LANE_CONTROL else (right,left)
        first=trial["first"]
        sizes=(24,64) if first==8700 else (28,32)
        actual=[(r["field"],r["prims"]) for r in trial["draws"] if r["path"]=="lanes"]
        if (trial["mode"]!=(51 if first==8700 else 52) or base["mode"]!=LANE_CONTROL[trial["mode"]] or
                first!=base["first"] or first not in LANE_DESCRIPTORS or
                (base["descriptors"],trial["descriptors"])!=LANE_DESCRIPTORS[first] or
                actual!=[(f,n) for f in range(first,first+8) for n in sizes]):
            raise ValueError("different CT16 lane clock, population or selectors")
    columns=left["mode"] in COLUMN_CONTROL or right["mode"] in COLUMN_CONTROL
    if columns:
        trial,base=(left,right) if left["mode"] in COLUMN_CONTROL else (right,left)
        first=trial["first"]
        if (base["mode"]!=15 or first!=base["first"] or
                [r["field"] for r in trial["draws"] if r["path"]=="columns"]!=list(range(first,first+8))):
            raise ValueError("unmatched World Tour columns or control")
    sweep=left["mode"] in SWEEP_CONTROL or right["mode"] in SWEEP_CONTROL
    if sweep:
        if ({left["mode"],right["mode"]}!={26,49} or
                any(r["first"]!=8700 or r["descriptors"]!=SWEEP_DESCRIPTORS[r["mode"]]
                    for r in (left,right))):
            raise ValueError("unexpected DTM sweep descriptors or control")
        trial=left if left["mode"]==49 else right
        if [r["field"] for r in trial["draws"] if r["path"]=="sweep"]!=list(range(8700,8708)):
            raise ValueError("missing DTM clear")
    sprite=left["mode"] in SPRITE_CONTROL or right["mode"] in SPRITE_CONTROL
    if sprite:
        candidate,control=(left,right) if left["mode"] in SPRITE_CONTROL else (right,left)
        if SPRITE_CONTROL[candidate["mode"]]!=control["mode"] or "sprite16" not in candidate["groups"]:
            raise ValueError("unmatched or absent CT16 draws")
    increment=left["mode"] in FEEDBACK_TRIALS or right["mode"] in FEEDBACK_TRIALS
    if increment:
        trial,base=(left,right) if left["mode"] in FEEDBACK_TRIALS else (right,left)
        first=trial["first"]
        if (base["mode"]!=43 or first!=base["first"] or not matched_suite(trial["mode"],trial["version"]) or
                base["descriptors"]!=FEEDBACK_DESCRIPTORS.get(first) or
                trial["descriptors"]!=FEEDBACK_INCREMENT_DESCRIPTORS[trial["mode"]].get(first)):
            raise ValueError("different decoded feedback control")
        if trial["mode"] in FEEDBACK_INSET:
            rows=[r for r in trial["draws"] if r["path"]=="inset"]
            if (trial["feedback_workload"]!=INSET_ONLY[first] or
                    [r["field"] for r in rows]!=[f for f in range(first,first+8) for _ in range(6)] or
                    sum(r["prims"] for r in rows)!={8700:8049,9350:3929,9384:4227,9430:5312}[first]):
                raise ValueError("different Inset-only work after reversing Feedback")
            for a,b in zip(base["draws"],trial["draws"],strict=True):
                if a["path"]!=b["path"] and (a["path"],b["path"])!=("fallback","inset"):
                    raise ValueError("Inset changed a Feedback selector")
        if trial["mode"] in FEEDBACK_PREFIX:
            changed=[r for r in trial["draws"] if r["path"]=="prefix"]
            if ([r["field"] for r in changed]!=(list(range(9384,9392)) if first==9384 else []) or
                    sum(r["prims"] for r in changed)!=(63772 if first==9384 else 0)):
                raise ValueError("missing or misplaced specialization of decoded feedback")
            for a,b in zip(base["draws"],trial["draws"],strict=True):
                want="prefix" if first==9384 and a["path"]=="feedback" and a["prims"]>=7000 else a["path"]
                if b["path"]!=want: raise ValueError("changed unrelated feedback selector")
    upload=left["mode"] in UPLOAD_MODES or right["mode"] in UPLOAD_MODES
    if upload:
        trial,base=(left,right) if left["mode"] in UPLOAD_MODES else (right,left)
        if UPLOAD_MODES[trial["mode"]]!=base["mode"] or min(left["version"],right["version"])<4:
            raise ValueError("missing upload control or descriptors")
        if trial["mode"] in TOUR_JOIN:
            if (trial["version"]!=16 or base["first"]!=trial["first"] or
                    base["descriptors"]!=TOUR_DESCRIPTORS[trial["first"]] or
                    trial["descriptors"]!=TOUR_UPLOAD_DESCRIPTORS[trial["first"]]):
                raise ValueError("changed original Tour control or window")
            for r in (base,trial): tour_population(r)
    # Tour is already active on both arms of the upload increment. Compare
    # the actual selectors, not a reconstruction of the older mode 15.
    feedback=not (upload or increment) and (left["mode"] in PROMOTION_CONTROL or right["mode"] in PROMOTION_CONTROL)
    if feedback:
        trial,base=(left,right) if left["mode"] in PROMOTION_CONTROL else (right,left)
        tag="feedback" if trial["mode"] in FEEDBACK_CONTROL else "prefix"
        tour=trial["mode"] in TOUR_CONTROL
        if (PROMOTION_CONTROL[trial["mode"]]!=base["mode"] or min(left["version"],right["version"])<6 or
                tag not in trial["groups"] and (tag!="prefix" or trial["first"]==9384)):
            raise ValueError("missing feedback promotion or baseline")
        if tour:
            tour_population(trial)
        elif tag=="prefix":
            changed=[d for d in trial["draws"] if d["path"]==tag]
            expected=trial["first"]==9384
            if ([d["field"] for d in changed]!=(list(range(9384,9392)) if expected else []) or
                    sum(d["prims"] for d in changed)!=(63772 if expected else 0)):
                raise ValueError("wrong prefix clock population")
    palette=not (sprite or upload or feedback) and (left["mode"] in (34,35) or right["mode"] in (34,35))
    if palette and (left["mode"] not in PALETTE or right["mode"] not in PALETTE or
                    not left["palette_workload"] or not right["palette_workload"]):
        raise ValueError("palette timing needs source descriptors and a matched raster path")
    if left["mode"] in CLUT_CONTROL or right["mode"] in CLUT_CONTROL:
        if {left["mode"],right["mode"]}!={15,48} or left["version"]!=9:
            raise ValueError("unmatched World Tour CLUT trial")
        palette=True
    key="feedback_workload" if feedback else "upload_workload" if upload else "palette_workload" if palette else "workload"
    if left[key]!=right[key] or left["version"]!=right["version"] or left["tick"]!=right["tick"]:
        raise ValueError("unmatched command or geometry stream")
    groups=defaultdict(Counter)
    if upload:
        removed=uploads.verify_merges(base["upload_plan"],trial["upload_plan"])
        a,b=[r["groups"]["upload"] for r in (left,right)]
        if base["commands"]-trial["commands"]!=removed: raise ValueError("unexpected dispatch reduction")
        groups["upload -> upload"].update(commands=a["commands"],after_commands=b["commands"],
                                         removed=removed,records=a["records"],pixels=a["pixels"],
                                         before_ticks=a["ticks"],after_ticks=b["ticks"])
    for a,b in zip(left["draws"],right["draws"],strict=True):
        if upload and a["path"]!=b["path"]: raise ValueError("upload trial changed a raster selector")
        if dual and a["path"]!=b["path"] and {a["path"],b["path"]}!={"general","dual"}:
            raise ValueError("dual T8 trial changed an unrelated raster")
        if raw and a["path"]!=b["path"] and {a["path"],b["path"]}!={"fallback","raw"}:
            raise ValueError("raw CT32 trial changed an unrelated raster")
        if overlay and a["path"]!=b["path"] and {a["path"],b["path"]}!={"fallback","overlay"}:
            raise ValueError("T8H trial changed an unrelated raster")
        if inset and a["path"]!=b["path"] and {a["path"],b["path"]}!={"fallback","inset"}:
            raise ValueError("CT32/Z16S trial changed an unrelated raster")
        if lanes and a["path"]!=b["path"] and {a["path"],b["path"]}!={"fallback","lanes"}:
            raise ValueError("CT16 lane trial changed an unrelated raster")
        if columns and a["path"]!=b["path"] and {a["path"],b["path"]}!={"fallback","columns"}:
            raise ValueError("column trial changed an unrelated draw")
        if sweep and a["path"]!=b["path"] and {a["path"],b["path"]}!={"general","sweep"}:
            raise ValueError("sweep changed an unrelated raster")
        if (feedback and a["path"]!=b["path"] and {a["path"],b["path"]}!={tag,"fallback"} and
                not (tour and {a["path"],b["path"]}=={"mobile","tour"})):
            raise ValueError("feedback promotion changed another path")
        if sprite and a["path"]!=b["path"] and {a["path"],b["path"]}!={"sprite16","fallback"}:
            raise ValueError("CT16 trial changed an unrelated raster")
        if left["mode"] in INDEXED and right["mode"] in INDEXED:
            # Only general batches can move to or from a new specialization.
            # Keep this check symmetric so either ordering can be audited.
            for old,new,x,y in ((left,right,a,b),(right,left,b,a)):
                if x["path"]==y["path"] or x["path"]=="general": continue
                family=(32,33) if x["path"]=="solid" else (31,32)
                if (y["path"]!="general" or x["path"]=="fallback" or
                        old["mode"] not in family or new["mode"] in family):
                    raise ValueError("inconsistent TOCA material selection")
        pair=a["path"]+" -> "+b["path"]
        groups[pair].update(commands=1,prims=a["prims"],before_ticks=a["ticks"],after_ticks=b["ticks"])
    if palette:
        a,b=[r["groups"].get("load_clut") for r in (left,right)]
        if not a or not b or not a["eligible"]: raise ValueError("missing palette clock coverage")
        groups["load_clut -> load_clut"].update(commands=a["commands"],loads=a["loads"],
                                                before_ticks=a["ticks"],after_ticks=b["ticks"])
    for row in groups.values():
        for key in ("before","after"): row[key+"_ms"]=row[key+"_ticks"]*left["tick"]/8e6
    return dict(groups)
