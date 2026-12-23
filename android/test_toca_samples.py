"""Verify sampled PC ownership, field boundaries and exact ARM64 module binding."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zipfile

from pilot_manifest import file_hash
import toca_samples as sampling


SYMBOLS="""00000100 00000010 T first()
00000110 00000008 t second()
00000110 00000008 W alias()
00000118 00000004 d data
"""


class Sampling(unittest.TestCase):
    def test_noise_profiles_are_not_timed_pairs(self):
        from toca_hotspots import noise_arms,noise_spread
        from toca_split import PLACE_PLAN
        from rig_report import paired_noise
        aa=[20,22,23,21,21,21]
        results=[]
        trials=[]
        for i,(phase,cell,leaf) in enumerate(PLACE_PLAN[:11]):
            timer=dict(steps=200,wall_ns=1000000*200*(aa[i-5] if i>=5 else 20))
            results.append(dict(name=str(i),phase=phase,cell=cell,leaf=leaf,worker=False,manifest=str(i),
                                metrics=dict(wall_ms=timer["wall_ns"]/2e8),minute=dict(timer=timer),
                                audio=dict(race=dict(xruns=i))))
            if phase in ("profile","aa"): trials.append(dict(name=str(i),phase=phase,timer=timer,queue=dict(xruns=i)))
        refusal=dict(accepted=False,reason="noise",results=results,aa_ms=aa,noise_pct=paired_noise(aa,True))
        data=dict(diagnostic=True,trials=trials,supply=[dict(name="2"),dict(name="4")])
        arms=noise_arms(refusal,data,"leaf")
        self.assertEqual([r["arm"] for r in arms.values()],["stock","leaf"]+["stock"]*6)
        for bad in (dict(accepted=True),dict(noise_pct=1),dict(comparison={}),
                    dict(results=[*results[:-1],dict(results[-1],leaf=True)])):
            with self.assertRaises(ValueError): noise_arms(dict(refusal,**bad),data,"leaf")
        runs=[dict(name=t["name"],phase=t["phase"],wall_ms=t["timer"]["wall_ns"]/2e8,xruns=2*i,
                   pending=0,main=dict(cpu_ms=9),render=dict(cpu_ms=9)) for i,t in enumerate(trials)]
        blocks=[dict(first=f,runs=[dict(r,xruns=r["xruns"]//2) for r in runs]) for f in (0,100)]
        joined=dict(windows=[dict(first=0,end=200,runs=runs)],blocks=blocks)
        self.assertEqual([p["elapsed_ms"] for p in noise_spread(joined,aa)],[400,-400,0])
        blocks[0]["runs"][2]["xruns"]+=1
        with self.assertRaises(ValueError): noise_spread(joined,aa)

    def test_external_hits_require_an_exact_zero_pc_slot_and_local_call_word(self):
        import toca_origins as origin
        seg=dict(lo=256,hi=288)
        code=struct.pack("<4I",0x94000004,0xd63f0100,0x97fffffe,0xd503201f)
        checked=seg,sampling.index(SYMBOLS,seg),256,code,{272:SimpleNamespace(name="memcpy",section=0)}
        self.assertEqual(origin.instruction(256,checked),("first()","import/memcpy"))
        self.assertEqual(origin.instruction(260,checked),("first()","indirect"))
        self.assertEqual(origin.instruction(264,checked),("first()","direct/first()"))
        self.assertEqual(origin.instruction(268,checked),("-","not-call"))
        lines=[f"[pc-module] 100 200 {origin.PERIOD} 256 288"]
        blocks=[]
        for i in range(2):
            lines.extend([f"[outside] {i} 31 libc.so memcpy 100",f"[outside] {i} 32 - - 0",
                          f"[pc-block] {i} {7+i} 100 50 2","[pc-data]"+" 100"*31+" 0",
                          "[pc-data] 0"+" 100"*17])
            blocks.append(dict(thread=("main","render")[i],first=100,count=50,overruns=2,
                               functions={"external":2,"first()":48}))
        data=dict(tids=[7,8],blocks=blocks,totals={b["thread"]:b["functions"] for b in blocks})
        def verify(text): return origin.outside(text,checked,100,200,data)
        raw="\n".join(lines)
        self.assertEqual(verify(raw)["totals"]["main"][0],["libc.so","memcpy","first()","import/memcpy",1])
        for old,new in ((" 31 "," 30 "),(" 32 "," 31 "),("libc.so","private.so"),("libc.so","-"),
                        ("memcpy","other"),("memcpy 100","memcpy 101"),("memcpy 100","memcpy 120"),
                        ("5167000","2317000"),("outside] 0","outside] 1")):
            with self.assertRaises(ValueError): verify(raw.replace(old,new,1))
        for text in (raw+"\n"+lines[1],raw.replace(lines[1],""),raw.replace(lines[1],lines[2])):
            with self.assertRaises(ValueError): verify(text)

    def test_hotspots_bind_reversed_pair_to_the_original_producer(self):
        from copy import deepcopy
        from toca_hotspots import producers
        from toca_split import PLACE_PLAN
        results=[]
        trials=[]
        for i,(phase,cell,stream) in enumerate(PLACE_PLAN):
            timer={"steps":3000,"wall_ns":60000000000+i}
            results.append(dict(name=str(i),phase=phase,cell=cell,stream=stream,manifest=str(i),
                                minute=dict(timer=timer),audio=dict(race=dict(xruns=i))))
            if phase not in ("oracle","verify"):
                trials.append(dict(name=str(i),phase=phase,timer=timer.copy(),queue=dict(xruns=i)))
        audit=dict(results=results,comparison=dict(xruns=dict(stock=[11,14,15],stream=[12,13,16])))
        arms=producers(audit,dict(trials=trials))
        self.assertEqual([r["arm"] for r in arms.values()][-6:],["stock","stream","stream","stock","stock","stream"])
        for field in ("name","phase","timer","queue"):
            bad=deepcopy(trials)
            bad[-4][field]=bad[-5][field] if field!="phase" else "aa"
            with self.assertRaises(ValueError): producers(audit,dict(trials=bad))
        for bad in (trials[:-1],trials[::-1],trials+trials[-1:]):
            with self.assertRaises(ValueError): producers(audit,dict(trials=bad))
        results[13]["stream"]=False
        with self.assertRaises(ValueError): producers(audit,dict(trials=trials))
        results[13]["stream"]=True
        audit["comparison"]["xruns"]["stock"].reverse()
        with self.assertRaises(ValueError): producers(audit,dict(trials=trials))

    def test_hotspots_use_marker_keys_and_do_not_credit_missed_or_ambiguous_pcs(self):
        import toca_hotspots as hot
        key="C25CC7A60EED068B"
        function="mobile_gen::vu1_"+key
        scan="ps2::gif::(anonymous namespace)::scan(Path&)"
        self.assertEqual(hot.family(scan),"gif_scan")
        self.assertEqual(hot.family("void ps2::vif::(anonymous namespace)::unpack_fast<1>()"),"vif_unpack")
        self.assertEqual(hot.family("std::vector<"+scan+">::size()"),"other")
        self.assertEqual(hot.family(function+"() | "+scan),"aliases")
        self.assertEqual(hot.family("ps2::gs::queue::post()"),"gs_queue")
        fns={function+"()":24,function+"_c()":11,"unmapped":2,"external":13}
        rows=[dict(first=f,thread=t,cpu_ms=125.,functions=fns,count=50,overruns=4)
              for t in hot.THREADS for f in (200,100)]
        sample=dict(blocks=rows,totals={t:{s:n*2 for s,n in fns.items()} for t in hot.THREADS})
        clocks=dict(cpu_ms=1.25,cores={"4":100},policy3={"1920000":12},policy7={})
        profile=[dict(first=f,threads={t:clocks for t in hot.THREADS}) for f in (0,100,200)]
        def verify(rows):
            return hot.samples_by_thread(dict(sample,blocks=rows),hot.keyed(profile,100,300),100,300)
        main=hot.cpu(profile[1:],"main",verify(rows))
        self.assertEqual(main["hits"],{"vu1/"+key:70,"unmapped":4,"external":26})
        self.assertEqual((main["count"],main["overruns"]),(100,8))
        for change in (dict(first=100),dict(first=0),dict(cpu_ms=130.),dict(count=51),dict(thread="render"),
                       dict(functions={"external":50})):
            with self.assertRaises(ValueError): verify([dict(rows[0],**change),*rows[1:]])

    def test_sampling_cannot_be_an_entry_or_a_comparison(self):
        from toca_minute import trials,entry
        plan=trials(None,False,False,False,samples=True)
        self.assertEqual(plan,[("oracle",2,False,None,None),("verify",3,False,None,None),
                               ("profile",3,False,None,None)])
        with self.assertRaises(ValueError): entry([dict(phase=p,cell=c) for p,c,*rest in plan])
        for i in range(5):
            options=[False]*5
            options[i]=True
            with self.assertRaises(ValueError): trials(*options,samples=True)

    def test_map_binds_code_table_and_package(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            apk=root/"pilot.apk"
            meta=root/"module.json"
            table=root/"symbols.nm.gz"
            code=bytearray(288)
            code[:6]=b"\x7fELF\x02\x01"
            struct.pack_into("<H",code,18,183)
            struct.pack_into("<Q",code,32,64)
            struct.pack_into("<HH",code,54,56,1)
            struct.pack_into("<II6Q",code,64,1,5,256,256,0,32,32,4)
            def pack():
                with zipfile.ZipFile(apk,"w") as z: z.writestr("lib/arm64-v8a/libpilot.so",code)
                return file_hash(apk)
            digest=pack()
            segment=dict(lo=256,hi=288,sha256=hashlib.sha256(bytes(32)).hexdigest())
            table.write_bytes(gzip.compress(SYMBOLS.encode()))
            data=dict(native=hashlib.sha256(code).hexdigest(),segment=segment,table=file_hash(table),
                      source=file_hash(Path(sampling.__file__).with_suffix(".hpp")))
            meta.write_text(json.dumps(data))
            proof=file_hash(meta)
            info,index=sampling.module(apk,digest,proof)
            self.assertEqual(info,segment)
            self.assertEqual([sampling.locate(n,index) for n in (0,252,268,272,280)],
                             ["external","unmapped","first()","alias() | second()","unmapped"])
            for pc in ("104","110","120"):
                with self.assertRaises(ValueError): sampling.index(SYMBOLS+f"{pc} 4 t extra\n",segment)
            with self.assertRaises(ValueError): sampling.module(apk,digest,"other")
            with self.assertRaises(ValueError): sampling.module(apk,"other",proof)
            code[-1]=1
            with self.assertRaises(ValueError): sampling.module(apk,pack(),proof)
            code[-1]=0
            digest=pack()
            table.write_bytes(gzip.compress(SYMBOLS.replace("first","wrong").encode()))
            with self.assertRaises(ValueError): sampling.module(apk,digest,proof)

    def test_thread_clocks_and_complete_ordered_blocks(self):
        checked=dict(lo=256,hi=288)
        table=sampling.index(SYMBOLS,checked)
        minute=SimpleNamespace(window=(0,100,300,50))
        lines=["[pc-module] 100 300 2317000 256 288"]
        log=[]
        for i,label in enumerate(("timing","render")):
            for a in (100,200):
                log.append(f"t 4 {7+i} I PS2Pilot: {label} field={a+100} next")
                lines.extend([f"[pc-block] {i} {7+i} {a} 50 10","[pc-data]"+" 100"*32,
                              "[pc-data]"+" 110"*16+" 0 11c"])
        def parse(rows,tids=(7,8)):
            return list(sampling.observations("\n".join(rows),checked,100,300,tids))
        for bad in (lines[1:],lines[:-1],lines+lines[-1:],lines[:3]+lines[4:]):
            with self.assertRaises(ValueError): parse(bad)
        for old,new in (("100 300","100 400"),("2317000","2316000"),("0 7","0 8"),
                        ("1 8 100","1 8 200"),("50 10","51 10"),("50 10","50 -1"),
                        ("0 11c","0 11e"),("0 11c","0 120"),("0 11c","0 11c 0")):
            with self.assertRaises(ValueError): parse([s.replace(old,new) for s in lines])
        for tids in ((7,7),(8,7),(7,),(0,8)):
            with self.assertRaises(ValueError): parse(lines,tids)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/"runtime-waits.txt").write_text("\n".join(lines))
            (path/"sound-display.json").write_text('{"pid":4}')
            (path/"timing.log").write_text("\n".join(log))
            blocks=[dict(first=a,main=dict(cpu_ms=1.39),render=dict(cpu_ms=1.39)) for a in (0,100,200)]
            result=dict(minute=dict(threads=blocks))
            def read(): return sampling.report(path,result,minute,(checked,table))
            r=read()
            self.assertEqual(r["totals"]["main"],{"first()":64,"alias() | second()":32,"external":2,"unmapped":2})
            self.assertEqual([b["first"] for b in r["blocks"]],[100,200,100,200])
            blocks[-1]["main"]["cpu_ms"]=2.3
            with self.assertRaises(ValueError): read()
            blocks[-1]["main"]["cpu_ms"]=1.39
            for bad in (log[1:],log+log[-1:],log[::-1],[log[0].replace("4 7","4 8"),*log[1:]]):
                (path/"timing.log").write_text("\n".join(bad))
                with self.assertRaises(ValueError): read()
