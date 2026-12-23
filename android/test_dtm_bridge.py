import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dtm_bridge as bridge
import dtm_prefix as prefix
import ordered_live
from ordered_series import ORDER


class BridgeTests(unittest.TestCase):
    def test_only_cache_history_can_differ(self):
        lines=[f"[bridge] {f} {f-9345} 2 72 2 6 {f} {'a'*64} 2010 42 100 4294967295"
               for f in range(9346,9450)]
        raw=bridge.parse("\n".join(lines),9350)
        full=[dict(r,serial=r["serial"]+1346,slots=[12,150],offsets=[672,80],signature=30) for r in raw]
        result=bridge.compare(full,raw,9350)
        self.assertEqual((result["clut_delta"],result["serial_delta"]),(50,1346))
        self.assertEqual((result["lead"]["residency"],result["main"]["relocated"]),(4,100))
        for change in (dict(slots=[12,151]),dict(serial=1),dict(prims=73),dict(flags=7),dict(digest="0"*64)):
            with self.assertRaises(ValueError):
                bridge.compare([dict(full[0],**change),*full[1:]],raw,9350)
        with self.assertRaises(ValueError):
            bridge.compare([dict(raw[0],signature=1),*raw[1:]],raw,9350)
        for changed in (lines[1:],lines+[lines[-1]],lines[:1]+[lines[1].replace("9347 2","9347 1")]+lines[2:],
                        [lines[0].replace("2010","2048"),*lines[1:]],
                        [lines[0].replace("4294967295","12582912"),*lines[1:]]):
            with self.assertRaises(ValueError): bridge.parse("\n".join(changed),9350)

    def test_turn_requires_identical_physical_inputs(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(bridge.host,"BUILD",Path(tmp)):
            # One large mixed batch at each marker, plus the 118 other feedback batches.
            rows=[dict(field=f,serial=f,index=0,prims=8000 if f!=9366 else 7024,signature=f)
                  for f in prefix.TURN]
            rows.extend(dict(field=9414,serial=9414,index=i,prims=96 if i else 159,signature=i)
                        for i in range(118))
            for mode,name in ((26,"dtm-v7"),(43,"dtm-host"),(46,"dtm-v7")):
                work=Path(tmp)/f"{name}-{mode}"
                work.mkdir()
                path=work/"raster.log"
                path.write_bytes(b"fixture")
                batches=[dict(r,path="feedback" if mode==43 else
                              "prefix" if mode==46 and r["field"] in prefix.TURN else "fallback") for r in rows]
                (work/"turn.json").write_text(json.dumps(dict(batches=batches,hashes={path.name:bridge.file_hash(path)})))
            full=[dict(r,flags=6) for r in rows]
            raw={26:full,43:[dict(r,flags=23) for r in full],
                 46:[dict(r,flags=27 if r["field"] in prefix.TURN else 6) for r in full]}
            result=bridge.compare_turn(full,raw)
            self.assertEqual((result["feedback_prims"],result["prefix_prims"]),(386415,375024))
            for bad in (dict(flags=6),dict(flags=25),dict(signature=0),dict(index=1),dict(serial=1)):
                altered=[dict(raw[46][0],**bad),*raw[46][1:]]
                with self.assertRaises(ValueError): bridge.compare_turn(full,{**raw,46:altered})
            (work/"raster.log").write_bytes(b"other")
            with self.assertRaises(ValueError): bridge.compare_turn(full,raw)

    def test_match_clock_uses_raw_keys_not_relocated_draws(self):
        sizes=(7932,7971,7956,7979,8013,7975,7952,7994)
        clocks={}
        draws={}
        for mode in (26,46):
            physical=[]
            timed=[]
            for i,n in enumerate(sizes):
                for j in range(32):
                    marked=mode==46 and j==1
                    row=dict(field=9384+i,serial=8+i,index=j,prims=n if j==1 else 12,setups=3,signature=i*32+j)
                    physical.append(dict(row,flags=27 if marked else 6))
                    timed.append(dict(row,path="prefix" if marked else "fallback",table=1,key=2 if marked else 1,
                                      ticks=20 if marked else 100))
            draws[str(mode)]=physical
            clocks[mode]=dict(first=9384,mode=mode,version=7,tick=1,ms_per_field=2,feedback_workload="same",
                              draws=timed,groups={"prefix":{}} if mode==46 else {})
        data=dict(sequence=[26,46],clocks=clocks,matched={46:{}})
        def verify(): return prefix.diagnostic(Path("stream"),46,Path("clock"),9384,draws)
        with patch.object(prefix,"checked",return_value=data):
            self.assertEqual(verify()["large_ms"],[.0001,.00002])
            row=draws["46"][1]
            for key in ("serial","index","flags","prims","setups","signature"):
                with patch.dict(row,{key:row[key]+1}),self.assertRaises(ValueError): verify()
            with patch.dict(clocks[46],feedback_workload="changed"),self.assertRaises(ValueError): verify()
            with patch.dict(data,sequence=[46,26]),self.assertRaises(ValueError): verify()
            draws["26"].pop()
            with self.assertRaises(ValueError): verify()

    def test_delayed_turn_and_late_fields_use_all_present_counts(self):
        modes=[26,46]+[26]*6+[46 if arm else 26 for arm in ORDER]
        runs=[dict(name=f"run-{i}",mode=m,diagnostic=i<2) for i,m in enumerate(modes)]
        meta=dict(reference=prefix.STEERING.name,baseline=26,candidate=46,apk=prefix.APKS[46],condition={},runs=runs)
        arms={}
        for mode in (26,46):
            rows={}
            time=changed=0
            for f in range(8001,9701):
                time+=30_000_000 if mode==26 and 9369<f<=9417 else 20_000_000
                if f-1 in prefix.FIELDS and mode==46: changed+=1
                rows[f]=[f,time,0,0,f*5898240,f*20+changed]
            arms[mode]=rows
        stats=dict.fromkeys(prefix.METRICS,20)
        stats.update(poll_to_next_buffer_samples=1000)
        def read(path):
            m=26 if path.name.endswith("101242") else modes[int(path.name[4:])]
            return dict(apk=prefix.APKS[46],ordered=dict(counters=dict(mode=m))),arms[m],[(f,"") for f in range(8700,9700)],stats
        def verify(): return prefix.windows(prefix.ROOT/"live")
        with patch.object(prefix,"load",return_value=meta),patch.object(prefix,"records",side_effect=read):
            result=verify()
            self.assertEqual(len(result["runs"]),12)
            a,b=result["paired_medians"].values()
            self.assertEqual((a["before"],a["turn"],a["after"],a["late"],a["drought_ms"]),(20,30,20,20,480))
            self.assertEqual((b["turn"],b["sparse"],b["normalized_ms"]),(20,20,0))
            # The lead-in runs exactly at 50 Hz, so the earliest tied
            # maximum starts at 8700. At normalized speed the lead-in gains time.
            audio=result["audio_budgets"]["run-8"]
            self.assertEqual(audio["actual"],dict(first=8700,end=9417,ms=480,frames_ceil=23040))
            self.assertEqual(audio["normalized"]["0"]["first"],9369)
            for bad in (dict(acquisition_error="gap"),dict(poll_to_next_buffer_samples=999)):
                with patch.dict(stats,bad),self.assertRaises(ValueError): verify()
            for bad in (dict(candidate=43),dict(reference="other"),dict(runs=runs[:-1])):
                with patch.dict(meta,bad),self.assertRaises(ValueError): verify()
            for f in (9366,9367,9414,9581,9700):
                arms[46][f][5]-=1
                with self.assertRaises(ValueError): verify()
                arms[46][f][5]+=1

    def test_feedback_windows_use_the_actual_control_and_all_picture_counts(self):
        counts=[20*f+min(f,292) for f in range(1,1701)]
        digest=hashlib.sha256(json.dumps(counts,separators=(",",":")).encode()).hexdigest()
        fields={f:[f,f*20_000_000,0,0,f*5898240,n] for f,n in enumerate(counts,8001)}
        base={f:[*r[:5],(f-8000)*19] for f,r in fields.items()}
        polls=[(f,"") for f in range(8700,9700)]
        stats=dict.fromkeys(prefix.METRICS,20)
        stats.update(poll_to_next_buffer_samples=len(polls))
        for control,mode in ((26,43),(43,58),(43,59),(43,60)):
            modes=[control,mode]+[control]*6+[mode if arm else control for arm in ORDER]
            runs=[dict(name=f"run-{i}",mode=m,diagnostic=i<2) for i,m in enumerate(modes)]
            meta=dict(reference=prefix.STEERING.name,baseline=control,candidate=mode,
                      apk=prefix.APKS[mode],condition={},runs=runs)
            work={}
            for m in set(modes):
                work[m]=dict(apk=prefix.APKS[mode],ordered=dict(counters=dict(mode=m),
                    inset=ordered_live.inset_population("toca2"),
                    feedback=ordered_live.FEEDBACK_COVERAGE["route"],prefix=ordered_live.PREFIX_COVERAGE["route"],
                    upload=dict(commands=358891,records=602555,pixels=1513018080,squares=23684518,
                                linear=0,joined=246768 if m==59 else 0,wraps=0)))
            def read(path):
                if path.name.endswith("101242"): return {},base,None,None
                arm=modes[int(path.name[4:])]
                return work[arm],base if arm==26 else fields,polls,stats
            def verify(): return prefix.windows(prefix.ROOT/"live")
            with self.subTest(mode=mode),patch.object(ordered_live,"FEEDBACK_PRESENTS",digest),\
                    patch.object(prefix,"load",return_value=meta),patch.object(prefix,"records",side_effect=read):
                self.assertEqual(list(verify()["paired_medians"]),[str(control),str(mode)])
                for bad in (dict(apk="other"),dict(baseline=15),
                            dict(runs=runs[:8]+[runs[9],runs[8],*runs[10:]])):
                    with patch.dict(meta,bad),self.assertRaises(ValueError): verify()
                with patch.dict(work[mode],apk="other"),self.assertRaises(ValueError): verify()
                with patch.dict(stats,acquisition_error="gap"),self.assertRaises(ValueError): verify()
                with patch.dict(fields,{9369:fields[9368]}),self.assertRaises(ValueError): verify()
                with patch.dict(work[mode]["ordered"]["upload"],joined=1),self.assertRaises(ValueError): verify()
                if mode==60:
                    with patch.dict(work[mode]["ordered"]["inset"],batches=10040),self.assertRaises(ValueError): verify()
