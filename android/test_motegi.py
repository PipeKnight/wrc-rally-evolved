"""Exercise the private activity handshake and Motegi measurement boundaries."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import motegi_device as device
import motegi_audit as audit
import motegi_geometry as geometry
from motegi_backlog import backlog
from audio_budget import drought


class Motegi(unittest.TestCase):
    def test_setup_exclusions_are_not_lost_kicks(self):
        header=(6500,1,128,2)
        post=(42,0,0,0,0,0,*header,0,0)
        take=(42,1,2,3,7,5,1,64)
        packet=(14,4,3,7,5,1,64)
        geometry.check_packet(1,header,post,take,packet)
        for i in range(len(packet)):
            changed=packet[:i]+(packet[i]+1,)+packet[i+1:]
            with self.assertRaises(ValueError): geometry.check_packet(1,header,post,take,changed)
        for wrong in (None,(41,*take[1:]),(*take[:4],14,*take[5:])):
            with self.assertRaises(ValueError): geometry.check_packet(1,header,post,wrong,packet)
        counts=dict(packets=1,kicks=14,flat=4,clipped=3,prims=7,textured=5,images=1,image_bytes=64)
        raw=dict(measured_primitives=14,measured_bytes={2:128})
        total=dict(passes=100,path1=0,path2=128,path3=0,packets=1,prims=7,textured=5,images=1,image_bytes=64)
        timeline=dict(first=6500,last=6600,total=total)
        geometry.check_totals(counts,raw,timeline)
        for change in (dict(prims=14),dict(path1=128,path2=0),dict(image_bytes=65)):
            with self.assertRaises(ValueError):
                geometry.check_totals(counts,raw,dict(timeline,total=dict(total,**change)))
        with self.assertRaises(ValueError):
            geometry.check_totals(counts,dict(raw,measured_primitives=7),timeline)

    def test_guest_clock_drought(self):
        # 6 PAL fields, real-time mean but a 20 ms local shortage. The
        # earlier spare 20 ms must not hide this interval.
        times=[x*1000000 for x in (0,10,20,50,80,100,120)]
        self.assertEqual(drought(times,100,50),dict(first=102,end=104,ms=20,frames_ceil=960))
        self.assertEqual(drought([x*2 for x in times],100,50,0),drought(times,100,50))
        self.assertEqual(drought(times,100,50,50)["ms"],0)
        self.assertEqual(drought([0,16666667,33333333,50000000],0,60)["frames_ceil"],1)
        with self.assertRaises(ValueError): drought([1,1],0,60)

    def test_inflight_at_submit_and_fence(self):
        rows=[SimpleNamespace(t0=i*100,t3=(i+1)*100,submitted=t) for i,t in enumerate((5,30,100,290))]
        rows[-1].fence=350
        rows[-1].finished=470
        result=backlog(rows,1,(-2,3))
        self.assertEqual(result["max_pending"],(2,3))
        self.assertEqual(result["final_pending"],(2,2))
        self.assertEqual(result["pending_at_fence"],(1,1))
        self.assertEqual(result["until_last_blit_ms"],[47e-6,54e-6])
        self.assertEqual(result["after_last_blit_ms"],[66e-6,73e-6])
        with self.assertRaises(ValueError): backlog(rows,1,(4,3))

    def test_preflight_stops_at_first_stable_ceiling(self):
        idle="2592000 2227200\n"
        boost="2592000 2342400\n"
        device.check_preflight(idle*2+boost+idle*3)
        for text in (boost*21,idle*2,idle*3+boost,idle*4,boost*19+idle*3,"unknown\n"+idle*3):
            with self.subTest(text=text),self.assertRaises(ValueError): device.check_preflight(text)

    def test_foreground(self):
        device.foreground(lambda *_:"  showing=false\nmIsShowing=false")
        for reply in ("","showing=true","showing=false\nmIsShowing=true","mIsShowing=false\nshowing=?"):
            with self.assertRaises(RuntimeError):
                    device.foreground(lambda *_:reply)

    def test_held_snapshots_require_two_samples_and_unlocked_keyguard(self):
        block="\n".join(f"{key}=1" for key in ("model","android","build","low_power","wakefulness","battery_deci_c",
                                               "policy3_max_khz","policy7_max_khz"))
        raw=f"{block}\nthermal=0\n---pilot-split---\nshowing=false\n---pilot-split---\n{block}\nthermal=3"
        def capture(text):
            def adb(kind,script,timeout):
                self.assertEqual(kind,"shell")
                self.assertEqual(script.count("dumpsys thermalservice"),2)
                return text
            return device.held_snapshots(adb)
        self.assertEqual([s["thermal"] for s in capture(raw)],["0","3"])
        for bad in (raw[:-1],raw.replace("thermal=0",""),raw.replace("false","true"),raw.replace("split","x",1)):
            with self.assertRaises((RuntimeError,ValueError)): capture(bad)

    def test_surface_alias_batch_keeps_empty_histories_separate(self):
        row="RequestedLayerState{SurfaceView["+device.LAYER+"](BLAST)#7197 parentId=7196}"
        names=device.aliases(row)
        def response(text):
            def adb(kind,script):
                if "--list" in script: return row
                self.assertEqual(script.count("--latency"),3)
                return text
            return device.latency(adb,challenge=True)
        body="\n---pilot-layer---\n8333333\n11 12 13\n---pilot-layer---\n8333333"
        self.assertEqual(response(body),{names[0]:[],names[1]:["8333333","11 12 13"],names[2]:["8333333"]})
        with self.assertRaises(ValueError): response("8333333")

    def test_timed_layer_requires_one_consistent_wrapper(self):
        component=device.LAYER.replace(".rre.",".toca2.")
        row=f"RequestedLayerState{{SurfaceView[{component}](BLAST)#7197 parentId=7196}}"
        wrapper,numbered,plain=device.aliases(row)
        history=f"LAYER {wrapper}\nLAYER {numbered}\n8333333\n11 12 13\nLAYER {plain}\n8333333\n"
        def capture(text):
            return device.timed_latency(lambda *a,**kw:text,component)
        self.assertEqual(capture(history),{row:[],numbered:["8333333","11 12 13"],plain:["8333333"]})
        for bad in ("",history+history,history.replace("7197","9001",1),history.replace("toca2","toca3"),
                    history.split("LAYER "+plain+"\n")[0],history+history.replace("7197","12")):
            self.assertEqual(capture(bad),{})
        with self.assertRaises(ValueError): capture("8333333\n"+history)
        with self.assertRaises(ValueError): device.timed_latency(None,component+";")

    def test_explicit_activity(self):
        self.activity(False)
        self.activity(True)

    def activity(self,held):
        token=device.launch_id()
        args=SimpleNamespace(adb="adb",port="5038",motegi=1,flight=2,motegi_detail=False,motegi_background=False)
        lines=[(99,"Motegi waiting "+"f"*23+"g"),(51,"Motegi waiting "+token),
               (51,"Motegi created"),(51,"Motegi surface 640x480 true"),(51,"Motegi focus true"),
               (51,"Motegi ready 1 2 foreground"),(99,"render field=6100 other"),
               (51,"render field=6100 cpu"),(51,"Motegi drained"+(" "+token if held else ""))]
        log=io.StringIO("".join(f"12-21 10:00:00.000 {pid} 55 I PS2Pilot: {text}\n" for pid,text in lines))
        launches=[]
        releases=[]
        manifest={"motegi":{}}
        def adb(*cmd,**kwargs):
            if cmd[:3]==("shell","am","start"):
                launches.append(cmd)
                return "Starting"
            if cmd[:3]==("shell","am","broadcast"):
                releases.append((cmd,manifest["after"]))
                return "Broadcast completed: result=0"
            if cmd[0]=="instrument": return "INSTRUMENTATION_CODE: 0"
            return "showing=false"
        with TemporaryDirectory() as tmp,patch.object(device.subprocess,"Popen") as process, \
             patch.object(device.pilot_manifest,"device",return_value={"wakefulness":"Awake"}):
            process.return_value.stdout=log
            path=Path(tmp)
            _,timing=device.measure(adb,args,["instrument","motegiLaunch",token],path,manifest)
            data=json.loads((path/"motegi-display.json").read_text())
            self.assertEqual(launches,[("shell","am","start","-n",device.LAYER,"--es","motegiLaunch",token)])
            self.assertEqual((data["requested_pid"],data["pid"],data["errors"]),(51,51,[]))
            self.assertEqual(set(data["snapshots"]),{"before","after"})
            self.assertEqual(len(data["activity"]),3)
            self.assertNotIn("other",timing)
            self.assertEqual(len(releases),int(held))
            if held:
                cmd,snapshot=releases[0]
                self.assertEqual(cmd[-3:],("--es","motegiRelease",token))
                self.assertEqual(data["release"],dict(token=token,after=snapshot))

    def test_audio(self):
        a=audit.Audio(2,960,960,0,0,100,960,500,40,4,0,500,1000,2000,3000)
        b=audit.Audio(4,1920,1920,0,0,210,1920,1460,41,4,0,1460,20001000,20002000,20003000)
        valid=audit.audio(3,[a,b])
        self.assertEqual(valid["timestamp_frames_per_s"],48000)
        self.assertEqual(valid["xruns"],1)
        for key,value in dict(position=500,timestamp=1000,state=2,written=2020,accepted=1930,
                              played=0,after=1,errors=4).items():
            with self.assertRaises(ValueError):
                audit.audio(3,[a,b._replace(**{key:value})])
        self.assertNotIn("timestamp_frames",audit.audio(3,[a,b._replace(status=-1)]))
        with self.assertRaises(ValueError): audit.audio(2,[a,b])

    def test_histories(self):
        layer="SurfaceView "+device.LAYER+" BLAST"
        frames={f:SimpleNamespace(present=f*1000,returned=f*1000+100) for f in audit.PICTURES}
        polls={f-1:f*1000-300 for f in frames}
        def history(f):
            return ["16666667"]+[f"{i*1000+10} {i*1000+700} {i*1000+500}" for i in range(f-119,f+1)]
        marks=[[f,{layer:history(f)}] for f in [*range(6200,7001,100),7001]]
        result=audit.display(marks,frames,polls)
        self.assertTrue(result["verified"])
        self.assertEqual(result["displayed"],700)
        marks[-1][1][layer]=history(7300)
        self.assertFalse(audit.display(marks,frames,polls)["verified"])
        self.assertFalse(audit.display(marks[:-1],frames,polls)["verified"])
        self.assertEqual(len(list(audit.sequence())),52)
        self.assertEqual(len(list(audit.sequence(True))),26)
        self.assertTrue(all(mode<2 for _,mode,_ in audit.sequence(True)))

    def test_android15_history_is_unique_and_complete(self):
        wrapper="RequestedLayerState{SurfaceView["+device.LAYER+"](BLAST)#7197 parentId=7196}"
        _,layer,short=device.aliases(wrapper)
        frames={f:SimpleNamespace(present=f*1000,returned=f*1000+100,handoff=1) for f in audit.PICTURES}
        polls={f-1:f*1000-300 for f in frames}
        refresh=["8333333"]
        marks=[]
        for f in [*range(6200,7001,100),7001]:
            history=refresh+[f"{i*1000+10} {i*1000+700} {i*1000+500}" for i in range(f-126,f+1)]
            marks.append([f,{wrapper:refresh,layer:history,short:refresh}])
        result=audit.display(marks,frames,polls)
        self.assertTrue(result["verified"])
        self.assertEqual((result["layer"],result["trace"]["steering_changes"]),(layer,4))
        for _,data in marks: data[short]=data[layer]
        self.assertFalse(audit.display(marks,frames,polls)["verified"])
        for _,data in marks: data[short]=refresh
        marks[2][1][layer].pop()
        self.assertFalse(audit.display(marks,frames,polls)["verified"])
