"""Verify SPU2 production and AAudio progress independently of presentation and calibration."""
from collections import Counter,namedtuple
import hashlib

from audio_budget import EE,NS,RATE,drought
from rig_report import quantile
from toca_affinity import APKS as AFFINITY_APKS
from toca_origins import APKS as ORIGIN_APKS


Sample=namedtuple("Sample","phase index calls frames accepted shorts errors ns active first_write "
                  "last_write longest_gap written read xruns state before status position timestamp after")
Config=namedtuple("Config","version first last detail rate channels format burst capacity buffer "
                  "performance sharing device")

# These v22 probes record the actual surface result. They qualify only the
# foreground trial, never a clock or speed comparison on an older suite.
PRESENT_APKS={"toca2":"4b3d2b4b4932cdfa28255ca0134ad478d933cddc955dc656e9b636fe46a47bba",
              "toca3":"76990aa1a4c5a5117754c84642b4fc8cb2db563f603d7407c311233d633bba15"}
PRESENT_ARMS={"toca2":[26,43],"toca3":[15,47]}
MINUTE_APKS={"toca2":"fa1c1cb71cfc5ba653ac20be7f1c02dac3c41fd5e865009d0f914e8851331547",
             "toca3":"249865e4bb7caffe53112b4e24b1211e511d99017f6b6510e5e7e317dd3a5567"}
CLOCK_APKS={"toca2":"f857c1e095a9a20017243fd2b0a42fb6047e381144680e55af8ae0f4ae4e06b1",
            "toca3":"cabf4d1d19b037de8ffaf8dda184daff79449685b7ab5cf99b9cf854e4fb5d3f"}
SPLIT_APKS={"toca2":"2a4fcdd92c8bb1311bcee1cdee0d591db0697acac6754cf3def459c72c10c472",
            "toca3":"e5d59695922d8bee121c7ecab2f035f2129c5bdd6e2bcc3853180e2aea2c03f1"}
GRID_APKS={"toca2":"3d73b50ca7960c26943e66e35b8acd45207f7df460179202ee6820316ecb4e54",
           "toca3":"58ec6f24ba855b4c5cbb19a0aaf45392f02d55f062b500f8887d0eff9bac97d2"}
PLACE_APKS={"toca2":"90d4911756fba54771934b24629ff3c965459f0a0554ac9457cad59a70497bd5"}
UNPACK_APKS={"toca2":"d6b9d9682a193af5964ad7eda7fe85143720da3075ea61069da04af2c123b538",
             "toca3":"961566551ad288f144e124bbedf67e9217c956ada67a09cc64bd131bb0c15f3b"}
STREAM_APKS={"toca2":"6a84772833bbd29b6a92a43d481dd176180cd637608790dabe2ed8f69e5057af",
             "toca3":"53102e12a883818da8df9892c8018129bc77e59b03eb6c89594a286952885444"}
BURST_APKS={"toca2":"eb0e1cbbc7191ca898fa0610078375c5e4855965f58a63ba9b5029e89acb64f6",
            "toca3":"0802ebb729cb56bb347811f29cd48bf7d1e9df7fffbbd2c6298dd1744f1b1d3a"}
LEAF_APKS={"toca2":"e6fbed7d766e8850a315c3102c82cb93dcc10524d70ed701b3b60cfd5d36e12d",
           "toca3":"f8b1920c353d44c8bc9b839de7347cf06d8ab89227730880b552885f38028113"}
MATRIX_APKS={"toca2":"1cc55bc30e17bda16bb6d31898d20f5b4786287e088495f9076ef2968e23e376",
             "toca3":"8e91700564e6be723b0d21f469a7b368bedfc5f83aae1b9215c42ffd596533ff"}
CLIP_APKS={"toca2":"8410f91a55a245b6f1e73dae4e46a828232e47ae4a1b53b160778b10505d9eae",
           "toca3":"3d310871f354c16e596578caa5578e52cdf6858ea2c30b491c034783d464bb39"}
BOX_APKS={"toca3":"af0d11594598cec80e62822652fc19626c5e85a6e9dc7fe4bf927fb0aba48d12"}
ESUM_APKS={"toca3":"ceae45dd3755f0121948ca759d019df43ddd40c97d670c045884057bef18485a"}
RECIP_APKS={"toca2":"f38c9a152833af890b2249c7bae92df2fc0706c62be768e034d6f39e5f49471f",
            "toca3":"62d5de3ef3878ba8fef60847dfa7311c8b067864b67f933c2a6ff2bafe030ac6"}
NORMAL_APKS={"toca2":"9b4743334d5a12cc4524efe56832d1204507ea198b7a91b1a56839a5eb93ae8a",
             "toca3":"54ad4af9b7b12795ff34e41019207fa2c8f3d8665b37dfbae84d98a96bc80f73"}
POSITION_APKS={"toca2":"e567636983e2dc212ce403ae442885b25c03bfc05e8ec5de635dbcf015d0dd46",
               "toca3":"a7686f9b1ab40b6d6609dcae6f0f553a9b8ff70bad33c7ec423ee0366bbcafca"}
FIXED_APKS={"toca2":"fe5d2f2cc73669bd6c6ecce16504cba148f1ee54cbb0aadcdcf0141094e66844",
            "toca3":"5b0ab594f18bf392806fc5f284b65bf7c119018b30d1a94197b870d59e4e0d5e"}
SAMPLE_APKS={"toca2":"a8f5aa32a79eb58019785cc804780a6a7f2c6d0d2ec961c485c8b262b70f08bf",
             "toca3":"c91678192ca20f8f018732b300c3fad266253b89e054e25c1b450b5b69c6cf21"}
PATH1_APKS={"toca2":"9b4969493caf17fc357e60da43da66b84b4df65bc729abe73d1cbd1b44c52c67",
            "toca3":"3258feed01514a3c09269a5da2ff1b8abb6e7b268e89d71992c10ce78385fa60"}
GROUP_APKS={"toca2":"4b8730167df0a9bb26fc731e301099eb36369e5fdec8e413c9b84827cac44d64",
            "toca3":"9aee9a66502bf6b877486ddd8abf91bd6d1ab3453dfa478ad7b28b05783aa45e"}
HINT_APKS={"toca2":"bd357b834db25c9c5a724938542fd40ccdaced4a161e15704a17c9af92541bda",
           "toca3":"1dd553dc53f8af95d15cab468c233f3cb69bee4e13f267644c9a9acd40c5b067"}
ROLE_APKS={"toca2":"8fcda3c6a510d1c6037e33fb5df94abb2870ade38c95f6327ae3619959254b47",
           "toca3":"75b570560ab90b32a817b705e221a8bc4ac570efcff135e92c31ab3546dc5420"}
RAM_APKS={"toca2":"931252f065b1e3b9f06bf5322782ff0a65ec71a7004b887195fda3bca297d6dc",
          "toca3":"fb8ad63cd46335719313f2fd69139131a775e4a000b2bf10838120b4194d4343"}
BUNDLE_APKS={"toca2":"d1bc8cfe8f568eb62381e8309e2b49f95acc74aee4ed3948312355837eefffcf",
             "toca3":"b52e7eb2e1ddc897ca1c0187a5bdd8feb4f6bd6f5895aa29f99bb1faffddb1d9"}
SERIAL={"unpack":UNPACK_APKS,"stream":STREAM_APKS,"burst":BURST_APKS,
        "leaf":LEAF_APKS,"matrix":MATRIX_APKS,"clip":CLIP_APKS,"box":BOX_APKS,"esum":ESUM_APKS,"path1":PATH1_APKS,
        "group":GROUP_APKS,"hint":HINT_APKS,"role":ROLE_APKS,"ram":RAM_APKS,"recip":RECIP_APKS,
        "normal":NORMAL_APKS,"position":POSITION_APKS,"bundle":BUNDLE_APKS,"fixed":FIXED_APKS}
SELECTOR={"unpack":"unpack","stream":"unpack","burst":"unpack",
          "leaf":"leaf","matrix":"leaf","clip":"leaf","box":"leaf","esum":"leaf",
          "path1":"path1","group":"group","hint":"hint","role":"role","ram":"ram","recip":"leaf","normal":"leaf",
          "position":"leaf","bundle":"bundle","fixed":"leaf"}
MINUTE_TAPES={"toca2":"fafa0c7f0cefc3009e7cacbed2fdf52cc2c97affddecd742fe464ea3d2f1bc54",
              "toca3":"e1d7f37523579a3a7a862f0296aa5ff67b2cb65b4d2aef569e93a1cb0b6caf9c"}
# Both complete VIF1 lines from the pinned serial Linux census, including
# the untouched 0x64 commands and the number of deferred program starts.
MINUTE_VIF1={"toca2":"8e104b26b9b4219b7e0ac8c51a61873082af69a393e535b9cfea910c64d53ac4",
             "toca3":"2967264dac2f5fed9785ed04d886b41e49e7f24116c37ff1556d392e4c1b371a"}
TIMED_BUILDS=(CLOCK_APKS,SPLIT_APKS,GRID_APKS,PLACE_APKS,AFFINITY_APKS,SAMPLE_APKS,ORIGIN_APKS,*SERIAL.values())
TIMED={digest for builds in TIMED_BUILDS for digest in builds.values()}
FOREGROUND=set(PRESENT_APKS.values())|set(MINUTE_APKS.values())|TIMED
LEGACY_APKS={"toca2":"2d5f9f59b5f4bdfdf295a2a45ae84b008dd9a5ae98fd92597a0c2383ff3ee15e",
             "toca3":"aee8e7a8ebe6222990cea7440c0a18312ecfdf65f2f80075a4181a8a0787b430"}


def minute_apk(game,digest):
    return any(game in builds and builds[game]==digest for builds in (MINUTE_APKS,*TIMED_BUILDS))


def check_vif1(text,game):
    rows=[line for line in text.splitlines() if line.startswith("[vif1]")]
    if len(rows)!=2 or hashlib.sha256("\n".join(rows).encode()).hexdigest()!=MINUTE_VIF1[game]:
        raise ValueError("different minute VIF1 commands or deferred starts")


def present_screen(game,digest,suite,modes):
    return (suite==22 and game in PRESENT_APKS and (digest==PRESENT_APKS[game] or minute_apk(game,digest)) and
            list(modes)==PRESENT_ARMS[game])


def common_micro(game,digest,suite,tests):
    """Compare only shared fixtures; preserve both complete native receipts on disk."""
    if not present_screen(game,digest,suite,list(tests)[2:]) or list(tests)[:2]!=[0,4]:
        raise ValueError("unmatched foreground micro suite")
    if game=="toca2": return tests
    # ordered_micro.hpp runs one extra partial CLUT inheritance check on
    # Taps, not on TapsTour. It spans three uploads separated by two cuts.
    base=tests[15].copy()
    extra=base.pop("inherit",None)
    counters=("loads","commands","cuts")
    if (extra!=dict(loads=4101,cuts=2,partial=4099,comparisons=1,words=1048576,groups=0,invalid=0)
            or "inherit" in tests[47] or any("dual_test" not in tests[m] for m in tests)
            or tuple(base.get("ring",{}).get(k) for k in counters)!=(10291,12,5)
            or tuple(tests[47].get("ring",{}).get(k) for k in counters)!=(6190,9,3)):
        raise ValueError("unexpected World Tour inheritance fixture")
    base["ring"]=dict(base["ring"],loads=6190,commands=9,cuts=3)
    return {**tests,15:base}


def surface(text,rows):
    """Narrow the enclosing GS bounds only after matching every call, including lead-in."""
    bounded={}
    previous=0
    for (f,row),line in zip(rows.items(),text.splitlines(),strict=True):
        begin,end,status=map(int,line.split())
        if (row[0]!=f or status!=1 or begin!=row[10] or
                not previous<row[2]<=begin<end<=row[3]):
            raise ValueError(f"{f}: failed or ambiguous TOCA surface present")
        previous=row[3]
        bounded[f]=[*row[:3],end,*row[4:]]
    if not bounded: raise ValueError("empty TOCA surface journal")
    return bounded


def timestamps(samples):
    """Keep availability, stale samples and discontinuities separate from reported frame counts."""
    good=[s for s in samples if s.status==0]
    stale=sum(a.timestamp==b.timestamp and a.position==b.position for a,b in zip(good,good[1:]))
    broken=sum(a.timestamp>b.timestamp or a.position>b.position or
               (a.timestamp==b.timestamp and a.position!=b.position) for a,b in zip(good,good[1:]))
    result=dict(status=dict(sorted(Counter(str(s.status) for s in samples).items())),
                valid=len(good),stale=stale,discontinuities=broken)
    if len(good)>=2 and not broken:
        ns=good[-1].timestamp-good[0].timestamp
        frames=good[-1].position-good[0].position
        if ns>0 and frames>0:
            result.update(frames=frames,ns=ns,frames_per_s=frames*NS/ns)
    return result


def delta(a,b):
    return {k:getattr(b,k)-getattr(a,k) for k in
            ("calls","frames","accepted","shorts","errors","ns","active","written","read","xruns")}


def interval(a,b,frames,*,silence=False):
    d=delta(a,b)
    lost=d["frames"]-d["accepted"]
    if (min(d.values())<0 or d["frames"]!=frames or d["calls"]*32!=frames or
            d["written"]!=d["accepted"] or d["active"]>d["calls"] or
            d["errors"]+d["shorts"]>d["calls"] or
            not 32*d["errors"]+d["shorts"]<=lost<=32*(d["errors"]+d["shorts"]) or
            d["ns"]>b.before-a.after or not frames and d["ns"]):
        raise ValueError(f"{b.phase}/{b.index}: inconsistent AAudio write counts")
    if silence:
        if any((b.active,b.first_write,b.last_write,b.longest_gap)):
            raise ValueError("calibration contains game output")
    elif not (a.after<=b.first_write<=b.last_write<=b.before and
              (b.first_write-a.last_write if a.last_write else 0)<=b.longest_gap<=
              b.last_write-(a.last_write or b.first_write) and
              d["ns"]<=b.last_write-b.first_write):
        raise ValueError("SPU2 writes outside the measured interval")
    return d


def endpoint(text,rows,first,last,hz,detail,*,grid_host=None):
    lines=text.splitlines()
    if not lines or not lines[0].startswith("S ") or len(lines[0].split())!=14:
        raise ValueError("missing TOCA endpoint")
    cfg=Config(*map(int,lines[0].split()[1:]))
    if (cfg[:7]!=(1,first,last,int(detail),RATE,2,1) or not 0<cfg.buffer<=cfg.capacity or
            cfg.burst<=0 or cfg.sharing not in (0,1) or hz not in (50,60) or last<=first):
        raise ValueError("unexpected AAudio format or window")
    stride=last-first
    if grid_host is not None:
        if ((first,hz) not in ((8700,50),(7700,60)) or stride not in (60*hz,1200*hz) or
                stride==1200*hz and detail or list(grid_host)!=list(rows) or max(rows)!=last or
                any(rows[f][4]!=r[0] for f,r in grid_host.items())):
            raise ValueError("unmatched endurance clock or duration")
        stride=60*hz
    schedule=[(0,0)]
    schedule.extend((1,f) for f in range(first,last+1,1 if detail else stride))
    if detail:
        for phase,n in ((2,75),(3,12),(4,75)):
            schedule.extend((phase,i) for i in range(n+1))
    phases=[[] for _ in range(5)]
    prev=None
    for pair,line in zip(schedule,lines[1:],strict=True):
        parts=line.split()
        if len(parts)!=len(Sample._fields)+1 or parts[0]!="A":
            raise ValueError("malformed AAudio record")
        s=Sample(*map(int,parts[1:]))
        if (s[:2]!=pair or min(s[2:15])<0 or not 0<s.before<=s.after or
                s.state not in ((3,4) if not s.phase else (4,)) or s.status>0 or
                not s.status and (s.position<0 or s.timestamp<=0) or
                prev and (prev.after>=s.before or min(s[k]-prev[k] for k in (12,13,14))<0)):
            raise ValueError(f"{pair}: invalid AAudio boundary, stream state or clock")
        if s.phase==0 and any(s[2:13]):
            raise ValueError("writes before the game sink was installed")
        if s.phase==1:
            f=s.index
            if not (rows[f][1]<=s.before and (f==last or s.after<rows[f+1][1]) and
                    0<s.first_write<=s.last_write<=rows[f][1] and s.written==s.accepted):
                raise ValueError("AAudio and vblank windows differ")
            if f==first:
                if not s.calls: raise ValueError("missing warmup audio")
                interval(prev,s,s.frames)
            else:
                interval(prev,s,(f-prev.index)*(RATE//hz))
        if s.phase>=2:
            if s.phase==2 and not s.index:
                if any(s[2:12]) or s.written!=prev.written:
                    raise ValueError("nonempty post-race calibration")
            else:
                frames=960 if s.index and s.phase!=3 else 0
                interval(prev,s,frames,silence=True)
                if s.index and s.phase==3 and s.before-prev.after<20_000_000:
                    raise ValueError("missing starvation interval")
        phases[s.phase].append(s)
        prev=s
    game=phases[1]
    a,b=game[0],game[-1]
    n=last-first
    times=[rows[f][1] for f in range(first,last+1)]
    if any((grid_host is None and rows[f+1][4]-rows[f][4]!=EE//hz) or rows[f+1][1]<=rows[f][1]
           for f in range(first,last)):
        raise ValueError("guest clock discontinuity")
    elapsed=times[-1]-times[0]
    race=delta(a,b)
    if not race["read"]: raise ValueError("no AAudio consumption")
    race.update(guest_frames_per_field=RATE//hz,wall_ns=elapsed,accepted_per_s=race["accepted"]*NS/elapsed,
                write_ms_per_field=race["ns"]/n/1e6,signal=bool(race["active"]),
                longest_gap_ms=max(s.longest_gap for s in game[1:])/1e6,
                deficit_ms=elapsed/1e6-race["accepted"]*1000/RATE,
                timestamps=timestamps(game),guest_drought=drought(times,first,hz),
                normalized={str(k):drought(times,first,hz,k) for k in (0,1,5,10)})
    result=dict(config=cfg._asdict(),initial_state=phases[0][0].state,race=race)
    if grid_host is not None and not detail:
        result["minutes"]=[dict(first=x.index,end=y.index,wall_ns=rows[y.index][1]-rows[x.index][1],
                                longest_gap_ns=y.longest_gap,**delta(x,y)) for x,y in zip(game,game[1:])]
    if detail:
        gaps=[r.longest_gap for r in game[1:]]
        worst=gaps.index(max(gaps))
        race.update(gap_after_field=first+worst,gap_p95_ms=quantile(gaps,.95)/1e6,
                    xrun_intervals=sum(v.xruns>u.xruns for u,v in zip(game,game[1:])),
                    timestamp_query_p95_ms=quantile([s.after-s.before for s in game],.95)/1e6,
                    silent_intervals=sum(v.active==u.active for u,v in zip(game,game[1:])))
        for name,group in zip(("continuous","pause","recovery"),phases[2:],strict=True):
            left,right=group[0],group[-1]
            duration=right.before-left.after
            d=delta(left,right)
            d.update(wall_ns=duration,accepted_per_s=d["accepted"]*NS/duration,timestamps=timestamps(group))
            if name!="pause":
                # Exclude the first 0.5 s of submitted audio to avoid pricing
                # the initial fill or a restart as steady-state throughput.
                steady=group[25:]
                d["steady"]=delta(steady[0],right)
                d["steady"].update(accepted_per_s=d["steady"]["accepted"]*NS/(right.before-steady[0].after),
                                   timestamps=timestamps(steady))
            result[name]=d
    return result
