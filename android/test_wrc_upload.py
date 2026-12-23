"""Reconcile SS1 input conservation, paired decisions and physical submissions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wrc_upload
import wrc_upload_run as upload
import wrc_wire_run as live


class UploadTests(unittest.TestCase):
    def test_ring_conservation_and_policy(self):
        first=[3,1024,1,3,1,1,2,2,5,2,0,0,1,0]
        second=[4,1100,2,3,1,0,1,2,4,1,2,1,0,1]
        def check(a,b,arm=0):
            log=f"[ss1-upload] fixed={arm} invalid=0\n"
            for f,values in enumerate((a,b),14320):
                log+=f"[ss1-ring] {f} "+" ".join(map(str,values))+"\n"
            return wrc_upload.counters(log,arm,14320,14322)
        self.assertEqual(check(first,second)[14321]["resident"],1)
        with self.assertRaises(ValueError): check(first,second,1)
        for i,v in ((1,900),(2,3),(3,4),(4,0),(5,2),(6,2),(7,0),(8,0),(9,2),
                    (10,1),(11,2),(12,2),(13,2)):
            other=second.copy()
            other[i]=v
            with self.subTest(index=i),self.assertRaises(ValueError): check(first,other)

    def test_matched_sources_with_different_physical_submissions(self):
        seen={}
        matrix=dict.fromkeys(upload.SEMANTIC,30)
        ring={14460:dict(requests=120,bytes=75000,submits=250)}
        fixed={14460:dict(ring[14460],submits=4)}
        def record(policy,batches,journal,**changes):
            m=dict(matrix=dict(matrix,batches=batches,**changes),scene=dict(mode=4,used=batches))
            upload.compare_work(seen,("race",14460),policy,m,journal)
        record(0,200,ring)
        record(1,50,fixed)
        with self.assertRaises(ValueError): record(1,51,fixed)
        with self.assertRaises(ValueError): record(1,50,ring)
        for key in ("bytes","requests"):
            with self.assertRaises(ValueError): record(1,50,{14460:dict(fixed[14460],**{key:5})})
        for key in upload.SEMANTIC:
            with self.subTest(key=key),self.assertRaises(ValueError): record(1,50,fixed,**{key:29})

    def test_speed_tier_is_separate_from_stage_threshold(self):
        def run(control,gain,delay=0):
            rows=[]
            for policy in upload.PAIRS:
                metrics=dict.fromkeys(live.METRICS,control)
                metrics["wall_ms"]=control/(1+gain*policy)
                metrics["poll_to_next_buffer_p95_ms"]+=delay*policy
                rows.append(dict(policy=policy,metrics=metrics))
            return upload.verdict(rows,True)
        self.assertTrue(run(21,.01)["timing_pass"])
        self.assertFalse(run(21,.01)["passes_5pct"])
        self.assertFalse(run(40,.02)["timing_pass"])
        self.assertTrue(run(40,.06)["passes_5pct"])
        self.assertFalse(run(40,.06,1)["timing_pass"])
        self.assertFalse(run(40,.06,1)["passes_5pct"])
        for views,n in (([],48),([14800,14801],72)):
            self.assertEqual(len(list(upload.plan([14300,14460,*views],False))),n)

    def test_every_submit_block_must_match_the_journal(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            rows={}
            polls=[]
            images=[]
            for f in range(14300,14501):
                t=(f-14299)*40_000_000
                rows[f]=[f,t,t+1,t+3,0,0,0,0,0,0,t+2]
                images.append(str(t+4))
                if f<14500: polls.append(f"{f} {t+1} ff")
            (p/"rig-images.txt").write_text("\n".join(images))
            (p/"rig-polls.txt").write_text("\n".join(polls))
            prefix="12-21 10:00:00.000 55 56 I PS2Pilot: "
            log=prefix+"gpu_tick_ns=52.0833321\n"
            for f,passes in ((14400,400),(14500,2063)):
                log+=prefix+f"timing field={f} fast=0 wall_ms=40 main_cpu_ms=19 process_cpu_ms=28 other_cpu_ms=9 p95_ms=41 max_ms=44 vu1i_delta=0\n"
                log+=prefix+f"render field={f} render_cpu_ms=8 timestamps=1 samples=33 gpu_sample_ms=11 passes={passes}\n"
            (p/"timing.log").write_text(log)
            self.assertEqual(live.timing(p,rows,14600,submit_blocks=[400,2063])[1],[400,2063])
            for blocks in (None,[2063,400],[401,2062],[400]):
                with self.assertRaises(ValueError): live.timing(p,rows,14600,submit_blocks=blocks)
