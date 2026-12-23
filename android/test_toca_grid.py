"""Exercise continuous-race failures which a single average would hide."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch

import clio_endurance
from pilot_manifest import file_hash
from sound_audit import EE,GRID_APKS,Sample,endpoint
from toca_grid import Grid,power,twenty
from toca_minute import grid_qualification,trials


class GridTests(unittest.TestCase):
    def test_long_drive_is_clean_serial_only(self):
        grid=SimpleNamespace(seconds=1200)
        self.assertEqual(trials(grid,False,False,False),[("endurance",3,False,None,None)])
        with self.assertRaises(ValueError): trials(grid,False,False,False,True)
        for options in ((True,False,False),(False,True,False),(False,False,True)):
            with self.assertRaises(ValueError): trials(grid,*options)
        for seconds in (0,600,1201):
            with self.assertRaises(ValueError): trials(SimpleNamespace(seconds=seconds),False,False,False)

    def test_clio_cut_count_cannot_hide_a_missing_or_duplicate_epoch(self):
        with TemporaryDirectory() as tmp:
            grid=Grid.__new__(Grid)
            grid.game,grid.folder="toca3",Path(tmp)
            grid.checkpoint,grid.first,grid.last=7100,7700,7800
            (grid.folder/"fixed").mkdir()
            def read(seq):
                (grid.folder/"fixed/host.log").write_text("".join(f"[ring-field] {i} 1 1 1 0 1 1 1 1 1\n" for i in seq))
                return grid.passes(7700,7800)
            fields=list(range(7100,7800))
            self.assertEqual(read(fields),[200])
            for wrong in (fields[1:],fields[:-1],fields[:-1]+fields[-2:-1],fields+[7800]):
                with self.assertRaises(ValueError): read(wrong)

    def test_long_drive_requires_the_same_grid_and_a_rechecked_entry(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            source=root/"toca-grid-20261223-000000"
            source.mkdir()
            state=dict(game="toca2",complete=True,grid=60,apk=GRID_APKS["toca2"])
            for change in (dict(complete=False),dict(grid=1200),dict(game="toca3"),dict(apk="old"),{}):
                (source/"series.json").write_text(json.dumps({**state,**change}))
                with patch("toca_minute.audit",return_value=dict(passed=False)) as audit:
                    with self.assertRaises(ValueError): grid_qualification(root,"toca2",root,source)
                    self.assertEqual(audit.called,not change)
            with self.assertRaises(ValueError): grid_qualification(root,"toca2",root,root/"toca-entry-20261223-000000")

    def test_intermediate_throttle_and_lagged_observer(self):
        first,last,hz=8700,68700,50
        device=dict(policy3_max_khz="2592000",policy7_max_khz="2227200",thermal="0",wakefulness="Awake")
        base=dict(device,rss_kib="600000",available_kib="2000000",charging="2",battery_deci_c="355",
                  policy3_khz="2200000",policy7_khz="864000")
        rows={f:[0]*10+[f*20_000_000] for f in range(first,last,hz*30)}
        samples=[dict(pid=43,field=f,sample=dict(base,begin_s=str(f/50+11),end_s=str(f/50+11.1))) for f in rows]
        def verify(events):
            return power(dict(pid=43,power=events),device,rows,first,last,hz)
        self.assertEqual(len(verify(samples)),40)
        for update in (dict(thermal="3"),dict(policy7_max_khz="2841600"),dict(rss_kib="0"),dict(charging="1"),
                       dict(wakefulness="Dozing"),dict(begin_s="489",end_s="489.1"),dict(end_s="nan")):
            changed=deepcopy(samples)
            changed[10]["sample"].update(update)
            with self.assertRaises(ValueError): verify(changed)
        for bad in (samples[1:],samples[:-1],samples+[samples[-1]],[dict(samples[0],pid=44),*samples[1:]]):
            with self.assertRaises(ValueError): verify(bad)

    def test_grid_verification_cannot_substitute_for_endurance_power(self):
        for first,hz in ((7700,60),(8700,50)):
            last=first+60*hz
            device=dict(thermal="0",wakefulness="Awake")
            data=dict(pid=41,power=[])
            rows={}
            for f,t in ((first,150),(first+30*hz,222)):
                rows[f]=[0]*10+[t*10**9]
                sample=dict(device,rss_kib="600000",available_kib="2000000",charging="2",battery_deci_c="354",
                            policy3_khz="1920000",policy7_khz="864000",begin_s=str(t+8),end_s=str(t+8.5))
                data["power"].append(dict(pid=41,field=f,sample=sample))
            self.assertEqual(len(power(data,device,rows,first,last,hz,probe=True)),2)
            with self.assertRaises(ValueError): power(data,device,rows,first,last,hz)
            with self.assertRaises(ValueError): power(data,device,rows,first,first+1200*hz,hz,probe=True)
            for bad in (dict(pid=40),dict(field=first),dict(sample=dict(sample,rss_kib=None)),
                        dict(sample=dict(sample,begin_s="189",end_s="190"))):
                changed=deepcopy(data)
                changed["power"][1].update(bad)
                with self.assertRaises(ValueError): power(changed,device,rows,first,last,hz,probe=True)

    def test_schedule_requires_both_original_journals(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"author").mkdir()
            files=[root/"author"/name for name in ("rig-fields.txt","rig-recorded.txt")]
            for f in files: f.write_bytes(f.name.encode())
            expected=({9527:128},*map(file_hash,files),"clock")
            with patch.dict(clio_endurance.SCHEDULES,{(2,60):expected}):
                self.assertEqual(clio_endurance.schedule(root,2,60),({9527:128},"clock"))
                for f in files:
                    f.write_bytes(b"other")
                    with self.assertRaises(ValueError): clio_endurance.schedule(root,2,60)
                    f.write_bytes(f.name.encode())
                with self.assertRaises(ValueError): clio_endurance.schedule(root,1,1200)

    def test_conflicting_phone_state_is_preserved(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            grid=Grid.__new__(Grid)
            grid.state=root/"state"
            grid.state.write_bytes(b"verified")
            grid.filename="rig-dtm-16-8000.state"
            grid.tape=grid.state
            grid.seed=grid.card="seed"
            grid.state_sha=grid.seed_sha=grid.sha=file_hash(grid.state)
            def adb(*args,**kwargs):
                self.assertEqual(args[0],"shell")
                self.assertIn(grid.filename,args[1])
                return "different  /pilot/"+grid.filename
            with self.assertRaisesRegex(ValueError,"conflicting"):
                grid.prepare(adb,root,root,"/pilot/")

    def test_audio_uses_exact_recorded_delivery_and_each_minute(self):
        first,last,hz=7700,79700,60
        rows={f:[f,f*1_000_000_000//hz,0,0,f*(EE//hz)+128*int(f>=9527)] for f in range(first,last+1)}
        host={f:[r[4]] for f,r in rows.items()}
        events=[Sample(0,0,*([0]*13),3,200,-895,0,0,300)]
        for i in range(21):
            f=first+i*3600
            t=rows[f][1]
            frames=(i+1)*2880000
            events.append(Sample(1,f,frames//32,frames,frames,0,0,1000*(i+1),frames//32,
                                 t-59_990_000_000,t-1,17_000_000,frames,frames-960,0,4,t+1,-895,0,0,t+100))
        def verify(events):
            lines=[f"S 1 {first} {last} 0 48000 2 1 240 4096 1920 10 1 2"]
            lines.extend("A "+" ".join(map(str,s)) for s in events)
            return endpoint("\n".join(lines),rows,first,last,hz,False,grid_host=host)
        sound=verify(events)
        self.assertEqual(len(sound["minutes"]),20)
        self.assertEqual(sound["race"]["accepted"],57600000)
        with self.assertRaises(ValueError): verify(events[:10]+events[11:])
        rows[9527][4]-=1
        with self.assertRaises(ValueError): verify(events)
        rows[9527][4]+=1
        result=dict(phase="endurance",cell=3,worker=False,profile=dict(worst_ms=18),surface=dict(calls=72600),
                    minute=dict(timer=dict(first=first,last=last,steps=72000,wall_ns=1200*10**9,drift_pct=0.,
                                minutes=[dict(first=first+i*3600,wall_ns=60*10**9,drift_pct=0.) for i in range(20)]),
                                max_field_ms=18,max_present_gap_ms=19),audio=sound)
        self.assertTrue(twenty(result)["passed"])
        # An expensive minute followed by a catch-up minute has the same overall speed.
        bad=deepcopy(result)
        bad["audio"]["minutes"][7]["wall_ns"]+=10**9
        bad["audio"]["minutes"][8]["wall_ns"]-=10**9
        with self.assertRaises(ValueError): twenty(bad)
        bad["minute"]["timer"]["minutes"][7]["wall_ns"]+=10**9
        bad["minute"]["timer"]["minutes"][8]["wall_ns"]-=10**9
        self.assertFalse(twenty(bad)["passed"])
        for key in ("xruns","shorts","errors","active","accepted"):
            bad=deepcopy(result)
            delta=-1 if key in ("active","accepted") else 1
            bad["audio"]["minutes"][10][key]+=delta
            with self.assertRaises(ValueError): twenty(bad)
            bad["audio"]["race"][key]+=delta
            self.assertFalse(twenty(bad)["passed"])
        for key in ("max_field_ms","max_present_gap_ms"):
            bad=deepcopy(result)
            bad["minute"][key]=100.001
            self.assertFalse(twenty(bad)["passed"])
        result["minute"]["timer"]["drift_pct"]=.101
        self.assertFalse(twenty(result)["passed"])
        result["surface"]["calls"]-=1
        with self.assertRaises(ValueError): twenty(result)
