"""Exercise the minute and split gates without a disc, a GPU or a phone."""
import hashlib
import json
from pathlib import Path
from queue import Queue
import struct
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from motegi_device import ACTIVITY,capture_crash,capture_panic,focus_history,measure,waiting_request
from run_pilot import pull_minute_images,pull_sound_journals
from toca_reject import focus_drain,late_pause,pause_order
from sound_audit import SPLIT_APKS
from sound_series import check_activity,placement,trial_command
from toca_distance import progress
from toca_geometry import packets
from toca_minute import PLAN,entry,qualification,schedule,serial_qualification,threads,trials
import toca_race_clock as clock
import toca_split


def word(value):
    return struct.unpack("<I",struct.pack("<f",value))[0]


def tick(f,t):
    return f"{f} {word(t)} {word(t)} {word(t)}"


class Clock(unittest.TestCase):
    def test_minute_cli_reaches_the_right_archive_before_device_access(self):
        import contextlib,io,sys,run_pilot,sound_series,toca_affinity
        from sound_audit import GROUP_APKS,MINUTE_TAPES,PLACE_APKS
        class Selected(Exception): pass
        def launch(digest,selector,value,oracle=False,extra=()):
            opts=SimpleNamespace(adb="unused",port="5038",game="toca2",stage="stage",archive=digest)
            cmd=sound_series.command(opts,Path("inputs"),0 if oracle else 43,
                                     "oracle" if oracle else "aa",2 if oracle else 3)
            def identify(path):
                if path==Path("inputs/rig-input.txt"): return MINUTE_TAPES["toca2"]
                self.assertEqual(path.parts[-3:],("private-controls",digest[:12],"toca2-ordered.apk"))
                raise Selected
            with patch.object(sys,"argv",[*cmd[2:],selector,value,"--toca-minute",*extra]), \
                    patch.object(run_pilot.pilot_manifest,"file_hash",identify),contextlib.redirect_stderr(io.StringIO()):
                run_pilot.main()
        group=GROUP_APKS["toca2"]
        place=toca_affinity.APKS["toca2"]
        for arm in ("0","1"):
            with self.assertRaises(Selected): launch(group,"--toca-group",arm)
        for arm in ("auto","7"):
            with self.assertRaises(Selected): launch(place,"--toca-core",arm)
        with self.assertRaises(Selected): launch(place,"--toca-core","auto",True,["--toca-lost"])
        with self.assertRaises(SystemExit): launch(place,"--toca-core","7",True)
        with self.assertRaises(SystemExit): launch(place,"--toca-core","7",extra=["--toca-group","0"])
        with self.assertRaises(SystemExit): launch(group,"--toca-core","7")
        with self.assertRaises(SystemExit): launch(PLACE_APKS["toca2"],"--toca-core","7")

    def test_marker_xruns_are_not_startup_xruns(self):
        from toca_pressure import xruns
        def line(f,n,d): return f"12-23 01:00:00.001 23 42 I PS2Pilot: sound field={f} xruns={n} delta={d}"
        boot="12-23 00:59:54.001 23 42 I PS2Pilot: Vulkan render worker online"
        good=[line(100,300,99),line(200,305,5),line(300,306,1)]
        samples={f:SimpleNamespace(xruns=n) for f,n in [(100,300),(300,306)]}
        self.assertEqual(xruns([boot,*good],23,100,300,samples),{100:300,200:305,300:306})
        for bad in (good,[boot,boot,*good],[boot.replace("23 42","23 43"),*good]):
            with self.assertRaises(ValueError): xruns(bad,23,100,300,samples)
        with self.assertRaises(ValueError): xruns([boot,*good],23,100,300,{300:samples[300]})
        for bad in (good[:-1],good[::-1],good+good[-1:],good[:1]+good[2:],
                    good[:2]+[line(300,307,2)],[good[0],line(200,299,-1),line(300,306,7)],
                    [good[0],line(200,304,4),good[2]],
                    [good[0].replace("23 42","23 43"),*good[1:]],[good[0].replace("23 42","24 42"),*good[1:]]):
            with self.assertRaises(ValueError): xruns([boot,*bad],23,100,300,samples)

        # The profile journal precedes a second AAudio read on the same thread.
        detail={f:SimpleNamespace(xruns=300 if f<200 else 304 if f==200 else 305 if f<300 else 306)
                for f in range(100,301)}
        self.assertEqual(xruns([boot,*good],23,100,300,detail)[200],305)
        for f,n in ((100,299),(199,305),(200,305+1),(201,304),(300,305)):
            with self.assertRaises(ValueError):
                xruns([boot,*good],23,100,300,{**detail,f:SimpleNamespace(xruns=n)})
        with self.assertRaises(ValueError):
            xruns([boot,*good],23,100,300,{f:s for f,s in detail.items() if f!=201})
        with self.assertRaises(ValueError):
            xruns([boot,good[0],line(200,303,3),line(300,306,3)],23,100,300,detail)

    def test_guest_vs_wall(self):
        samples=[1.+i/2 for i in range(121)]
        digest=hashlib.sha256(json.dumps(samples,separators=(",",":")).encode()).hexdigest()
        text=["T 1 4 8 12",*[tick(i,t) for i,t in enumerate(samples,1)]]
        rows={i:[i,i*510_000_000,0,0,0,0,i,0] for i in range(1,122)}
        with patch.dict(clock.MINUTE,{"test":(1,2,[4,8,12],digest)}):
            def read(lines,table=rows):
                return clock.minute_clock("test","\n".join(lines),table)
            self.assertAlmostEqual(read(text)["drift_pct"],2.)
            for i,bad in ((0,"T 1 8 4 12"),(10,"10 0 0 1"),(10,tick(10,5.51)),(10,tick(10,0)),
                          (10,tick(10,float("nan"))),(10,tick(10,5.)),(10,tick(9,5.5))):
                with self.subTest(bad=bad),self.assertRaises(ValueError):
                    read(text[:i]+[bad]+text[i+1:])
            for lines in ([],text[:-1],text[:5]+text[6:],text+text[-1:]):
                with self.assertRaises(ValueError): read(lines)
            for k in (1,6):
                row=rows[60].copy()
                row[k]=rows[59][k]
                with self.assertRaises(ValueError): read(text,{**rows,60:row})

    def test_rolling_start_and_reset(self):
        lines=[tick(i,max(i-3,0)/60) for i in range(1,101)]
        self.assertAlmostEqual(clock.trajectory(lines,1,100,60,3)[0][63],1)
        for i,t in [(1,.0001),(4,0),(60,float("inf")),(63,1.002),(89,0)]:
            with self.assertRaises(ValueError):
                clock.trajectory(lines[:i-1]+[tick(i,t)]+lines[i:],1,100,60,3)

    def test_closed_route_forward_and_reverse(self):
        points=[(0,0),(100,0),(100,100),(0,100)]
        poses=[(0,z,0,-1) for z in range(20,0,-1)]+[(x,0,1,0) for x in range(31)]
        edges=[((x-2,z),(x+2,z)) for x,z in points]
        motion=progress(points,poses,edges=edges)
        self.assertEqual((motion["progress_m"],motion["reverse_m"],motion["outside_fields"]),(50,0,0))
        self.assertEqual(progress(points,poses[::-1])["reverse_m"],50)
        poses[30]=(10,3,1,0)
        self.assertEqual(progress(points,poses,edges=edges)["outside_fields"],1)

    def test_entry_needs_three_clocks_and_complete_sound(self):
        clean=dict(name="trial",audio=dict(race=dict(wall_ns=60_000_000_000,calls=90000,active=90000,
                   accepted=2880000,frames=2880000,shorts=0,errors=0,xruns=0)),profile=dict(worst_ms=100),
                   metrics=dict(speed_pct=100),minute=dict(timer=dict(wall_ns=60_000_000_000,drift_pct=0)))
        runs=[dict(clean,phase=p,cell=c) for p,c in PLAN]
        self.assertTrue(entry(runs)["passed"])
        plan=trials(None,False,False,False,True,qualified=True)
        candidate=[dict(clean,phase=p,cell=c,worker=w,normal=fast) for p,c,w,_,fast in plan]
        self.assertTrue(entry(candidate,producer="normal")["passed"])
        for i,change in ((0,dict(normal=True)),(1,dict(normal=False)),(2,dict(normal=1)),
                         (3,dict(worker=True)),(4,dict(leaf=False)),(5,dict(normal=False))):
            with self.assertRaises(ValueError):
                entry([*candidate[:i],dict(candidate[i],**change),*candidate[i+1:]],producer="normal")
        for bad in ((None,False,False,False,False),(None,True,False,False,True),(None,False,True,False,True),
                    (None,False,False,True,True),(object(),False,False,False,True)):
            with self.assertRaises(ValueError): trials(*bad,qualified=True)
        with self.assertRaises(ValueError): trials(None,False,False,False,True,samples=True,qualified=True)
        for change in (dict(minute={}),dict(minute=dict(timer=dict(wall_ns=60_000_000_000,drift_pct=1))),
                       dict(profile=dict(worst_ms=101)),dict(metrics=dict(speed_pct=97.99)),
                       *[dict(audio=dict(race={**clean["audio"]["race"],k:v})) for k,v in
                         (("active",89999),("accepted",2879999),("xruns",1),("errors",1),("shorts",1))]):
            with self.subTest(change=change):
                self.assertFalse(entry([*runs[:-2],dict(runs[-2],**change),runs[-1]])["passed"])
        with self.assertRaises(ValueError): entry(runs[:-1])
        runs[3]["worker"]=True
        with self.assertRaises(ValueError): entry(runs)

    def test_worker_entry_needs_promoted_comparison(self):
        self.assertEqual([w for _,_,w in schedule(False,True)],[False]+[True]*5)
        with self.assertRaises(ValueError): schedule(True,True)
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"toca-split-20261222-232217"
            source.mkdir()
            state=dict(game="toca2",complete=True,apk=SPLIT_APKS["toca2"])
            for change in (dict(complete=False),dict(entry="worker"),dict(game="toca3"),dict(apk="old"),{}):
                (source/"series.json").write_text(json.dumps({**state,**change}))
                with patch("toca_minute.audit",return_value=dict(promote=False)) as audit:
                    with self.assertRaises(ValueError): qualification(root,"toca2",root,source)
                    self.assertEqual(audit.called,not change)

    def test_serial_entry_requires_original_promoted_decision(self):
        from pilot_manifest import file_hash
        from sound_audit import NORMAL_APKS
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"toca-normal-20261223-080301"
            source.mkdir()
            proof=source/"audit-v1.json"
            proof.write_text("{}")
            decision=source/"normal-decision-v1.json"
            decision.write_text(json.dumps(dict(audit=file_hash(proof),promote=True,continuous=False)))
            state=dict(game="toca2",normal={},complete=True,apk=NORMAL_APKS["toca2"])
            promoted=dict(promote=True,continuous=False)
            for change in (dict(complete=1),dict(complete=False),dict(entry="normal"),dict(grid=60),
                           dict(qualification={}),dict(role={}),dict(game="toca3"),dict(apk="old"),{}):
                (source/"series.json").write_text(json.dumps({**state,**change}))
                with patch("toca_minute.audit",return_value=dict(promote=False)) as audit:
                    with self.assertRaises(ValueError): serial_qualification(root,"toca2",root,source)
                    self.assertEqual(audit.called,not change)
            with patch("toca_minute.audit",return_value=promoted):
                self.assertEqual(serial_qualification(root,"toca2",root,source),
                                 dict(name=source.name,producer="normal",decision=file_hash(decision)))
                with self.assertRaises(ValueError): serial_qualification(root.parent,"toca2",root,source)
                proof.write_text('{"different":true}')
                with self.assertRaises(ValueError): serial_qualification(root,"toca2",root,source)

    def test_per_thread_boundaries(self):
        rows={f:[f,f*100,f*100+10,f*100+20] for f in range(1,201)}
        def line(f):
            khz="1000 2000" if f%8==0 else "-1 -1"
            return f"{f} {f*100+1} {f} 7 {khz} {f*100+21} {f+3} 4 {khz}"
        lines=list(map(line,rows))
        def read(seq): return threads("\n".join(seq),rows,200,200,"header",50)
        self.assertEqual(read(lines)[0]["render"]["cores"],{"4":100})
        for k,bad in [(0,44),(1,4999),(2,49),(3,8),(4,111),(6,5110),(7,52),(8,-1),(10,0)]:
            row=lines[49].split()
            row[k]=str(bad)
            with self.assertRaises(ValueError): read(lines[:49]+[" ".join(row)]+lines[50:])
        with self.assertRaises(ValueError): read(lines[:-1])


class Split(unittest.TestCase):
    def test_ram_plan_checks_each_stock_and_fast_unit(self):
        import toca_ram_device as ram
        from sound_audit import SELECTOR,RAM_APKS,minute_apk
        # Captured Linux selector order, including each route's lead-in.
        counts={"toca2":[634034,480449,8677996,100832,2328306,726497,15840,5114949,
                         99703,298313,657171,28126,107810,384570,1116681,3158907,
                         5231113,105317,317790,2031305,1193020,159623,262641,356102,
                         942746,4443951,147872,80717,82207,232511,2284617,212886],
                "toca3":[3049618,2592308,109819,107565,48868,22658,5607545,2364978,
                         4179033,139755,60296,1075645,2549472,4230410,1404028,2655972,
                         942233,218286,574689,564010,878135,2253214,145115,147107,
                         425064,2228645,3268921,96266,148971,1348081,1444068,554443]}
        for game,mode,last in (("toca2",43,11700),("toca3",47,9000)):
            self.assertTrue(minute_apk(game,RAM_APKS[game]))
            other="toca3" if game=="toca2" else "toca2"
            self.assertFalse(minute_apk(game,RAM_APKS[other]))
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other_arm in (dict(worker=True),dict(core="auto"),*({k:False} for k in set(SELECTOR.values())-{"ram"})):
                with self.assertRaises(ValueError): trial_command(live,last,mode,False,3,False,"x",ram=True,**other_arm)
            with self.assertRaises(ValueError): trial_command(live,last,0,True,2,False,"x",ram=True)
            rows=[]
            for phase,cell,worker,core,enabled in trials(None,False,False,False,True):
                cmd=trial_command(live,last,mode if cell==3 else 0,phase in ("oracle","verify"),cell,phase=="profile",
                                  "x",**{SELECTOR["ram"]:enabled})
                self.assertEqual((cmd.count("tocaRam"),cmd[cmd.index("tocaRam")+1],cmd[cmd.index("geometry")+1]),
                                 (1,str(int(enabled)),"0"))
                marker="[ram-object] "+ram.HOST[game][2]+"\n"
                raw=marker+"[toca-ram] "+" ".join(map(str,[int(enabled),*counts[game]]))+"\n"
                visits=ram.receipt(raw,game,enabled)
                for bad in (raw+raw,raw[len(marker):],raw+"[ram-check] 100",raw.replace(marker,marker.rstrip()+"1\n")):
                    with self.assertRaises(ValueError): ram.receipt(bad,game,enabled)
                with self.assertRaises(ValueError): ram.receipt(raw,game,not enabled)
                rows.append(dict(phase=phase,cell=cell,worker=worker,ram=enabled,visits=visits,
                                 metrics={k:20. if enabled else 22. for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertEqual(len(rows),17)
            self.assertTrue(toca_split.compare(game,rows,ram=True)["improved"])
            for i,n in enumerate(visits):
                corrupt=[*visits[:i],n+1,*visits[i+1:]]
                for j in (0,-1):
                    changed=rows.copy()
                    changed[j]=dict(rows[j],visits=corrupt)
                    with self.assertRaises(ValueError): toca_split.compare(game,changed,ram=True)
            for bad in (dict(ram=1),dict(worker=True),dict(role=False),dict(visits=counts[other]),dict(visits=visits[:-1])):
                with self.assertRaises(ValueError): toca_split.compare(game,[*rows[:-1],dict(rows[-1],**bad)],ram=True)
            with self.assertRaises(ValueError): toca_split.compare(game,rows,ram=True,role=True)

    def test_ram_must_use_its_own_archive(self):
        import toca_minute
        from sound_audit import SERIAL
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for game in ("toca2","toca3"):
                for variant,other in (("ram","role"),("role","ram")):
                    folder=root/("toca-"+variant+"-20261223-000000")
                    folder.mkdir(exist_ok=True)
                    (folder/"series.json").write_text(json.dumps(dict(game=game,apk=SERIAL[other][game],**{variant:{}})))
                    with patch("toca_minute.archive"),patch("toca_minute.Minute"),self.assertRaisesRegex(ValueError,"serial producer APK"):
                        toca_minute.audit(folder,root)

    def test_role_plan_requires_serial_vif_and_gif_traffic(self):
        import toca_role_device as role
        from sound_audit import SELECTOR,ROLE_APKS,minute_apk
        for game,mode,last,counts in (("toca2",43,11700,(11956483,2049235966,21790606)),
                                     ("toca3",47,9000,(11724856,1946756112,25497225))):
            self.assertTrue(minute_apk(game,ROLE_APKS[game]))
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other in (dict(worker=True),dict(core="7"),dict(leaf=False),dict(unpack=False),
                          dict(group=True),dict(hint=False),dict(path1=True)):
                with self.assertRaises(ValueError): trial_command(live,last,mode,False,3,False,"x",role=True,**other)
            with self.assertRaises(ValueError): trial_command(live,last,0,True,2,False,"x",role=True)
            rows=[]
            for phase,cell,worker,core,enabled in trials(None,False,False,False,True):
                cmd=trial_command(live,last,mode if cell==3 else 0,phase in ("oracle","verify"),cell,phase=="profile",
                                  "x",**{SELECTOR["role"]:enabled})
                self.assertEqual((cmd.count("tocaRole"),cmd[cmd.index("tocaRole")+1],cmd[cmd.index("geometry")+1]),
                                 (1,str(int(enabled)),"0"))
                raw="[toca-role] "+" ".join(map(str,(int(enabled),*(v*enabled for v in counts))))+"\n"
                traffic=role.receipt(raw,game,enabled)
                for bad in (raw+raw,"",raw.rstrip()+"1",raw.replace("role","group")):
                    with self.assertRaises(ValueError): role.receipt(bad,game,enabled)
                rows.append(dict(phase=phase,cell=cell,worker=worker,role=enabled,traffic=traffic,
                                 metrics={k:20. if enabled else 22. for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertTrue(toca_split.compare(game,rows,role=True)["improved"])
            for bad in (dict(role=1),dict(worker=True),dict(hint=False),dict(traffic=rows[0]["traffic"]),
                        *(dict(traffic=dict(traffic,**{k:v-1})) for k,v in traffic.items())):
                with self.assertRaises(ValueError): toca_split.compare(game,[*rows[:-1],dict(rows[-1],**bad)],role=True)
            with self.assertRaises(ValueError): toca_split.compare(game,rows,role=True,group=True)

    def test_hint_session_work_clocks_and_serial_plan(self):
        import toca_hint
        from sound_audit import SELECTOR
        timing="12-23 05:00:00.001 23 42 I PS2Pilot: Vulkan render worker online"
        for game,mode in (("toca2",43),("toca3",47)):
            checkpoint,first,last,hz=toca_hint.WINDOW[game]
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other in (dict(core="7"),dict(worker=True),dict(unpack=True),dict(leaf=False),dict(group=False),dict(path1=True)):
                with self.assertRaises(ValueError): trial_command(live,last,mode,False,3,False,"x",hint=True,**other)
            with self.assertRaises(ValueError): trial_command(live,last,0,True,2,False,"x",hint=True)
            n=last-checkpoint
            step=10**9//hz
            fields={f:[f,f*step] for f in range(checkpoint+1,last+1)}
            polls="\n".join(f"{f-1} {t-100} ff79" for f,t in fields.values())
            spans=[f"[hint-work] {f} {t-1000} 1000 {t+1} {t+3} 4" for f,t in fields.values()]
            arms={}
            for on in (False,True):
                head=f"[toca-hint] {int(on)} 42 {step-10**6} {10000000*on} {n} {n*on}"
                def read(lines,owner=23):
                    return toca_hint.receipt("\n".join(lines),game,on,fields,polls,timing,owner)
                lines=[head,*spans]
                arms[on]=read(lines)
                self.assertEqual(len(arms[on]["blocks"]),60*hz//100)
                self.assertEqual(sum(b["work_ns"] for b in arms[on]["blocks"]),60*hz*1000)
                with self.assertRaises(ValueError): read(lines,24)
                for bad in (lines[:-1],[head,*spans,spans[0]],[head,*reversed(spans)],
                            [head.replace(" 42 "," 44 "),*spans],[head.rsplit(" ",1)[0]+" 1",*spans],
                            [head.replace(str(step-10**6),str(step)),*spans],
                            [head,spans[0].replace(" 1000 "," 999 "),*spans[1:]],
                            [head,spans[0][:-1]+"8",*spans[1:]]):
                    with self.assertRaises(ValueError): read(bad)
            results=[]
            for phase,cell,worker,core,on in trials(None,False,False,False,True):
                cmd=trial_command(live,last,mode if cell==3 else 0,phase in ("oracle","verify"),cell,
                                  phase=="profile","x",**{SELECTOR["hint"]:on})
                self.assertEqual((cmd.count("tocaHint"),cmd[cmd.index("tocaHint")+1],cmd[cmd.index("geometry")+1]),
                                 (1,str(int(on)),"0"))
                results.append(dict(phase=phase,cell=cell,worker=worker,hint=on,session=arms[on],
                                    metrics={k:20. if on else 22. for k in toca_split.METRICS},
                                    minute=dict(timer=dict(wall_ns=step*60*hz)),audio=dict(race=dict(xruns=0))))
            self.assertTrue(toca_split.compare(game,results,hint=True)["improved"])
            for bad in (dict(session=arms[False]),dict(session=dict(arms[True],preferred_ns=1)),
                        dict(minute=dict(timer=dict(wall_ns=1))),dict(group=False),dict(worker=True)):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,[*results[:-1],dict(results[-1],**bad)],hint=True)

    def test_grouped_publication_requires_full_traffic_and_serial_delivery(self):
        import toca_group_device as ring
        from sound_audit import SELECTOR,GROUP_APKS,minute_apk
        for game,mode,n,size in (("toca2",43,21790606,19439370544),("toca3",47,25497225,23368115184)):
            self.assertTrue(minute_apk(game,GROUP_APKS[game]))
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other in (dict(worker=True),dict(core="7"),dict(leaf=False),dict(unpack=False),dict(path1=False)):
                with self.assertRaises(ValueError): trial_command(live,0,mode,False,3,False,"x",group=True,**other)
            with self.assertRaises(ValueError): trial_command(live,0,0,True,2,False,"x",group=True)
            rows=[]
            for phase,cell,worker,core,enabled in trials(None,False,False,False,True):
                cmd=trial_command(live,11700 if game=="toca2" else 9000,mode if cell==3 else 0,
                                  phase in ("oracle","verify"),cell,phase=="profile","x",
                                  **{SELECTOR["group"]:enabled})
                self.assertEqual((cmd.count("tocaGroup"),cmd[cmd.index("tocaGroup")+1],cmd[cmd.index("geometry")+1]),
                                 (1,str(int(enabled)),"0"))
                counts=f"{n} {size} {750000+len(rows)} 182 1" if enabled else "0 0 0 0 0"
                raw=f"[toca-group] {int(enabled)} 16384 65536 {counts}\n"
                proof=ring.receipt(raw,game,enabled)
                for bad in (raw+raw,"",raw.replace("65536","262144"),raw.replace("16384","4096"),
                            raw.replace(counts,f"{n-1} {size} 700000 1 0"),raw.replace(counts,f"{n} {size-16} 700000 1 0"),
                            raw.replace(counts,f"{n} {size} 1 0 0"),raw.replace(counts,f"{n} {size} 10000 10001 0"),
                            raw.replace(counts,f"{n} {size} 10000 0 9999"),raw.replace(counts,f"{n} {size} {n} 0 0")):
                    with self.assertRaises(ValueError): ring.receipt(bad,game,enabled)
                rows.append(dict(phase=phase,cell=cell,worker=worker,group=enabled,ring=proof,
                                 metrics={k:20. if enabled else 22. for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertTrue(toca_split.compare(game,rows,group=True)["improved"])
            for bad in (dict(group=False),dict(worker=True),dict(path1=False),dict(ring=rows[0]["ring"]),
                        dict(ring=dict(proof,gifts=n-1)),dict(ring=dict(proof,forced=True))):
                with self.assertRaises(ValueError): toca_split.compare(game,[*rows[:-1],dict(rows[-1],**bad)],group=True)
            with self.assertRaises(ValueError): toca_split.compare(game,rows,group=True,path1=True)

    def test_scanner_counts_and_exclusive_serial_arm(self):
        import toca_scan
        for game,mode,n in (("toca2",43,19847421),("toca3",47,23721536)):
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for other in (dict(worker=True),dict(core="7"),dict(leaf=False),dict(unpack=False)):
                with self.assertRaises(ValueError):
                    trial_command(live,0,mode,False,3,False,"x",path1=True,**other)
            with self.assertRaises(ValueError): trial_command(live,0,0,True,2,False,"x",path1=True)
            runs=[]
            for phase,cell,arm in toca_split.PLACE_PLAN:
                cmd=trial_command(live,0,mode if cell==3 else 0,phase in ("oracle","verify"),cell,
                                  phase=="profile","x",path1=arm)
                self.assertEqual(cmd[cmd.index("tocaPath1")+1],str(int(arm)))
                count=n if arm else 0
                raw=f"[toca-path1] {int(arm)} {count}\n"
                self.assertEqual(toca_scan.receipt(raw,game,arm),count)
                for bad in (raw+raw,"",raw.replace(str(count)+"\n","1\n")):
                    with self.assertRaises(ValueError): toca_scan.receipt(bad,game,arm)
                with self.assertRaises(ValueError): toca_scan.receipt(raw,game,not arm)
                runs.append(dict(phase=phase,cell=cell,worker=False,path1=arm,silent_packets=count,
                                 metrics={k:20. if arm else 20.25 for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertEqual(toca_split.compare(game,runs,path1=True)["improved"],game=="toca2")
            for options in ({},dict(unpack=True),dict(path1=True,leaf=True)):
                with self.assertRaises(ValueError): toca_split.compare(game,runs,**options)
            for wrong in (dict(silent_packets=0),dict(worker=True),dict(path1=False),dict(matrix=False)):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,runs[:-1]+[dict(runs[-1],**wrong)],path1=True)

    def test_noise_rejection_requires_six_controls_and_late_restoration(self):
        from toca_reject import noise
        from pilot_manifest import file_hash
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"toca-stream-20261223-000000"
            folder.mkdir()
            apk=root/"candidate.apk"
            stock=root/"toca2-vk-arm64.apk"
            for p in (apk,stock,folder/"loss-v1.json"): p.write_text(p.name)
            aa=[dict(name=f"run-20261223-00000{i}",phase="aa",cell=3,metrics=dict(wall_ms=20)) for i in range(6)]
            restored="toca2 installed APK and original icon verified "+file_hash(stock)
            log=root/"stream-1.log"
            def read(rows,tail):
                log.write_text("\n".join([str(folder),restored,restored,*[r["name"]+" aa 90 10" for r in aa],*tail]))
                return noise(folder,apk,"toca2",dict(results=[{}]*5+rows))
            with self.assertRaises(ValueError): read(aa,[restored])
            aa[3]["metrics"]["wall_ms"]=21
            for bad in (aa[:-1],aa[::-1],aa+[aa[-1]],[*aa[:-1],dict(aa[-1],phase="paired")]):
                with self.assertRaises(ValueError): read(bad,[restored])
            for bad in ([],[restored,restored],["run-20261223-000007 paired 100 0",restored]):
                with self.assertRaises(ValueError): read(aa,bad)
            self.assertFalse((folder/"rejected-noise-v1.json").exists())
            self.assertEqual(read(aa,[restored])["noise_pct"],5)

    def test_packet_apk_and_standalone_proof_cannot_cross_variants(self):
        import toca_leaf_device as leaf
        import toca_minute
        from ordered_series import CONTROLS
        from pilot_manifest import file_hash
        from sound_audit import SERIAL
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            game="toca2"
            sample={k:"same" for k in CONTROLS}
            capture=root/"capture"
            capture.mkdir()
            (capture/"run.json").write_text(json.dumps(dict(before=sample)))
            for variant in ("leaf","matrix","clip"):
                matrix,clip=variant=="matrix",variant=="clip"
                folder=root/("toca-"+variant+"-20261223-000000")
                folder.mkdir()
                for other in ("leaf","matrix","clip"):
                    if variant==other: continue
                    (folder/"series.json").write_text(json.dumps(dict(game=game,apk=SERIAL[other][game],**{variant:{}})))
                    with patch("toca_minute.archive"),patch("toca_minute.Minute"),self.assertRaisesRegex(ValueError,"serial producer APK"):
                        toca_minute.audit(folder,root)
                trial=folder/"trial.txt"
                proof=dict(arm="arm",corpus="capture",files={"check-leaf":"exe","leaf.o":"object"})
                remote={"vu-cases.bin":"capture","check-leaf":"exe"}
                def verify(lines,**changes):
                    trial.write_text("\n".join(lines))
                    data=dict(inputs=proof,trial=file_hash(trial),remote=remote,before=sample,after=sample)
                    (folder/"run.json").write_text(json.dumps({**data,**changes}))
                    with patch.object(leaf,"inputs",return_value=(folder,None,capture/"vu-cases.bin",proof)):
                        return leaf.audit(root,"dtm",matrix=matrix,clip=clip)
                good=leaf.expected_lines("dtm",matrix,clip)
                for bad in (good[:1],good+good[:1],leaf.expected_lines("dtm",not matrix),leaf.expected_lines("osc",matrix,clip),
                            [good[0]+"0",good[1]]):
                    with self.assertRaises(ValueError): verify(bad)
                for change in (dict(inputs=dict(proof,corpus="other")),dict(trial="other"),
                               dict(remote={**remote,"check-leaf":"other"}),dict(remote={"check-leaf":"exe"}),
                               dict(after=dict(sample,model="different"))):
                    with self.assertRaises(ValueError): verify(good,**change)
                self.assertFalse((folder/"audit-v1.json").exists())
                self.assertEqual(verify(good)["object"],"object")

    def test_box_transfer_rejects_vu1_substitution_and_partial_results(self):
        from ordered_series import CONTROLS
        from pilot_manifest import file_hash
        from toca_box_device import EXPECTED
        import toca_leaf_device as leaf
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            sample={k:"same" for k in CONTROLS}
            reference=root/"reference.json"
            reference.write_text(json.dumps(dict(before=sample)))
            exe,cases=root/"check-leaf",root/"box.bin"
            exe.write_bytes(b"test")
            cases.write_bytes(struct.pack("<IIQ608x",0x31584f42,5100,0))
            proof=dict(arm="arm",corpus=file_hash(cases),shadow="box",files={"check-leaf":file_hash(exe),"leaf.o":"obj"})
            remote={}
            dest="/data/local/tmp/vuleaf.abc34567"
            executed=[]
            def adb(*args):
                if args[0]=="push":
                    remote[args[2]]=file_hash(args[1])
                    return
                self.assertEqual(args[0],"shell")
                if args[1]=="mktemp": return dest
                if args[1]=="sha256sum": return "bad" if args[2]==broken else remote[args[2]]
                if args[1]=="rm":
                    for k in args[3:]: remote.pop(k,None)
                elif args[1]=="rmdir": self.assertEqual((args[2],remote),(dest,{}))
                elif args[1]!="chmod":
                    self.assertEqual(args[1],f"{dest}/check-leaf < {dest}/box.bin 2>&1")
                    executed.append(args[1])
                    return "\n".join(EXPECTED)
            def run(folder,source=cases):
                # Exercise the transfer itself with a fake bridge, without acquiring the real USB slot.
                with patch.object(leaf,"device",return_value=sample):
                    leaf.run_packet.__wrapped__(adb,folder,exe,source,proof,EXPECTED)
            out=root/"packet"
            with self.assertRaises(ValueError): run(out,root/"vu-cases.bin")
            for name in ("check-leaf","box.bin"):
                broken=dest+"/"+name
                with self.assertRaisesRegex(ValueError,"remote"): run(out)
                self.assertEqual(remote,{})
            broken=None
            partial=root/"partial"
            partial.mkdir()
            (partial/"trial.txt").write_text(EXPECTED[0])
            with self.assertRaisesRegex(ValueError,"inspect earlier"): run(partial)
            self.assertFalse(executed)
            run(out)
            run(out)
            self.assertEqual(len(executed),1)
            def verify(corpus):
                return leaf.verify_packet(out,corpus,proof,reference,EXPECTED)
            data=json.loads((out/"run.json").read_bytes())
            for bad in ({"vu-cases.bin":proof["corpus"]},{"box.bin":"wrong"},{}):
                (out/"run.json").write_text(json.dumps(dict(data,remote={"check-leaf":file_hash(exe),**bad})))
                for corpus in ("box.bin","vu-cases.bin"):
                    with self.assertRaises(ValueError): verify(corpus)
            (out/"run.json").write_text(json.dumps(data))
            self.assertEqual(verify("box.bin")["object"],"obj")

    def test_world_tour_requires_its_vu0_register_corpus_and_exact_calls(self):
        import toca_box
        import toca_box_device as box
        from sound_audit import SELECTOR,BOX_APKS,minute_apk
        digest=BOX_APKS["toca3"]
        self.assertFalse(minute_apk("toca2",digest))
        self.assertTrue(minute_apk("toca3",digest))
        with self.assertRaises(ValueError): box.counters("toca2",True)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"box.bin"
            row=f"[toca-box] {box.KEY} 81 39"
            records=[struct.pack("<IIQ608x",0x31584f42,5100+100*i,2*i) for i in range(39)]
            path.write_bytes(b"".join(records))
            self.assertEqual(toca_box.receipt(row,path)["blocks"],[2]*38+[5])
            for bad in (records[:-1],[*records,records[-1]],records[::-1],[b"BAD!"+records[0][4:],*records[1:]],
                        [*records[:-1],records[-1][:-1]],[*records[:-1],struct.pack("<IIQ608x",0x31584f42,9000,76)],
                        [records[0],records[1][:8]+records[0][8:],*records[2:]],
                        [records[0],records[0][:8]+records[1][8:],*records[2:]]):
                path.write_bytes(b"".join(bad))
                with self.assertRaises(ValueError): toca_box.receipt(row,path)
        runs=[]
        for phase,cell,worker,core,fast in trials(None,False,False,False,True):
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game="toca3")
            cmd=trial_command(live,9000,47 if cell==3 else 0,phase in ("oracle","verify"),cell,phase=="profile",
                              "x",**{SELECTOR["box"]:fast})
            self.assertEqual((cmd.count("tocaLeaf"),cmd[cmd.index("tocaLeaf")+1],cmd[cmd.index("geometry")+1]),
                             (1,str(int(fast)),"0"))
            log=f"[leaf-object] {box.OBJECT}\n[toca-box] {int(fast)} {box.KEY} {2255575*fast} 0"
            packet=box.receipt(log,"toca3",fast)
            for bad in (log[:-1]+"1",log.replace(box.KEY,"0"*16),log+"\n[toca-leaf] 0 x 0 0",log+"\n"+log,
                        log.replace("2255575","2060866") if fast else log[:-3]+"1 0"):
                with self.assertRaises(ValueError): box.receipt(bad,"toca3",fast)
            runs.append(dict(phase=phase,cell=cell,box=fast,worker=worker,vu_packet=packet,
                             metrics={k:21. if fast else 24. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
        self.assertTrue(toca_split.compare("toca3",runs,box=True)["improved"])
        for bad in (dict(leaf=True),dict(box=False),dict(worker=True),dict(vu_packet=box.counters("toca3",False))):
            with self.assertRaises(ValueError): toca_split.compare("toca3",[*runs[:-1],dict(runs[-1],**bad)],box=True)
        with self.assertRaises(ValueError): toca_split.compare("toca3",runs,clip=True,box=True)

    def test_world_tour_esum_requires_timed_entry_and_complete_kick_coverage(self):
        import toca_esum
        import toca_leaf_device as leaf
        from sound_audit import ESUM_APKS,SELECTOR,minute_apk
        digest=ESUM_APKS["toca3"]
        self.assertTrue(minute_apk("toca3",digest))
        self.assertFalse(minute_apk("toca2",digest))
        key="F2B7FD5E9106CC15"
        row=f"[toca-esum] 50719827 0\n[toca-leaf] {key} 3038227 0"
        def stats(pc="2410",first=417136,last=2621091,words=99600178):
            return [dict(programs={f"{key}/{pc}/0/0":[417136,first,14248022]}),
                    dict(programs={f"{key}/{pc}/0/0":[2621091,last,words]})]
        self.assertEqual(toca_esum.receipt(row,stats())["kicks"],3038227)
        for blocks in (stats("2418"),stats(first=417135,last=2621092),stats(words=99600177),stats()[1:]):
            with self.assertRaises(ValueError): toca_esum.receipt(row,blocks)
        for bad in (row[:-1]+"1",row.replace("50719827","50719828"),row.replace("50719827","0"),row+"\n"+row):
            with self.assertRaises(ValueError): toca_esum.receipt(bad,stats())
        with self.assertRaises(ValueError): leaf.counters("toca2",True,esum=True)
        with self.assertRaises(ValueError): leaf.expected_lines("osc",True,esum=True)
        runs=[]
        for phase,cell,worker,core,enabled in trials(None,False,False,False,True):
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game="toca3")
            cmd=trial_command(live,9000,47 if cell==3 else 0,phase in ("oracle","verify"),cell,phase=="profile",
                              "x",**{SELECTOR["esum"]:enabled})
            self.assertEqual((cmd.count("tocaLeaf"),cmd[cmd.index("tocaLeaf")+1],cmd[cmd.index("geometry")+1]),
                             (1,str(int(enabled)),"0"))
            obj=leaf.ESUM_OBJECT["osc"]
            log=f"[leaf-object] {obj}\n[toca-leaf] {int(enabled)} {key} {3038227*enabled} 0"
            packet=leaf.receipt(log,"toca3",enabled,esum=True)
            for bad in (log[:-1]+"1",log.replace(obj,leaf.CLIP_OBJECT["osc"]),log+"\n"+row,
                        log.replace("3038227","2621091") if enabled else log[:-3]+"1 0"):
                with self.assertRaises(ValueError): leaf.receipt(bad,"toca3",enabled,esum=True)
            runs.append(dict(phase=phase,cell=cell,worker=worker,esum=enabled,vu_packet=packet,
                             metrics={k:22. if enabled else 24. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
        self.assertEqual(len(runs),17)
        self.assertTrue(toca_split.compare("toca3",runs,esum=True)["improved"])
        for bad in (dict(leaf=False),dict(esum=False),dict(worker=True),dict(vu_packet=leaf.counters("toca3",True))):
            with self.assertRaises(ValueError): toca_split.compare("toca3",[*runs[:-1],dict(runs[-1],**bad)],esum=True)
        with self.assertRaises(ValueError): toca_split.compare("toca3",runs,esum=True,box=True)

    def test_multi_kick_plan_and_exact_coverage(self):
        import toca_clip
        import toca_leaf_device as leaf
        from sound_audit import SELECTOR
        with self.assertRaises(ValueError): leaf.counters("toca2",True,matrix=True,clip=True)
        for game,key,pc,n,kicks in (("toca2","CF97DA6E36A7A699","0238",5498532,5780838),
                                    ("toca3","93237EA1DD0758CF","2358",3252439,3322845)):
            tag=leaf.KEYS[game]
            row=f"[toca-clip] {key} {n} 0 {kicks} 5"
            for entry in ("0000",pc):
                blocks=[dict(programs={f"{key}/{entry}/0/0":[n,kicks,kicks*2]})]
                if entry==pc: self.assertEqual(toca_clip.receipt(row,tag,blocks)["calls"],n)
                else:
                    with self.assertRaises(ValueError): toca_clip.receipt(row,tag,blocks)
            runs=[]
            for phase,cell,worker,core,fast in trials(None,False,False,False,True):
                live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
                cmd=trial_command(live,11700 if game=="toca2" else 9000,(43 if game=="toca2" else 47) if cell==3 else 0,
                                  phase in ("oracle","verify"),cell,phase=="profile","x",**{SELECTOR["clip"]:fast})
                self.assertEqual((cmd.count("tocaLeaf"),cmd[cmd.index("tocaLeaf")+1],cmd[cmd.index("geometry")+1]),
                                 (1,str(int(fast)),"0"))
                log=f"[leaf-object] {leaf.CLIP_OBJECT[tag]}\n[toca-leaf] {int(fast)} {key} {n*fast} 0"
                packet=leaf.receipt(log,game,fast,clip=True)
                for bad in (log[:-1]+"1",log.replace(key,"0"*16),log.replace(leaf.CLIP_OBJECT[tag],leaf.OBJECT[tag]),
                            log+"\n"+log,log[:-2]+"1 0"):
                    with self.assertRaises(ValueError): leaf.receipt(bad,game,fast,clip=True)
                runs.append(dict(phase=phase,cell=cell,clip=fast,worker=worker,vu_packet=packet,
                                 metrics={k:19. if fast else 21. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
            self.assertEqual(len(runs),17)
            self.assertTrue(toca_split.compare(game,runs,clip=True)["improved"])
            for other in ("matrix","leaf","burst","path1","place"):
                with self.assertRaises(ValueError): toca_split.compare(game,runs,clip=True,**{other:True})
            for change in (dict(clip=False),dict(worker=True),dict(matrix=False),
                           dict(vu_packet=leaf.counters(game,True,matrix=True))):
                with self.assertRaises(ValueError): toca_split.compare(game,[*runs[:-1],dict(runs[-1],**change)],clip=True)

    def test_leaf_needs_exact_program_and_no_fallback_on_both_tapes(self):
        import toca_leaf_device as leaf
        for game,key,mode,n in (("toca2","C25CC7A60EED068B",43,9691409),
                                ("toca3","B424C39FC551A4D9",47,11619146)):
            live=dict(command=["limit","0","geometry","0","ordered","0","clean","0","waits","0"],game=game)
            for kwargs in (dict(core="7"),dict(worker=True),dict(unpack=False),dict(unpack=True)):
                with self.assertRaises(ValueError):
                    trial_command(live,0,mode,True,3,False,"x",leaf=False,**kwargs)
            with self.assertRaises(ValueError): trial_command(live,0,0,True,2,False,"x",leaf=True)
            obj=leaf.OBJECT[leaf.KEYS[game]]
            header=f"[leaf-object] {obj}\n"
            for arm in (False,True):
                row=f"[toca-leaf] {int(arm)} {key} {n if arm else 0} 0\n"
                raw=header+row
                self.assertEqual(leaf.receipt(raw,game,arm)["calls"],n if arm else 0)
                for bad in (header,row,row+header,raw+row,header+raw,raw.replace(key,"0"*16),
                            raw.replace(obj,"f"*64),raw[:-2]+"1",raw[:-3]+"1 0"):
                    with self.assertRaises(ValueError): leaf.receipt(bad,game,arm)
                with self.assertRaises(ValueError): leaf.receipt(raw,game,not arm)
            runs=[]
            for phase,cell,fast in toca_split.PLACE_PLAN:
                cmd=trial_command(live,11700 if game=="toca2" else 9000,mode if cell==3 else 0,
                                  phase in ("oracle","verify"),cell,phase=="profile","x",leaf=fast)
                i=cmd.index("motegiLaunch")+2
                self.assertEqual(cmd[i:i+3],["-e","tocaLeaf",str(int(fast))])
                runs.append(dict(phase=phase,cell=cell,leaf=fast,worker=False,vu_packet=leaf.counters(game,fast),
                                 metrics={k:20. if fast else 20.25 for k in toca_split.METRICS},
                                 audio=dict(race=dict(xruns=0))))
            self.assertEqual(toca_split.compare(game,runs,leaf=True)["improved"],game=="toca2")
            bounded=[]
            for r in runs:
                arm=r["leaf"]
                packet=leaf.counters(game,arm,matrix=True)
                log=f'[leaf-object] {packet["object"]}\n[toca-leaf] {int(arm)} {key} {packet["calls"]} 0'
                self.assertEqual(leaf.receipt(log,game,arm,matrix=True),packet)
                with self.assertRaises(ValueError): leaf.receipt(log,game,arm)
                bounded.append(dict(r,matrix=arm,vu_packet=packet))
                del bounded[-1]["leaf"]
            self.assertEqual(toca_split.compare(game,bounded,matrix=True)["improved"],game=="toca2")
            for kwargs in (dict(leaf=True),dict(leaf=True,matrix=True),dict(unpack=True)):
                with self.assertRaises(ValueError): toca_split.compare(game,bounded,**kwargs)
            bounded[-1]["vu_packet"]=runs[-1]["vu_packet"]
            with self.assertRaises(ValueError): toca_split.compare(game,bounded,matrix=True)
            for options in ({},dict(unpack=True),dict(leaf=True,stream=True),dict(leaf=True,place=True)):
                with self.assertRaises(ValueError): toca_split.compare(game,runs,**options)
            for i in (0,1,3,5,11,16):
                for diff in (dict(leaf=not runs[i]["leaf"]),dict(worker=True),dict(fast_writes={}),
                             dict(vu_packet=dict(runs[i]["vu_packet"],fallback=1))):
                    bad=runs.copy()
                    bad[i]=dict(runs[i],**diff)
                    with self.assertRaises(ValueError): toca_split.compare(game,bad,leaf=True)

    def test_graphics_reuse_cannot_inherit_a_foreground_attempt(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"toca-split-20261222-235705"
            for other,game in ((source,"toca2"),(root/"toca-split-20261223-003033","toca3")):
                with self.assertRaises(ValueError): toca_split.screen_origin(root,other,game)
            source.mkdir()
            (source/"series.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"changed pre-launch"):
                toca_split.screen_origin(root,source,"toca3")
            state=dict(game="toca3",apk=SPLIT_APKS["toca3"],geometry=toca_split.HOST_RECEIPTS["toca3"][1],
                       screens=["road","finish"],runs=[],conditions=[],complete=False)
            for change in (dict(complete=True),dict(loss={}),dict(runs=["other"]),dict(conditions=["other"]),
                           dict(apk=SPLIT_APKS["toca2"]),dict(geometry="other"),dict(screens=[])):
                (source/"series.json").write_text(json.dumps({**state,**change}))
                with patch("toca_split.file_hash",side_effect=[
                        "6cb77efdd845663a77662dd23df31afb7d02fa30146214efe35b4913aa4f3347",
                        "206baf15cd24560fe87534c7448c30a4c2f31d3fbce4b6e17a9a95021a4ca7b7",
                        "79d4bc5226195154c163b1bff8b321dbef9bfedbbd64ae36bdaf66c82fd3f67a"]):
                    with self.assertRaisesRegex(ValueError,"unexpected prior"):
                        toca_split.screen_origin(root,source,"toca3")

    def test_placement_receipt_covers_lead_in_and_cross_checks_profile(self):
        state={}
        window=(8000,8700,11700,50)
        auto="[toca-place] 8001 11700 0 248 "+"3"*700+"47"*1500
        prime="[toca-place] 8001 11700 1 248 "+"7"*3700
        def verify(text,core="7",profile=()):
            return placement(text,core,window,state,profile)
        result=verify(auto,"auto")
        self.assertEqual((result["race"],result["changes"]),({"4":1500,"7":1500},2999))
        self.assertEqual(verify(prime)["race"],{"7":3000})
        for bad in (prime[:-1],prime+"7",prime.replace(" 248 "," 255 "),prime.replace("8001","8002"),
                    prime.replace(" 1 "," 0 "),prime.replace(" 248 "," 128 "),prime.replace(" 777"," 477"),
                    prime+"\n"+prime,prime[:-1]+"8",auto,""):
            with self.assertRaises(ValueError): verify(bad)
        with self.assertRaises(ValueError): verify(prime,profile=[dict(main=dict(cores={"7":99,"4":1}))])
        with self.assertRaises(ValueError): verify(auto[:-1]+"2","auto")
        for options in ((None,False,True),(None,True,False),(object(),False,False)):
            with self.assertRaises(ValueError): trials(*options,True)
        cmd=["limit","0","geometry","0","ordered","43","clean","0","waits","0"]
        live=dict(command=cmd,game="toca2")
        for core,mode,cell,worker in [("7",0,2,False),("auto",43,3,True),("3",43,3,False),("7",43,2,False)]:
            with self.assertRaises(ValueError): trial_command(live,11700,mode,True,cell,False,"x",worker=worker,core=core)

    def test_worker_trace_pins_both_producers(self):
        with TemporaryDirectory() as tmp:
            stage=Path(tmp)
            path=stage/"ordered-host/dtm-geometry-v1-60s"
            proof=path/"audit-v1.json"
            arms=("serial","worker")
            sources={arm:{"geometry.txt":hashlib.sha256(arm.encode()).hexdigest()} for arm in arms}
            for arm in arms:
                (path/arm).mkdir(parents=True)
                (path/arm/"geometry.txt").write_text(arm)
            minute=SimpleNamespace(game="toca2",host=[1,2],source="minute")
            proof.write_text(json.dumps(dict(minute="minute",game="toca2",matched=dict(pictures=2,interpreted=22),
                                             sources=sources)))
            sha=hashlib.sha256(proof.read_bytes()).hexdigest()
            with patch.dict(toca_split.HOST_RECEIPTS,{"toca2":("dtm",sha,22)}):
                self.assertEqual(toca_split.clearance(stage,minute),sha)
                for arm in arms:
                    trace=path/arm/"geometry.txt"
                    trace.write_text("changed")
                    with self.assertRaises(ValueError): toca_split.clearance(stage,minute)
                    trace.write_text(arm)
                minute.host=[1]
                with self.assertRaises(ValueError): toca_split.clearance(stage,minute)
                proof.write_text("{}")
                with self.assertRaises(ValueError): toca_split.clearance(stage,minute)

    def test_consumer_boundaries(self):
        tail=hashlib.sha256(struct.pack("<4I",5,0,8002,0)).hexdigest()
        rows=["8001 0 1 2 3 96 "+"a"*64,"8002 1 1 2 3 96 "+"b"*64,
              "0 1 0 0 0 0 "+tail,"end 1 22 "+"c"*64]
        def read(seq): return packets("\n".join(seq),[8001,8002],True)
        self.assertEqual(read(rows)["paths"],[2,4,6])
        for i,k,v in [(0,1,1),(1,1,0),(1,0,8001),(0,2,0),(0,3,-1),(1,4,4),
                      (0,5,80),(0,5,97),(1,6,"none"),(2,1,0),(2,5,16),(2,6,"a"*64),
                      (3,1,0),(3,2,-1),(3,3,hashlib.sha256().hexdigest())]:
            row=rows[i].split()
            row[k]=str(v)
            with self.subTest(i=i,k=k),self.assertRaises(ValueError):
                read(rows[:i]+[" ".join(row)]+rows[i+1:])
        for seq in (rows[:2]+rows[3:],rows+rows[-1:],rows[1:]):
            with self.assertRaises(ValueError): read(seq)

    def test_adaptive_worker_and_independent_cost_limits(self):
        def runs():
            return [dict(phase=p,cell=c,worker=w,metrics={k:20. if w else 20.25 for k in toca_split.METRICS},
                         profile=dict(main_cpu_ms=13 if w else 17,render_cpu_ms=10,process_cpu_ms=32,vu1_interpreted=12),
                         minute=dict(timer=dict(wall_ns=60_000_000_000,steps=3000)),
                         audio=dict(race=dict(wall_ns=60_000_000_000,frames=2880000,accepted=2880000,active=90000,
                                              calls=90000,errors=0,shorts=0,xruns=0)))
                    for p,c,w in toca_split.PLAN]
        decision=toca_split.decision("toca2",runs())
        self.assertTrue(decision["promote"])
        self.assertEqual(decision["timing"]["speed"]["minimum_gain_pct"],1)
        for key in ("xruns","shorts","p99_ms","sio2_to_surface_call_p95_ms","process_cpu_ms"):
            trials=runs()
            for r in trials[11:]:
                if r["worker"]:
                    target=next(t for t in (r["audio"]["race"],r["metrics"],r["profile"]) if key in t)
                    target[key]+=1
            self.assertFalse(toca_split.decision("toca2",trials)["promote"])
        trials=runs()
        trials[11]["worker"]=True
        with self.assertRaises(ValueError): toca_split.decision("toca2",trials)
        trials=runs()
        trials[5]["metrics"]["wall_ms"]=35
        with self.assertRaises(ValueError): toca_split.decision("toca2",trials)

    def test_placement_order_and_audio_cannot_be_a_worker_promotion(self):
        runs=[dict(phase=p,cell=c,worker=False,prime=prime,metrics={k:20. if prime else 20.25 for k in toca_split.METRICS},
                   profile=dict(main_cpu_ms=16,render_cpu_ms=10,process_cpu_ms=32,vu1_interpreted=12),
                   minute=dict(timer=dict(wall_ns=60_000_000_000,steps=3000)),
                   audio=dict(race=dict(wall_ns=60_000_000_000,frames=2880000,accepted=2880000,active=90000,
                                        calls=90000,errors=0,shorts=0,xruns=0)))
              for p,c,prime in toca_split.PLACE_PLAN]
        self.assertTrue(toca_split.decision("toca2",runs,place=True)["promote"])
        with self.assertRaises(ValueError): toca_split.decision("toca2",runs)
        with self.assertRaises(ValueError): toca_split.decision("toca3",runs,place=True)
        for r in runs[-6:]:
            if r["prime"]: r["audio"]["race"]["xruns"]=1
        result=toca_split.decision("toca2",runs,place=True)
        self.assertFalse(result["promote"])
        self.assertEqual(result["timing"]["xruns"]["prime"],[1,1,1])
        runs[-1]["worker"]=True
        with self.assertRaises(ValueError): toca_split.decision("toca2",runs,place=True)

    def test_unpack_arms_require_independent_decode_counts_and_serial_control(self):
        import toca_unpack
        cmd=["limit","0","geometry","0","ordered","43","clean","0","waits","0"]
        live=dict(command=cmd,game="toca2")
        for kwargs in (dict(core="7"),dict(worker=True),dict(core="auto")):
            with self.assertRaises(ValueError):
                trial_command(live,11700,43,True,3,False,"x",unpack=False,**kwargs)
        for fast,mode,cell in ((True,0,2),(True,43,2),("0",43,3),(False,47,3)):
            with self.assertRaises(ValueError): trial_command(live,11700,mode,True,cell,False,"x",unpack=fast)
        for split,worker,place in ((True,False,False),(False,True,False),(False,False,True)):
            with self.assertRaises(ValueError): trials(None,split,worker,place,True)
        runs=[]
        for p,c,w,core,fast in trials(None,False,False,False,True):
            self.assertFalse(w)
            self.assertIsNone(core)
            counts=toca_unpack.COUNTS["toca2"] if fast else [0]*4
            runs.append(dict(phase=p,cell=c,worker=False,unpack=fast,fast_writes=dict(zip(toca_unpack.OPS,counts)),
                             metrics={k:20. if fast else 20.25 for k in toca_split.METRICS},
                             profile=dict(main_cpu_ms=16,render_cpu_ms=10,process_cpu_ms=32,vu1_interpreted=12),
                             minute=dict(timer=dict(wall_ns=60_000_000_000,steps=3000)),
                             audio=dict(race=dict(wall_ns=60_000_000_000,frames=2880000,accepted=2880000,
                                                  active=90000,calls=90000,errors=0,shorts=0,xruns=0))))
        self.assertTrue(toca_split.decision("toca2",runs,unpack=True)["promote"])
        for kwargs in ({},dict(place=True),dict(place=True,unpack=True)):
            with self.assertRaises(ValueError): toca_split.compare("toca2",runs,**kwargs)
        for i in (0,1,3,5,11,16):
            bad=runs.copy()
            bad[i]=dict(runs[i],fast_writes={**runs[i]["fast_writes"],"74":1})
            with self.assertRaises(ValueError): toca_split.compare("toca2",bad,unpack=True)
        with self.assertRaises(ValueError): toca_split.compare("toca2",runs,stream=True)
        for r in runs:
            r["stream"]=r.pop("unpack")
            r["fast_nops"]=67200112 if r["stream"] else 0
        timing=toca_split.decision("toca2",runs,stream=True)["timing"]
        self.assertEqual(list(timing["xruns"]),["stock","stream"])
        for kwargs in (dict(unpack=True),dict(unpack=True,stream=True),dict(place=True,stream=True)):
            with self.assertRaises(ValueError): toca_split.compare("toca2",runs,**kwargs)
        for i in (0,3,4,11,12):
            bad=runs.copy()
            bad[i]=dict(runs[i],fast_nops=runs[i]["fast_nops"]+1)
            with self.assertRaises(ValueError): toca_split.compare("toca2",bad,stream=True)
        for r in runs:
            r["burst"]=r.pop("stream")
            r["fast_commands"]={k:v*r["burst"] for k,v in toca_split.BURST_COUNTS["toca2"].items()}
        timing=toca_split.decision("toca2",runs,burst=True)["timing"]
        self.assertEqual(list(timing["xruns"]),["stock","burst"])
        for kwargs in (dict(stream=True),dict(burst=True,stream=True),dict(burst=True,leaf=True)):
            with self.assertRaises(ValueError): toca_split.compare("toca2",runs,**kwargs)
        for i in (0,3,5,12,13,14,16):
            for name in ("cycles","fences","starts"):
                bad=runs.copy()
                counts=runs[i]["fast_commands"].copy()
                counts[name]+=1
                bad[i]=dict(runs[i],fast_commands=counts)
                with self.assertRaises(ValueError): toca_split.compare("toca2",bad,burst=True)


class Foreground(unittest.TestCase):
    def test_adjacent_activity_records_only_coarse_caller(self):
        from motegi_device import adjacent_launch,launch_source
        raw=("12-23 02:11:17.130  2827  5494 I ActivityTaskManager: START u0 {flg=0x10000000 "
             "cmp=private/other (has extras)} with LAUNCH_MULTIPLE from uid 2000 from pid 28201 "
             "callingPackage com.android.shell (BAL_ALLOW_PERMISSION) result code=0")
        def parse(line): return launch_source(line,"app/pilot")
        history=[["12-23 02:11:17.134","wm_pause_activity"]]
        sources=[parse(raw),parse(raw.replace("uid 2000","uid 10500")),parse(raw.replace("17.130","17.385"))]
        self.assertEqual(adjacent_launch(history,sources),
                         [dict(offset_ms=-4,source="shell"),dict(offset_ms=-4,source="app")])
        self.assertEqual(adjacent_launch(history*2,sources),[])
        for line in (raw.replace("private/other","app/pilot"),raw.replace("code=0","code=1"),
                     raw.replace("12-23","12-33"),raw.split(" from uid")[0]):
            self.assertIsNone(parse(line))

    def test_sound_transfer_rejects_stale_or_truncated_journals(self):
        for fault in ("none","stale","short","empty"):
            with self.subTest(fault=fault),TemporaryDirectory() as tmp:
                root=Path(tmp)
                def adb(action,*args,**kwargs):
                    if action=="pull":
                        for item in args[:-1]:
                            path=root/Path(item).name
                            path.write_bytes(b"" if path.name=="rig-images.txt" else item.encode())
                        if fault=="stale": (root/"toca-cpu.txt").write_bytes(b"old")
                        return
                    lines=[hashlib.sha256(b"" if item.endswith("rig-images.txt") else item.encode()).hexdigest()+"  "+item
                           for item in args[1:]]
                    if fault=="short": lines.pop()
                    if fault=="empty": lines=[s for s in lines if not s.endswith("rig-images.txt")]
                    return "\n".join(lines)
                def pull(): return pull_sound_journals(adb,"/pilot/",root,exact=True,clock=True,cpu=True,audio=True)
                if fault=="none":
                    self.assertEqual(set(pull()),{"surface_sha256","clock_sha256","cpu_sha256","sha256"})
                else:
                    with self.assertRaises(ValueError): pull()

    def test_injected_loss_requires_original_threads_and_order(self):
        prefix="12-23 00:28:24.451 12 "
        events=["15 I PS2Pilot: Vulkan render worker online","18 E PS2Pilot: TOCA acquisition failed status=5",
                "15 I PS2Pilot: halt TOCA presentation interrupted","15 I PS2Pilot: Motegi drained abc"]
        def verify(seq):
            toca_split.loss_order("\n".join(prefix+s for s in seq),12,"abc")
        verify(events)
        for bad in (events[::-1],events[1:],events+events[-1:],events+["15 I PS2Pilot: Motegi focus false"],
                    [events[0],events[1].replace("18 E","15 E"),*events[2:]],
                    events[:2]+[events[2].replace("15 I","18 I"),events[3]]):
            with self.assertRaises(ValueError): verify(bad)
        with self.assertRaises(ValueError):
            toca_split.loss_order("\n".join(prefix+s for s in events)+"\n12-23 00:28:24.452 13 14 I PS2Pilot: foreign",12,"abc")

    def test_android_pause_before_real_focus_loss(self):
        base="12-23 00:30:07."
        history=[(base+str(t),name) for t,name in [(100,"input_focus:entering"),(343,"wm_pause_activity"),
                                                    (495,"input_focus:leaving"),(900,"wm_stop_activity")]]
        log=base+"496 12 12 I PS2Pilot: Motegi focus false\n"+base+"809 12 15 I PS2Pilot: Motegi drained abc"
        self.assertEqual(pause_order(history,log),dict(pause_to_callback_ms=153,callback_to_drain_ms=313))
        for bad in (history[::-1],history[:1]+history[2:],history+history[-1:]):
            with self.assertRaises(ValueError): pause_order(bad,log)
        with self.assertRaises(ValueError): pause_order(history,log.replace("496","230"))

    def test_post_drain_pause_is_not_a_native_focus_stop(self):
        base="12-23 00:53:"
        history=[(base+t,k) for t,k in (("09.074","input_focus:entering"),("24.847","wm_pause_activity"),
                                       ("24.880","input_focus:leaving"),("25.742","wm_stop_activity"))]
        log=(base+"12.971 12 18 E PS2Pilot: TOCA acquisition failed status=5\n"+
             base+"13.157 12 15 I PS2Pilot: Motegi drained abc")
        self.assertEqual(late_pause(history,log),dict(acquire_to_drain_ms=186,drain_to_pause_ms=11690,
                                                      pause_to_leave_ms=33))
        with self.assertRaises(ValueError): pause_order(history,log)
        for bad in (log.replace("13.157","24.847"),log.replace("12.971","14.971"),
                    log.replace("status=5","status=4"),log+"\n"+log):
            with self.assertRaises(ValueError): late_pause(history,bad)

    def test_focus_stop_requires_a_join_and_matching_drain(self):
        token="a"*24
        prefix="12-22 23:56:16.805 12 "
        events=["Geometry worker online","Motegi focus false","Geometry worker joined",
                "halt TOCA presentation interrupted","Motegi drained "+token]
        lines=[prefix+("12" if i==1 else "15")+" I PS2Pilot: "+s for i,s in enumerate(events)]
        def verify(rows): return focus_drain("\n".join(rows),12,token,True)
        self.assertEqual(verify(lines),15)
        for bad in (lines[:-1],lines[:2]+lines[3:],lines[:2]+lines[2:4][::-1]+lines[4:],
                    lines+[lines[-1]],lines[:1]+[lines[1].replace(" 12 12 "," 12 15 ")]+lines[2:],
                    [lines[0].replace(" 12 15 "," 13 15 ")]+lines[1:],lines[:-1]+[lines[-1]+"0"],
                    lines+[prefix+"15 E PS2Pilot: TOCA acquisition failed status=5"]):
            with self.assertRaises(ValueError): verify(bad)

    def test_focus_events_exclude_other_activities_and_payloads(self):
        stamp="12-22 23:56:16.805"
        component="org.pipeknight.toca2.pilot/org.pipeknight.mobile.Motegi"
        def adb(*args,**kwargs):
            return "\n".join([stamp+" 12 15 I wm_pause_activity: [0,other,private]",
                              stamp+" 12 15 I wm_pause_activity: [0,"+component+",private]",
                              stamp+" 12 15 I input_focus: [Focus leaving "+component+",other]",
                              stamp+" 12 15 I other: "+component])
        self.assertEqual(focus_history(adb,component,dict(observer=stamp+" 1 2 I PS2Pilot: observer")),
                         [[stamp,"wm_pause_activity"],[stamp,"input_focus:leaving"]])

    def test_minute_image_batch(self):
        for fault in ("none","reordered","short","damaged","duplicate"):
            with self.subTest(fault=fault),TemporaryDirectory() as tmp:
                folder=Path(tmp)
                def adb(action,*args,**kwargs):
                    if action=="pull":
                        for item in args[:-1]: (folder/Path(item).name).write_bytes(item.encode())
                        return ""
                    sums=[hashlib.sha256(item.encode()).hexdigest()+"  "+item for item in args[1:]]
                    if fault=="reordered": sums.reverse()
                    if fault=="short": sums.pop()
                    if fault=="damaged": (folder/"test-9000.png").write_bytes(b"corrupt")
                    return "\n".join(sums)
                def pull(): pull_minute_images(adb,"/sdcard/test/",folder,[8999,8950,9000 if fault!="duplicate" else 8950])
                if fault=="none": pull()
                else:
                    with self.assertRaises(ValueError): pull()

    def test_request_history_must_be_live_and_unique(self):
        token="a"*24
        observer=f"12-22 19:25:39.222 11 12 I PS2Pilot: observer-{token}"
        line=f"12-22 19:25:40.123 15 16 I PS2Pilot: Motegi waiting {token}"
        good=["15",observer,line]
        self.assertEqual(waiting_request("\n".join(good),observer,token),(15,line))
        for rows in ([],["15 14",observer,line],["16",observer,line],["15",line,observer],
                     good+[line],good+[observer],good+[line.replace("waiting","ready")],good[:-1]+[line+"b"]):
            with self.assertRaises(ValueError): waiting_request("\n".join(rows),observer,token)

    def test_observer_round_trip(self):
        token="a"*24
        marker="observer-"+token
        args=SimpleNamespace(adb="adb",port="5038",toca_sound=2,flight=2,sound_detail=False,motegi_background=False)
        for fault in ("none","late","duplicate","pid","token","dead"):
            manifest=dict(game="toca2",apk=SPLIT_APKS["toca2"],route=dict(start=8700,limit=11700),sound={})
            events=Queue()
            commands=[]
            started=Event()
            def log(msg,pid=15,priority="I"):
                events.put(f"12-22 19:25:40.123 {pid} 16 {priority} PS2Pilot: {msg}\n")
            def adb(*cmd,**kwargs):
                commands.append(cmd)
                if cmd[:2]==("shell","log"):
                    self.assertEqual(cmd[-1],marker)
                    log("Motegi waiting "+token,99)
                    log("observer-"+"b"*24)
                    log(marker,2)
                    return ""
                if cmd[0]=="instrument":
                    if fault=="late": self.assertTrue(started.wait(6))
                    if fault=="duplicate": log(marker,2)
                    log("Motegi waiting "+("b"*24 if fault=="token" else token))
                    log(ACTIVITY[0])
                    log(ACTIVITY[2])
                    log("Motegi ready 2 2 foreground",99 if fault=="pid" else 15)
                    log("TOCA acquisition failed status=4",99,"E")
                    log("TOCA acquisition failed status=5",15,"E")
                    log("Motegi drained "+token)
                    return "INSTRUMENTATION_CODE: 1"
                if cmd[0]=="shell" and cmd[1].startswith("pidof "):
                    return (f"15\n12-22 19:25:40.123 2 16 I PS2Pilot: {marker}\n"
                            f"12-22 19:25:40.123 15 16 I PS2Pilot: Motegi waiting {token}")
                if cmd[:3]==("shell","am","start"):
                    started.set()
                    return "Starting"
                if cmd[:3]==("shell","am","broadcast"): return "Broadcast completed: result=0"
                return "showing=false"
            with self.subTest(fault=fault),TemporaryDirectory() as tmp,patch("motegi_device.subprocess.Popen") as popen,\
                 patch("motegi_device.held_snapshots",return_value=({"thermal":"0"},{"thermal":"3"})):
                proc=popen.return_value
                proc.stdout=iter(events.get,None)
                proc.terminate.side_effect=lambda:events.put(None)
                path=Path(tmp)
                cmd=["instrument","motegiLaunch",token,"tocaSound","2"]
                if fault=="dead":
                    with patch("motegi_device.threading.Thread.is_alive",return_value=False):
                        with self.assertRaises(RuntimeError): measure(adb,args,cmd,path,manifest)
                    self.assertFalse(any(c[0]=="instrument" for c in commands))
                    continue
                _,timing=measure(adb,args,cmd,path,manifest)
                data=json.loads((path/"sound-display.json").read_text())
                self.assertEqual(bool(data["errors"]),fault not in ("none","late"))
                if fault not in ("none","late"):
                    self.assertNotIn("release",data)
                    continue
                self.assertEqual(data["requested_pid"],15)
                self.assertEqual(sum(cmd[:3]==("shell","am","start") for cmd in commands),1)
                self.assertEqual("waiting_replay" in data,fault=="late")
                self.assertEqual(data.get("waiting_echo",False),fault=="late")
                self.assertEqual(data["release"]["token"],token)
                self.assertEqual(data["snapshots"]["after"],{"thermal":"0"})
                self.assertEqual(data["release"]["after"],{"thermal":"3"})
                self.assertEqual(set(data["drain_host_ns"]),{"layer","sensors","broadcast"})
                self.assertIn("status=5",timing)
                self.assertNotIn("status=4",timing)
                self.assertEqual(data["activity"],[ACTIVITY[0],ACTIVITY[2]])
                self.assertNotIn("replay",data)
                self.assertEqual((path/"launch.log").read_text().splitlines()[0],data["observer"])

    def test_callback_sequence_and_partial_logcat(self):
        token="a"*24
        observer=f"12-22 19:25:39.222 11 12 I PS2Pilot: observer-{token}"
        events=["Motegi waiting "+token,ACTIVITY[0],ACTIVITY[2],"Motegi ready 2 2 foreground","Motegi drained "+token]
        data=dict(pid=15,release=dict(token=token),observer=observer,activity=events[1:3])
        trace=[f"15:{token}","1:created","3:surface 640x480 true","5:focus true"]
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            def read(entries,labels=events):
                (path/"launch.log").write_text("\n".join([observer,*["12-22 19:25:40.123 15 16 I PS2Pilot: "+s for s in labels]]))
                (path/"result.txt").write_text("INSTRUMENTATION_RESULT: tocaCallbacks="+"|".join(entries))
                check_activity(path,data,2,callbacks=6)
            read(trace)
            for count in (0,2):
                (path/"result.txt").write_text(("INSTRUMENTATION_RESULT: tocaCallbacks="+"|".join(trace)+"\n")*count)
                with self.assertRaisesRegex(ValueError,"one tocaCallbacks trace"):
                    check_activity(path,data,2,callbacks=6)
            for seq in (trace[:-1],trace+trace[1:2],trace[:2]+trace[3:],trace[:1]+trace[1:][::-1],
                        [f"16:{token}",*trace[1:]],["15:"+"b"*24,*trace[1:]],trace[:-1]+["6:focus true"],
                        trace[:-1]+["3:focus true"],trace[:2]+["2:surface 320x240 true",trace[3]]):
                with self.assertRaises(ValueError): read(seq)
            with self.assertRaises(ValueError): read(trace,events[:2]+["Motegi focus false"]+events[2:])

    def test_crash_recovery_rejects_stale_stderr(self):
        package="org.pipeknight.toca3.pilot"
        log="\n".join(["t 14 15 F libc : Fatal signal 6 (SIGABRT)","t 19 20 F libc : Fatal signal 6 (SIGABRT)",
                       f"t 6 7 F DEBUG : pid: 14, tid: 15, name: Thread >>> {package} <<<",
                       f"t 8 9 F DEBUG : pid: 19, tid: 20, name: Thread >>> {package} <<<"])
        for tid,changed in ((15,False),(99,False),(15,True)):
            stream=f"thread '<unnamed>' ({tid}) panicked at src/lib.rs:605:5:\n".encode()
            sha=hashlib.sha256(stream).hexdigest()
            hashes=iter([sha,"0"*64 if changed else sha])
            def adb(*cmd,**kwargs):
                if cmd[0]=="logcat": return log
                if cmd[0]=="pull": return cmd[-1].write_bytes(stream)
                if cmd[1]=="sha256sum": return next(hashes)
                return "2026-12-22"
            with TemporaryDirectory() as tmp:
                path=Path(tmp)
                capture_crash(adb,path,14,package)
                fault=json.loads((path/"crash-buffer-v1.json").read_text())
                self.assertEqual((len(fault["signal"]),len(fault["debug"])),(1,1))
                capture_panic(adb,path)
                self.assertEqual((path/"recovered-stderr-v1.txt").exists(),tid==15 and not changed)
