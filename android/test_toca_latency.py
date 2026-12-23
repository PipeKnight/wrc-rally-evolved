"""Check overlapping producer, prior surface and present stamps without a device."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from motegi_device import aliases
from pilot_manifest import file_hash
from sound_audit import surface
from toca_backlog import PENDING,history,partition
from toca_latency import JOURNALS,check_pressure,evidence,sources,split,summarize
from toca_minute import HOST
from toca_pressure import interval


class Latency(unittest.TestCase):
    def test_overlap_early_and_endpoints(self):
        # Row 1 begins before the producer stamp. The producer stamp of
        # row 2 is inside call 1; row 3's is before call 2 even starts.
        rows={i:[i,end,begin,done,*([0]*6),call] for i,(end,begin,call,done) in enumerate((
              (10,12,16,19),(30,28,34,58),(50,64,78,87),(70,90,93,97)))}
        bounded=surface("16 18 1\n34 55 1\n78 84 1\n93 96 1",rows)
        polls={0:20,1:40,2:60}
        data=split(rows,bounded,polls,0,3)
        self.assertEqual([x["delay"] for x in data.values()],[14,38,33])
        self.assertEqual([x["call_ns"] for x in data.values()],[21,6,3])
        self.assertEqual(data[0]["parts"]["render_gap"],-2)
        self.assertEqual(data[1]["parts"],dict(producer=10,prior_before=0,prior_call=5,prior_after=3,
                                               render_gap=6,prepare=14))
        self.assertEqual(data[2]["parts"],dict(producer=10,prior_before=8,prior_call=6,prior_after=3,
                                               render_gap=3,prepare=3))
        for bad in ({0:20,2:60},{**polls,1:50},{**polls,0:29},{**polls,1:29}):
            with self.assertRaises(ValueError): split(rows,bounded,bad,0,3)
        seq={i:data[0] for i in range(10,50)}
        seq.update({10:data[1],11:data[2],13:data[1],14:data[2],49:data[2]})
        w=summarize(seq,10,50)
        self.assertEqual((w["early"],w["pending"],w["longest_pending"],w["pending_start"]),(35,5,2,10))
        self.assertEqual(w["p95_ms"],33/1e6)
        self.assertEqual(w["slowest"]["delay_ns"],76)
        self.assertEqual(w["slowest"]["parts_ns"]["prior_call"],10)
        self.assertEqual(w["all"]["delay_ns"],sum(w["all"]["parts_ns"].values()))
        for pair in ((10,10),(10,49),(9,49),(11,51)):
            with self.assertRaises(ValueError): summarize(seq,*pair)

    def test_return_tail_is_not_a_pending_call(self):
        rows={i:[i,100*i+5,100*i+10,100*i+35,*([0]*6),100*i+15] for i in range(101)}
        rows[60][3]=6108
        rows[61][3]=6207
        bounded=surface("\n".join(f"{r[10]} {6106 if i==60 else r[10]+5} 1" for i,r in rows.items()),rows)
        polls={i:100*i+50 for i in range(100)}
        samples=split(rows,bounded,polls,0,100)
        block=interval(rows,bounded,0,100)
        self.assertEqual(block["previous_pending"],2)
        check_pressure(rows,bounded,samples,[block],0,100)
        for change in (dict(first=1),dict(end=99),dict(previous_pending=1),dict(previous_pending=3)):
            with self.assertRaises(ValueError): check_pressure(rows,bounded,samples,[dict(block,**change)],0,100)
        w=summarize(samples,0,100)
        cpu={f:[0,f*20,*([0]*4),f*10] for f in rows}
        sound={f:3*(f>60)+2*(f>61) for f in rows}
        data=partition(samples,rows,cpu,sound,w,50)
        self.assertEqual((data["pending"]["xruns"],data["returned"]["xruns"]),(3,2))
        self.assertEqual((data["longest"]["first"],data["longest"]["end"]),(60,61))
        self.assertEqual(data["returned"]["fields"],99)
        with self.assertRaises(ValueError): partition(samples,rows,cpu,{**sound,72:4},w,50)

    def test_profile_source_and_pressure_chain(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            for k in JOURNALS|{"run.json","minute-v1.json","rig-surface.txt","toca-sound.txt","sound-display.json"}:
                (p/k).write_text(k)
            h=lambda k:file_hash(p/k)
            meta=dict(sound=dict(surface_sha256=h("rig-surface.txt"),sha256=h("toca-sound.txt"),
                                 display_sha256=h("sound-display.json")))
            r=dict(name="run",phase="clean",minute=dict(sources={k:h(k) for k in JOURNALS}),
                   manifest=h("run.json"),surface=dict(sha256=h("rig-surface.txt")))
            t=dict(receipt=h("minute-v1.json"))
            files=sources(p,meta,r,t)
            for k in files:
                (p/k).write_text(k+"!")
                with self.assertRaises(ValueError): sources(p,meta,r,t)
                (p/k).write_text(k)
            r["minute"]["sources"].pop("timing.log")
            with self.assertRaises(ValueError): sources(p,meta,r,t)
            host=HOST["toca2"][2]
            state=dict(complete=True,game="toca2",host=host,apk="a",runs=["run"])
            (p/"series.json").write_text(json.dumps(state))
            (p/"audit-v1.json").write_text(json.dumps(dict(series=h("series.json"),results=[r])))
            pressure=dict(host=host,apk="a",audit=h("audit-v1.json"),trials=[t])
            (p/"pressure-v1.json").write_text(json.dumps(pressure))
            self.assertEqual(evidence(p)[2],[(r,t)])
            for change in (dict(host="wrong"),dict(apk="other"),dict(audit="changed"),dict(trials=[t,t])):
                (p/"pressure-v1.json").write_text(json.dumps(dict(pressure,**change)))
                with self.assertRaises(ValueError): evidence(p)

    def test_frozen_actual_and_repeated_ready_fences(self):
        wrapper="RequestedLayerState{SurfaceView[org.pipeknight.toca3.pilot/org.pipeknight.mobile.Motegi](BLAST)#11276 parentId=11275}"
        _,layer,plain=aliases(wrapper)
        rows={i:[i,0,0,i*100+80,*([0]*6),i*100] for i in range(1,328)}
        def mark(f,first):
            values=[f"{100*i+1} 20 {100*i+15}" for i in range(first,first+127)]
            return [f,{wrapper:["8333333"],plain:["8333333"],layer:["8333333",*values]}]
        marks=[mark(f,i) for f,i in ((127,1),(227,101),(327,201),(328,201))]
        marks[0][1][layer][-1]=f"12701 20 {PENDING}"
        report=history(marks,"toca3",rows,227,327)
        self.assertEqual((report["unique_requests"],report["actual_before_request"],report["fixed_actual_ns"]),(327,327,20))
        self.assertEqual((report["ready_pending_rows"],report["ready_unresolved"],report["race_requests"]),(1,0,100))
        self.assertEqual(report["overlaps"],[27,27,127])
        for line in ("20101 30 20115",f"20101 20 {PENDING}","20101 20 20116","20199 20 20200","20201 20 20215"):
            marks[-1][1][layer][1]=line
            with self.assertRaises(ValueError): history(marks,"toca3",rows,227,327)
        marks[-1]=mark(328,201)
        marks[-1][1][plain]=marks[-1][1][layer]
        with self.assertRaises(ValueError): history(marks,"toca3",rows,227,327)
