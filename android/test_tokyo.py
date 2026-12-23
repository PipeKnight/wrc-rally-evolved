"""Replay synthetic Android receipts through the same parser as the phone series."""
import base64
import contextlib
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from ordered_series import CONTROLS
from pilot_manifest import observed
import tokyo_device
import tokyo_series


class TokyoRecords(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.core=SimpleNamespace(game="txrz",metadata=dict(boot="SELECT",entry=0x100008,identity={"program":"GAME"}))
        self.plan=dict(start=500,moving=[500,1100],limit=1200,hz=50,rtc=1700000000,
                       steps=[[400,800,16384]],axis=[[501,1,2,91],[1099,1,2,164]],shots=[])
        self.build=dict(apk="apk",inputs={"staged_archives_sha256":{
            "arm64-v8a-txrz/libps2game.a":"ee","arm64-v8a-txrz-vu.a":"vu"}},
            tokyo_vu=dict(archive="vu",vectors={"vu1":97,"vu0":0}))
        for module,func in [(tokyo_device,"pilot"),(tokyo_device,"moving_route"),(tokyo_series,"moving_route")]:
            self.enterContext(patch.object(module,func,return_value=self.plan))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_pixel_probe_retry_needs_proof_that_instrumentation_never_started(self):
        from tokyo_trace import launch_files
        sha="c"*64
        archive=self.root/"private-controls"/sha[:12]
        archive.mkdir(parents=True)
        run=self.root/"run-20261221-175113"
        run.mkdir()
        power=dict(policy3_max_khz="2592000",policy7_max_khz="2227200",battery_deci_c="374",thermal="3",low_power="0")
        m=dict(game="txrd2",apk=sha,tokyo_folded=sha,before=power)
        manifest=run/"run.json"
        manifest.write_text(json.dumps(m))
        log,sensor=launch_files(archive)
        sensor.write_text("2592000 2227200 374\n"*3)
        text=(f"txrd2 {sha} {run.name}\nTraceback (most recent call last):\n"
              'check_operating_range(dict(manifest,after=manifest["before"]))\n'
              "ValueError: TOCA operating range changed after conditioning\n")
        log.write_text(text)
        self.assertEqual(launch_files(archive)[0].name,"pixel-device-2.log")
        for change in (dict(after=power),dict(before=dict(power,thermal="0")),dict(apk="d"*64)):
            manifest.write_text(json.dumps(dict(m,**change)))
            with self.assertRaises(ValueError): launch_files(archive)
        manifest.write_text(json.dumps(m))
        (run/"result.txt").write_text("INSTRUMENTATION_CODE: 0")
        with self.assertRaises(ValueError): launch_files(archive)
        log.write_text("complete\n")
        self.assertEqual(launch_files(archive),(log,sensor))

    def trial(self,index):
        clean=tokyo_series.PHASES[index]=="clean"
        folder=self.root/str(index)
        folder.mkdir()
        flags=dict(limit=1200,pad="400,800,16384",record=0,raster=0,worker=1,trace=0,tile=0,strips=-1,
                   point=0,quad=0,native32=1,geometry=0,submit=0,waits=int(not clean),fastUntil=200,rig=1,
                   dtm=0,drive=0,clean=1,sample=0,bench=0,rigState=0)
        command=["shell","am","instrument","-w"]
        for k,v in flags.items(): command.extend(["-e",k,str(v)])
        command.append("org.pipeknight.txrz.pilot/org.pipeknight.mobile.Probe")
        runtime=["[tokyo] boot=SELECT program=GAME pal=1 rtc=1700000000 buttons=1 axes=2 ee=ee vu=vu",
                 "[vu] compiled in: 97 VU1 programs, 0 VU0 programs",
                 "[gpu] Adreno (Driver Build: test) on Vulkan","[gpu] native-scale 32-bit color"]
        main="12-21 01:00:00.000 101 111 I PS2Pilot: "
        render=main.replace(" 111 "," 112 ")
        lines=[main+x for x in ("GAME boot 00100008","gpu_tick_ns=52.0833321",
                "renderer Vulkan requested Vulkan","Android surface 640x480 direct=1","Vulkan render worker online")]
        fields,polls,images=[],[],[]
        for f in range(1,1201):
            stamp=(index*2000+f)*25000000
            fields.append(f"{f} {stamp} {stamp+2} {stamp+7} {f*5898240} {3*f} 0 0 0 0 {stamp+4}")
            images.append(str(stamp+9))
            if 400<=f<1200:
                lx={501:91,1099:164}.get(f,128)
                polls.append(f"{f} {stamp+1} ff795affbf8080{lx:02x}80000000000000ff0000000000")
            if f%100: continue
            lines.append(main+f"timing field={f} fast={int(f<200)} wall_ms=25 p95_ms=25 max_ms=25 "
                         "process_cpu_ms=17 main_cpu_ms=10 other_cpu_ms=7 vu1i_delta=0")
            if f>=200:
                lines.append(render+f"render field={f} render_cpu_ms=6 timestamps=1 gpu_sample_ms=20 samples=33 passes=100")
            runtime.append(f"[tokyo-interp] f={f} ee=0 vu0=0 vu1=0")
            if not clean:
                runtime.append(f"[wait-stats] f{f} 100 refreshes, 25 ms/frame; emulation thread waits "
                               "8 ms/frame (present 4 in 1 waits, download 1 in 2, queue ring-full 3)")
        lines.append(main+"halt frame limit reached")
        result=["INSTRUMENTATION_CODE: 0","INSTRUMENTATION_RESULT: result=frame limit reached",
                "INSTRUMENTATION_RESULT: presented=1200","INSTRUMENTATION_RESULT: pid=101"]
        for name,rows in [("runtime-waits.txt",runtime),("timing.log",lines),("rig-images.txt",images),
                          ("rig-fields.txt",fields),("rig-polls.txt",polls),("result.txt",result)]:
            (folder/name).write_text("\n".join(rows)+"\n")
        device=dict.fromkeys(CONTROLS,"same")
        meta=dict(**self.build,route=self.plan,command=command,tokyo_moving=True,core=self.core.metadata,
                  game="txrz",variant="tokyo",surface="ImageReader",audio=False,scale=1,before=device,after=device,
                  observed=observed("\n".join(lines),"\n".join(runtime)),
                  route_id=hashlib.sha256(json.dumps(self.plan,sort_keys=True,separators=(",",":")).encode()).hexdigest())
        (folder/"run.json").write_text(json.dumps(meta))
        return folder

    def check(self,path,index,original=None,last=0):
        return tokyo_series.examine(self.core,None,self.build,path,index,original,last)

    def test_binary_dvd_read_is_complete_and_separate_from_diagnostics(self):
        args=SimpleNamespace(adb="adb",port="5038")
        raw=b"\r\n\n\r"+(bytes(range(256))*16)[4:]
        wrapped=base64.encodebytes(raw)
        windows=wrapped.replace(b"\n",b"\r\n")
        for status,data in ((0,wrapped),(0,windows),(0,base64.b64encode(raw[:-1])),
                            (0,wrapped+b"err!"),(1,windows),(0,raw.replace(b"\n",b"\r\n"))):
            result=SimpleNamespace(returncode=status,stdout=data,stderr=b"2+0 records out\n")
            with self.subTest(status=status,size=len(data)),patch.object(tokyo_device.subprocess,"run",return_value=result):
                if not status and data in (wrapped,windows):
                    self.assertEqual(tokyo_device.sectors(args,"/test/Disc.iso",499145,2),raw)
                else:
                    with self.assertRaises(ValueError): tokyo_device.sectors(args,"/test/Disc.iso",499145,2)

    def test_paced_coverage_and_integrity(self):
        path=self.trial(2)
        _,r,_=self.check(path,2)
        self.assertEqual((r["polls"],r["nonneutral"],r["stick"]),(600,2,[91,164]))
        self.assertEqual((r["missing_fast_render"],r["guest_speed_pct"],r["gap_ms"]),([100],80,5))
        for name,old,new in [
                ("timing.log","render field=200 ","render field=100 "),
                ("timing.log","render field=800 ","render field=700 "),
                ("timing.log","timestamps=1 gpu_sample_ms=20","timestamps=1 gpu_sample_ms=0"),
                ("timing.log","fast=0 wall_ms=25","fast=0 wall_ms=26"),
                ("timing.log","101 112","101 111"),
                ("result.txt","pid=101","pid=102"),
                ("run.json",'"fastUntil", "200"','"fastUntil", "201"'),
                ("runtime-waits.txt","f=800 ee=0","f=800 ee=1"),
                ("runtime-waits.txt","f=1100 ee=0","f=1100 ee=oops"),
                ("rig-polls.txt","805b80","808080"),
                ("rig-polls.txt","0000ff0000000000","0000010000000000")]:
            with self.subTest(name=name,old=old):
                file=path/name
                saved=file.read_text()
                self.assertIn(old,saved)
                file.write_text(saved.replace(old,new))
                with self.assertRaises(ValueError): self.check(path,2)
                file.write_text(saved)

    def test_complete_counter_inside_worker_report(self):
        path=self.trial(2)
        file=path/"runtime-waits.txt"
        counter="[tokyo-interp] f=100 ee=0 vu0=0 vu1=0"
        prefix="[wgpu-time] 100 vblanks: 2.91 ms a vblank, create encoder 0.002 ms (1.0),"
        text=file.read_text().replace(counter,prefix+counter+"\n begin compute pass 0.001 ms (1.0),")
        file.write_text(text)
        self.assertEqual(self.check(path,2)[1]["cumulative"],[0,0,0])
        for bad in (prefix+counter+"x",prefix+counter+counter,prefix+counter+"\n"+counter,
                    "[other] "+counter,prefix+counter[:-1],prefix+counter.replace("ee=0","ee=1")):
            file.write_text(text.replace(prefix+counter,bad))
            with self.subTest(bad=bad),self.assertRaises(ValueError): self.check(path,2)

    def test_different_prefixes_and_reused_process(self):
        ref=self.trial(2)
        _,_,last=self.check(ref,2)
        with self.assertRaisesRegex(ValueError,"overlapping"): self.check(ref,2,ref,last)
        path=self.trial(3)
        self.check(path,3,ref,last)
        for name,old,new in [("rig-polls.txt","ff795a","ff735a"),("rig-fields.txt","5898240 ","5898241 ")]:
            file=path/name
            saved=file.read_text()
            file.write_text(saved.replace(old,new,1))
            with self.assertRaisesRegex(ValueError,"clock or SIO2 prefix"): self.check(path,3,ref,last)
            file.write_text(saved)

    def test_generic_race_needs_independent_render_work(self):
        path=self.trial(2)
        fields=path/"rig-fields.txt"
        def fixed(line):
            parts=line.split()
            parts[5]="2"
            return " ".join(parts)
        fields.write_text("".join(fixed(s)+"\n" for s in fields.read_text().splitlines()))
        with self.assertRaisesRegex(ValueError,"no MOBILE32"): tokyo_device.rig_records(path)
        with self.assertRaisesRegex(ValueError,"generic Tokyo"): self.check(path,2)
        stats=path/"runtime-waits.txt"
        stats.write_text(stats.read_text()+"[mobile32] field=3 batches=1 z=49\n")
        log=path/"timing.log"
        shapes="".join(f"12-21 01:00:00.000 101 111 I PS2Pilot: frame {f} shapes {f*3}\n"
                       for f in range(500,1101,100))
        lines=log.read_text().replace("12-21 01:00:00.000 101 111 I PS2Pilot: halt",shapes+
                                      "12-21 01:00:00.000 101 111 I PS2Pilot: halt")
        log.write_text(lines)
        _,r,_=self.check(path,2)
        self.assertEqual((r["mobile_batches"],r["generic_window"]["mobile_at_start"]),(0,2))
        for altered in (lines.replace("frame 600","frame 700"),lines.replace("shapes 1800","shapes 1500")):
            log.write_text(altered)
            with self.assertRaisesRegex(ValueError,"generic Tokyo"): self.check(path,2)
        log.write_text(lines)
        fields.write_text(fields.read_text().replace(" 2 0 0 0 0 "," 3 0 0 0 0 ",201))
        with self.assertRaisesRegex(ValueError,"reset"): self.check(path,2)

    def test_all_generic_route_requires_a_matching_renderer_and_display_count(self):
        path=self.trial(2)
        fields=path/"rig-fields.txt"
        lines=[s.split() for s in fields.read_text().splitlines()]
        for row in lines: row[5]="0"
        fields.write_text("".join(" ".join(row)+"\n" for row in lines))
        log=path/"timing.log"
        shapes="".join(f"12-21 01:00:00.000 101 111 I PS2Pilot: frame {f} shapes {f*3}\n"
                       for f in range(500,1101,100))
        log.write_text(log.read_text().replace("12-21 01:00:00.000 101 111 I PS2Pilot: halt",shapes+
                                               "12-21 01:00:00.000 101 111 I PS2Pilot: halt"))
        stats=path/"runtime-waits.txt"
        text=stats.read_text().replace("32-bit color\n","32-bit color with Z24/Z32\n")
        text+=("[gpu] 1300 submits, dispatches: upload 600 copy_read 0 copy_write 0 load_clut 72 "
               "display 1200 raster 1900 resolve 0 snapshot 15 decode 800\n"
               "[gs] 3611 primitives drawn, register writes: 00:170\n")
        stats.write_text(text)
        _,r,_=self.check(path,2)
        self.assertEqual(r["generic_window"]["route"]["dispatches"]["raster"],1900)
        for old,new in (("display 1200","display 1199"),("raster 1900","raster 0"),
                        ("3611 primitives","3299 primitives"),("decode 800","decode 0"),
                        ("upload 600","upload 0"),("1300 submits","30 submits"),
                        (" with Z24/Z32",""),("snapshot 15","raster 15"),("snapshot 15","snapshot -1")):
            stats.write_text(text.replace(old,new))
            with self.subTest(old=old),self.assertRaises(ValueError): self.check(path,2)
        stats.write_text(text+"[mobile32] malformed\n")
        with self.assertRaises(ValueError): self.check(path,2)

    def test_six_timing_processes(self):
        moving=[self.check(self.trial(i),i)[:2] for i in range(2,8)]
        trials=[deepcopy(moving[0]),deepcopy(moving[0]),*moving]
        summary=tokyo_series.summarize(trials)
        self.assertEqual(summary["passes"],[100]*6)
        self.assertEqual(summary["waits"]["fields"],600)
        self.assertEqual(summary["timing"]["sampled_passes"],198)
        for correction in ("counts","phase","interpreter","power"):
            bad=deepcopy(trials)
            meta,run=bad[-1]
            if correction=="counts": run["blocks"][1]["compute_passes"]+=1
            if correction=="phase": run["clean"]=False
            if correction=="interpreter": run["cumulative"][0]=1
            if correction=="power": meta["after"]["wakefulness"]="changed"
            with self.assertRaises(ValueError): tokyo_series.summarize(bad)

    def test_joined_counters_exclude_partial_or_early_reports(self):
        body=["[gpu] 20 submits, dispatches: raster 7 display 3",
              "[gpu] mipmaps: 0 setups","[gs] 42 primitives drawn, register writes: 01:42",
              *[f"[gif] path {i} tags: packed 1" for i in (1,2,3)],
              "[vif0]","[vif1] 8 programs started on VU1"]
        stop="[ee] stopped after 100 frames, 500 cycles: frame limit reached"
        begin,end="[tokyo-joined] begin","[tokyo-joined] end"
        def verify(rows): return tokyo_device.joined_work("\n".join(rows),3)
        work=verify([stop,begin,*body,end])
        self.assertEqual(work["dispatches"],{"raster":7})
        self.assertEqual(work["vif"],body[-2:])
        for rows in ([begin,*body,end,stop],[stop,*body,begin,end],[stop,begin,*body[:-1],end,body[-1]],
                     [stop,begin,*body,end,body[-1]],[stop,begin,*body,end,body[0]],
                     [stop,begin,body[0].replace("display 3","display 2"),*body[1:],end],
                     [stop,begin,*body[:5],body[4],*body[6:],end]):
            with self.assertRaises(ValueError): verify(rows)

    def series_fixture(self):
        self.core.output=self.root.resolve()
        folder=self.root/"tokyo-20261221-090000"
        folder.mkdir()
        paths=["pc-20261221-082737","pc-20261221-083011"]
        refs=dict(runner="runner",cycles=1200*5898240,shots={})
        reference=dict(**refs,desktop=paths,route=self.plan)
        self.enterContext(patch.object(tokyo_series,"selection",return_value=(self.core,self.plan,None)))
        self.enterContext(patch.object(tokyo_series,"package",return_value=self.build))
        self.enterContext(patch.object(tokyo_series,"pair",return_value=reference))
        self.enterContext(patch("tokyo_audit.compare_images"))
        self.enterContext(patch.object(tokyo_series,"compare_pngs"))
        state=dict(game=self.core.game,apk=self.build["apk"],desktop=paths,desktop_control=refs,
                   phases=list(tokyo_series.PHASES),runs=[])
        for i in range(8):
            name=f"run-20261221-09{i:02}00"
            path=self.trial(i).rename(self.root/name)
            if i<2:
                file=path/"run.json"
                m=json.loads(file.read_text())
                m["tokyo_moving"]=False
                cmd=m["command"]
                cmd[cmd.index("clean")+1]="0"
                file.write_text(json.dumps(m))
            state["runs"].append(name)
        raw=folder/"series.json"
        raw.write_text(json.dumps(state))
        return folder,state,reference

    def test_reuse_one_cold_and_recheck_all_fresh_preflights(self):
        folder,state,_=self.series_fixture()
        original=self.root/"tokyo-20261221-085900"
        original.mkdir()
        source=original/"series.json"
        prior=dict(state,runs=state["runs"][:1])
        source.write_text(json.dumps(prior))
        for name in state["runs"]:
            f=self.root/name/"run.json"
            meta=json.loads(f.read_text())
            for phase in ("before","after"):
                meta[phase].update(battery_deci_c="375",thermal="0",low_power="0",
                                   policy3_max_khz="2592000",policy7_max_khz="2227200")
            f.write_text(json.dumps(meta))
        samples=[]
        for i,phase in enumerate(tokyo_series.PHASES[1:],1):
            file=folder/f"{i}-{phase}.condition"
            file.write_text(f"2592000 2227200 {360+i} 0\n"*3)
            samples.append(tokyo_series.file_hash(file))
        digest=tokyo_series.file_hash(source)
        state.update(first_cold=original.name,source_sha256=digest,rgb_policy=tokyo_series.POLICY,
                     condition=dict(tokyo_series.condition_policy(),samples=samples))
        def audit(**changes):
            (folder/"series.json").write_text(json.dumps(dict(state,**changes)))
            tokyo_series.main(["txrz","--audit",str(folder),"--stage",str(self.root)])
        audit()
        receipt=(folder/"audit.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"changed first cold"): audit(source_sha256="0"*64)
        source.write_text(json.dumps(dict(prior,runs=state["runs"][:2])))
        with self.assertRaisesRegex(ValueError,"exactly one"): audit(source_sha256=tokyo_series.file_hash(source))
        source.write_text(json.dumps(prior))
        with self.assertRaises(ValueError): audit(condition=dict(state["condition"],samples=samples[:-1]))
        for p in (original/"0-cold.condition",folder/"0-cold.condition",folder/"8-clean.condition"):
            p.write_text("2592000 2227200 360\n"*3)
            with self.assertRaises(ValueError): audit()
            p.unlink()
        sensor=folder/"1-cold.condition"
        sensor.unlink()
        with self.assertRaises(ValueError): audit()
        sensor.write_text("2592000 2227200 364\n"*3)
        with self.assertRaisesRegex(ValueError,"changed Tokyo conditioning"): audit()
        self.assertEqual((folder/"audit.json").read_bytes(),receipt)

    def test_repeat_series_audit(self):
        folder,state,reference=self.series_fixture()
        raw=folder/"series.json"
        audit=folder/"audit.json"
        def replay():
            tokyo_series.main(["txrz","--audit",str(folder),"--stage",str(self.root)])
        replay()
        first=audit.read_bytes()
        self.assertEqual(json.loads(first)["result"]["guest_speed_pct"],80)
        audit.write_bytes(first+b"\n")
        replay()
        self.assertEqual(audit.read_bytes(),first+b"\n")
        bad=deepcopy(state)
        bad["runs"][4]=bad["runs"][3]
        raw.write_text(json.dumps(bad))
        with self.assertRaisesRegex(ValueError,"Unmatched build"): replay()
        raw.write_text(json.dumps(state))
        with patch.dict(reference,cycles=reference["cycles"]+1):
            with self.assertRaisesRegex(ValueError,"Unmatched build"): replay()
        forged=json.loads(first)
        forged["result"]["guest_speed_pct"]=100
        audit.write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError,"differs from raw"): replay()
        self.assertEqual(json.loads(audit.read_text()),forged)
