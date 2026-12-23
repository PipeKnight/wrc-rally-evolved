"""Challenge the endpoint audit with separate guest, output and calibration clocks."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from motegi_device import ACTIVITY,aliases,launch_history
from ordered_live import live_screen
from ordered_series import screen
from sound_audit import EE,MINUTE_APKS,PRESENT_APKS,Sample,common_micro,endpoint,present_screen,surface,timestamps
from sound_profile import depth,trace
from sound_series import DTM_SCREENS,PLAN,check_activity,check_output,display,prior_graphics,summarize


class Endpoint(unittest.TestCase):
    def test_activity_binds_observer_and_recovered_history(self):
        token="0123456789abcdef01234567"
        def line(msg,pid=512):
            return f"12-22 20:59:07.879 {pid} 513 I PS2Pilot: {msg}"
        observer=line("observer-"+token,111)
        replay=[line("Motegi waiting "+token),*map(line,ACTIVITY),line("Motegi ready 3 2 foreground")]
        data=dict(pid=512,observer=observer,release=dict(token=token),activity_source="logcat-replay",
                  activity=list(ACTIVITY),replay=replay)
        launch=[observer,*replay[:2],*replay[3:],line("Motegi drained "+token)]
        with TemporaryDirectory() as out:
            path=Path(out)
            def read(lines,**changes):
                (path/"launch.log").write_text("\n".join(lines))
                check_activity(path,dict(data,**changes),3)
            read(launch)
            for bad in (launch[1:],launch+[observer],launch[1:]+[observer],launch[:-1],launch[::-1]):
                with self.assertRaises(ValueError): read(bad)
            for bad in (replay[::-1],replay[1:],replay+[replay[2]],[*replay[:2],line(ACTIVITY[1],777),*replay[3:]]):
                with self.assertRaises(ValueError): read(launch,replay=bad)
            wrong=observer.replace(token,"0"*24)
            with self.assertRaises(ValueError): read([wrong,*launch[1:]],observer=wrong)

    def test_activity_recovery_requires_all_markers_from_one_launch(self):
        token="0123456789abcdef01234567"
        ready="Motegi ready 3 2 foreground"
        seen=[ACTIVITY[0],ACTIVITY[2]]
        def line(msg,pid=512):
            return f"12-22 20:59:07.879 {pid} 513 I PS2Pilot: {msg}"
        good=[line("Motegi waiting "+token),*map(line,ACTIVITY),line(ready)]
        def read(lines,partial=seen):
            return launch_history("\n".join(lines),512,token,ready,partial)
        self.assertEqual(read([*good[:2],line(ACTIVITY[1],777),*good[2:]]),list(ACTIVITY))
        for bad in ([line("Motegi waiting "+"f"*24),*good[1:]],good[:-1],good[1:],good[::-1],
                    [*good[:2],line(ACTIVITY[1],777),*good[3:]],good[:2]+good[3:],
                    [*good[:2],good[3],good[2],good[4]],*[good+[s] for s in good]):
            with self.assertRaises(ValueError): read(bad)
        for bad in (seen[::-1],list(ACTIVITY),seen*2,["Motegi focus false"]):
            with self.assertRaises(ValueError): read(good,bad)

    def test_graphics_reuse_cannot_import_interrupted_trials(self):
        root=Path.cwd()
        name,sha,screens=DTM_SCREENS
        apk=PRESENT_APKS["toca2"]
        original=dict(game="toca2",apk=apk,complete=False,runs=[],conditions=[],screens=["early","turn"])
        def reuse(prior,hashes,game="toca2",digest=apk):
            with patch("sound_series.load",return_value=prior),patch("sound_series.file_hash",side_effect=hashes):
                return prior_graphics(root,root/name,game,digest)
        hashes=[sha,*screens]
        self.assertEqual(reuse(original,hashes)[1],original["screens"])
        for change in (dict(complete=True),dict(runs=["old"]),dict(conditions=["hash"]),dict(game="toca3")):
            with self.assertRaises(ValueError): reuse(dict(original,**change),hashes)
        for i in range(len(hashes)):
            with self.assertRaises(ValueError): reuse(original,hashes[:i]+["0"*64]+hashes[i+1:])
        with self.assertRaises(ValueError): reuse(original,hashes,digest=MINUTE_APKS["toca2"])

    def tape(self,hz,detail):
        size=48000//hz
        # A slow game supplies one field every 30 ms, including one lost write.
        rows={i:[i,30_000_000*i,0,0,i*(EE//hz)] for i in range(1,5)}
        start=Sample(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,3,200,-895,0,0,300)
        tape=[start]
        for i in (range(1,5) if detail else (1,4)):
            end=rows[i][1]
            accepted=size*i-32*int(i>=3)
            tape.append(Sample(1,i,size*i//32,size*i,accepted,0,int(i>=3),1000*i,i,
                               (end-10_000_000 if detail or i==1 else 50_000_000),end-1,21_000_000 if i>1 else 500_000,
                               accepted,accepted,i,4,end+1,-895,0,0,end+100))
        if detail:
            written=accepted
            frames=xruns=0
            for phase,count in ((2,75),(3,12),(4,75)):
                for i in range(count+1):
                    if i:
                        if phase==3: xruns+=1
                        else: frames+=960
                    end=tape[-1].after+(20_000_000 if i else 10_000)
                    tape.append(Sample(phase,i,frames//32,frames,frames,0,0,0,0,0,0,0,
                                       written+frames,written+frames,4+xruns,4,end,-895 if phase==3 else 0,
                                       written+frames,end-5000,end+100))
        return tape,rows

    def audit(self,tape,rows,hz,detail):
        lines=[f"S 1 1 4 {int(detail)} 48000 2 1 240 4096 1920 10 1 2"]
        lines.extend("A "+" ".join(map(str,s)) for s in tape)
        return endpoint("\n".join(lines),rows,1,4,hz,detail)

    def test_guest_vs_endpoint(self):
        for hz in (50,60):
            for detail in (True,False):
                tape,rows=self.tape(hz,detail)
                res=self.audit(tape,rows,hz,detail)
                race=res["race"]
                self.assertEqual(race["frames"],144000//hz)
                self.assertEqual(race["frames"]-race["accepted"],32)
                self.assertEqual(race["xruns"],3)
                self.assertEqual(race["timestamps"]["valid"],0)
                self.assertEqual(race["guest_drought"]["ms"],90-3000/hz)
                if detail:
                    self.assertEqual(res["continuous"]["steady"]["accepted"],48000)
                    self.assertEqual(res["pause"]["xruns"],12)
                    self.assertEqual(res["recovery"]["steady"]["timestamps"]["valid"],51)
                else:
                    self.assertNotIn("recovery",res)

    def test_invalid_evidence(self):
        tape,rows=self.tape(50,True)
        for i,k,v in [(2,"state",3),(3,"accepted",2880),(3,"errors",0),(4,"first_write",1),
                      (1,"before",20),(2,"index",1),(2,"written",1921),(2,"longest_gap",1),
                      (1,"errors",1),(1,"longest_gap",15_000_000),(5,"frames",960),(6,"active",1),
                      (83,"calls",0),(84,"before",1),(-1,"phase",2)]:
            bad=tape.copy()
            bad[i]=bad[i]._replace(**{k:v})
            with self.subTest(i=i,k=k),self.assertRaises(ValueError):
                self.audit(bad,rows,50,True)
        with self.assertRaises(ValueError): self.audit(tape[:-1],rows,50,True)
        with self.assertRaises(ValueError): self.audit(tape,rows,60,True)
        rows[3][4]+=1
        with self.assertRaises(ValueError): self.audit(tape,rows,50,True)

    def test_short_write_and_endpoint_clock(self):
        tape,rows=self.tape(60,True)
        for i in range(3,len(tape)):
            s=tape[i]
            tape[i]=s._replace(written=s.written+17,read=s.read+17)
            if i<=4: tape[i]=tape[i]._replace(errors=0,shorts=1,accepted=s.accepted+17)
        race=self.audit(tape,rows,60,True)["race"]
        self.assertEqual((race["shorts"],race["errors"],race["accepted"]),(1,0,2385))
        a,b=tape[-2:]
        stats=timestamps([a,a,tape[0],b])
        self.assertEqual((stats["valid"],stats["stale"],stats["discontinuities"]),(3,1,0))
        for fault in (a,b._replace(timestamp=a.timestamp),b._replace(position=a.position-1)):
            bad=timestamps([a,b,fault])
            self.assertGreater(bad["discontinuities"],0)
            self.assertNotIn("frames_per_s",bad)

    def test_matched_sound_series(self):
        self.assertEqual(PLAN,[("verify",2),("verify",3),("profile",3)]+[("aa",2)]*6+
                         [("paired",i) for i in (2,3,3,2,2,3)])
        for hz in (50,60):
            shared={}
            results=[]
            for phase,cell in PLAN:
                # The profile is deliberately slow and must not enter the pairs.
                ms=80 if phase=="profile" else 20 if cell==2 else 21
                result=dict(phase=phase,cell=cell,metrics=dict(wall_ms=ms,speed_pct=100000/(ms*hz),
                            p95_ms=ms+1,p99_ms=ms+2,worst100_ms=ms,sio2_to_surface_call_p95_ms=ms*3))
                if cell==3:
                    detail=phase=="profile"
                    tape,rows=self.tape(hz,detail)
                    audio=result["audio"]=self.audit(tape,rows,hz,detail)
                    last=["A",*map(str,tape[-1])]
                    counts=[(last[15],last[13])]
                    check_output(audio,detail,counts,last,shared)
                    self.assertEqual(audio["config"]["detail"],int(detail))
                results.append(result)
            summary=summarize(results)
            self.assertEqual(summary["savings"],[-5]*3)
            self.assertEqual(summary["sound"]["wall_ms"],21)
            self.assertEqual(len(summary["audio"]),3)
            for broken in ([],[("0",last[13])],[(last[15],"1")],counts*2):
                with self.assertRaises(ValueError): check_output(audio,False,broken,last,shared)
            audio["config"]["device"]+=1
            with self.assertRaises(ValueError): check_output(audio,False,counts,last,shared)
            results[4]["metrics"]["wall_ms"]=21
            with self.assertRaises(ValueError): summarize(results)
            with self.assertRaises(ValueError): summarize(results[:-1])

    def test_layer_candidates(self):
        short="SurfaceView[org.pipeknight.toca2.pilot/org.pipeknight.mobile.Motegi](BLAST)"
        row="RequestedLayerState{"+short+"#7197 parentId=7196}"
        self.assertEqual(aliases(row),[row,short+"#7197",short])
        self.assertEqual(aliases(short),[short])
        frames={i:[0,0,0,i*1000+100,*([0]*6),i*1000] for i in (1,2)}
        history=["8333333","1020 1310 1100","2050 2310 2180"]
        marks=[[f,{row:history[:1],short+"#7197":history,short:history[:1]}] for f in (-100,0,3)]
        result=display("toca2",marks,frames,{0:50,1:1250},0,2)
        self.assertFalse(result["verified"])
        self.assertTrue(result["histories"][short+"#7197"]["complete_join"])
        self.assertFalse(result["histories"][row]["complete_join"])
        marks[-1][1].pop(row)
        self.assertNotIn("histories",display("toca2",marks,frames,{0:50,1:1250},0,2))

    def test_present_probes_cannot_change_comparison_arms(self):
        for game,arms in (("toca2",[26,43]),("toca3",[15,47])):
            for digest in (PRESENT_APKS[game],MINUTE_APKS[game]):
                with self.subTest(game=game,apk=digest):
                    self.check_arms(game,digest,arms)

    def check_arms(self,game,digest,arms):
        with self.subTest(suite=22):
            self.assertTrue(present_screen(game,digest,22,arms))
            for other in (arms[1:],arms[::-1],arms+[0],[15,43],[26,47]):
                self.assertFalse(present_screen(game,digest,22,other))
            self.assertFalse(present_screen(game,"f"*64,22,arms))
            self.assertFalse(present_screen(game,digest,6,arms))
            with self.assertRaisesRegex(ValueError,"foreground probe"):
                live_screen(None,None,digest,arms[1],game,arms[0])
            meta=dict(game=game,joint_vu=game=="toca3")
            first=8700 if game=="toca2" else 6100
            with (patch("ordered_series.control",return_value=(meta,dict(first=first,end=first+100),None)),
                  patch("ordered_series.file_hash",return_value=digest),
                  patch("ordered_series.driver_info",return_value=(22,True))):
                for paired,opts in ((False,dict(dispatch_clock=True)),(True,dict(baseline=arms[0])),(False,{})):
                    with self.assertRaisesRegex(ValueError,"verification-only arms"):
                        screen.__wrapped__(None,Path("control"),arms[1:] if paired else arms,paired,archive=digest,**opts)

    def test_only_the_extra_world_tour_fixture_can_be_removed(self):
        digest=PRESENT_APKS["toca3"]
        common=dict(loads=6190,commands=9,cuts=3,deferred=0)
        tests={i:dict(dual_test={},ring=common.copy()) for i in (0,4,15,47)}
        tests[15]["ring"].update(loads=10291,commands=12,cuts=5)
        tests[15]["inherit"]=dict(loads=4101,cuts=2,partial=4099,comparisons=1,words=1048576,groups=0,invalid=0)
        source=deepcopy(tests)
        result=common_micro("toca3",digest,22,tests)
        self.assertEqual(result[15],result[47])
        self.assertEqual(tests,source)
        for mode,group in ((15,"inherit"),(15,"ring"),(47,"ring")):
            for name in tests[mode][group]:
                if name=="deferred": continue
                bad=deepcopy(tests)
                bad[mode][group][name]+=1
                with self.subTest(mode=mode,key=name),self.assertRaises(ValueError):
                    common_micro("toca3",digest,22,bad)
        for mode,name in ((15,"inherit"),(15,"ring"),(47,"dual_test"),(0,"dual_test")):
            bad=deepcopy(tests)
            del bad[mode][name]
            with self.assertRaises(ValueError): common_micro("toca3",digest,22,bad)
        for bad in ({**tests,47:tests[15]}, {0:tests[0],4:tests[4],15:tests[15],48:tests[47]}):
            with self.assertRaises(ValueError): common_micro("toca3",digest,22,bad)
        with self.assertRaises(ValueError): common_micro("toca3",PRESENT_APKS["toca2"],22,tests)

    def test_exact_present_bounds_and_fences(self):
        frames={i:[i,0,i*1000-20,i*1000+100,*([0]*6),i*1000] for i in (1,2,3)}
        lines=[f"{t} {t+50} 1" for t in (1000,2000,3000)]
        for broken in (lines[1:],lines+[lines[-1]],lines[::-1]):
            with self.assertRaises(ValueError): surface("\n".join(broken),frames)
        for line in ("1999 2050 1","2000 1999 1","2000 2101 1","2000 2050 2","2000 2050 0"):
            with self.assertRaises(ValueError): surface("\n".join([lines[0],line,lines[2]]),frames)
        rows=surface("\n".join(lines),frames)
        self.assertEqual((frames[1][3],rows[1][3]),(1100,1050))
        polls={0:100,1:1300,2:2100}
        period="8333333"
        a,b,c="1010 1200 1110","2020 2260 2160","3030 3220 3110"
        pending=f"2020 {(1<<63)-1} 2160"
        first=[period,a,pending]
        second=[period,b,c]
        data=trace([first,second],rows,polls,[1])
        self.assertEqual((data["resolved"],data["matched"],data["overlaps"]),(1,3,[1]))
        for bad in ([first,[period,c]], [first,[period,pending,c]], [first,second,first],
                    [first,[period,b,b,c]], [first,[period,b,"3070 3220 3110"]],
                    [first,[period,b,"3040 3200 3000",c]], [first,[period,b.replace("2160","2140"),c]],
                    [first,[period,b,"3030 2260 2170"]], [first,[],second], [first,["16666667",b,c]]):
            with self.assertRaises(ValueError): trace(bad,rows,polls,[1])
        for incomplete in ({0:100,2:2100},{0:100,1:99,2:2100}):
            with self.assertRaises(ValueError): trace([first,second],rows,incomplete,[1])
        for edges in ([3],[1,1],[2,1]):
            with self.assertRaises(ValueError): trace([first,second],rows,polls,edges)
        rows[1][3]=2000
        with self.assertRaises(ValueError): trace([first,second],rows,polls,[1])

    def test_xrun_attribution_requires_detailed_boundaries(self):
        tape,_=self.tape(50,True)
        rows=[s._replace(read=s.written-n) for s,n in zip(tape[1:5],(30,0,20,10))]
        self.assertNotIn("min_frames",depth(rows[::3],detailed=False))
        sample=depth(rows,detailed=True)
        self.assertEqual((sample["empty_samples"],sample["min_at"],sample["max_frames"]),(1,2,30))
        self.assertEqual([e["after"] for e in sample["events"]],[1,2,3])
        for bad in (rows[::3],rows[::-1],[*rows,tape[5]],[rows[0]._replace(read=1000)]):
            with self.assertRaises(ValueError): depth(bad,detailed=True)
