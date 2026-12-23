"""Exercise the cleanup-only workload, schedule and independent arm selection."""
from copy import deepcopy
import unittest

from sound_audit import SELECTOR
import toca_mask
import toca_normal as base
import toca_normal_device as device
import toca_split


class Cleanup(unittest.TestCase):
    def test_schedule(self):
        original="vmaddd(a,b,c);vfix(x);vflushd(x);vu::div(r,n,d);vkick(r);vefu(r);"
        updated=base.specialize(original,2)
        self.assertEqual(updated,"toca_normal::madd(a,b,c);toca_normal::clean(x);"+original.split("vfix(x);")[1])
        for n in (1,3):
            with self.assertRaises(ValueError): base.specialize(original,n)
        with self.assertRaises(ValueError): toca_mask.specialize(updated)

    def test_shadow(self):
        for key,programs in base.PROGRAMS.items():
            block={f"{k}/{pc}/0/0":[n,n+2,0] for k,(pc,_,n) in programs.items()}
            blocks=[dict(first=5100,programs=block),dict(first=5200,programs={})]
            counts=[v[0] for v in block.values()]
            kicks=sum(v[1] for v in block.values())
            def line(f,n,k=kicks,m=1,visits=counts):
                return "[normal-check] "+" ".join(map(str,[f,n,k,m,*visits]))
            start=line(5200,2)+"\n"
            self.assertEqual(base.coverage(start+line(5300,3),key,blocks)["vectors"],3)
            for bad in (line(5200,3),line(5300,2),line(5300,3,k=kicks-1),line(5300,3,m=2),
                        line(5300,3,visits=counts[::-1]),""):
                with self.assertRaises(ValueError): base.coverage(start+bad,key,blocks)

    def test_independent_serial_plan(self):
        self.assertEqual(SELECTOR["normal"],"leaf")
        for game,key in device.leaf.KEYS.items():
            results=[]
            for phase,cell,on in toca_split.PLACE_PLAN:
                marker=f"[leaf-object] {device.OBJECT[key]}\n[toca-normal] {int(on)}\n"
                lines=[f"[normal-program] {k} {n if on else 0}" for k,(_,_,n) in base.PROGRAMS[key].items()]
                raw=marker+"\n".join(lines)
                packet=device.receipt(raw,game,on)
                self.assertEqual(sum(packet["visits"].values()),(17970466 if game=="toca2" else 22419664)*on)
                results.append(dict(phase=phase,cell=cell,worker=False,normal=on,vu_packet=packet,
                    metrics={k:20. if on else 22. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
                for bad in (raw+"0",raw+"\n[normal-check] 1",raw+"\n[toca-recip] 1 0",
                            raw[1:],marker+"\n".join(lines[::-1]),raw+"\n"+lines[0]):
                    with self.assertRaises(ValueError): device.receipt(bad,game,on)
            self.assertTrue(toca_split.compare(game,results,normal=True)["improved"])
            for i in (0,1,3,7,12,16):
                bad=deepcopy(results)
                bad[i]["vu_packet"]["visits"][next(iter(base.PROGRAMS[key]))]+=1
                with self.assertRaises(ValueError): toca_split.compare(game,bad,normal=True)
            for flags in (dict(worker=True),dict(leaf=True),dict(recip=False),dict(vu_packet={})):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,[*results[:-1],dict(results[-1],**flags)],normal=True)
