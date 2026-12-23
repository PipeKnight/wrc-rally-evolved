"""Check FTOI source coverage, shadow counts and stock/candidate separation."""
import unittest

from sound_audit import SELECTOR
import toca_fixed as fixed
import toca_fixed_device as device
import toca_split


class Fixed(unittest.TestCase):
    def test_denies_unknown_operands_and_other_scales(self):
        x="vftoi(vload(r.vf[2]), 0)"
        y="vftoi(vload(r.vf[16]), 4)"
        code=f"vstore(r.vf[6], {x}); vu::div(r, a, b); vstore(r.vf[3], {y});"
        out=fixed.specialize(code,[1,1])
        self.assertIn("vu::div(r, a, b);",out)
        self.assertIn("toca_fixed::quantize<4>(vload(r.vf[16]))",out)
        for bad in (code+x,code.replace(y,x),code.replace(", 4)",", 12)"),code+"vftoi(n1, 0)"):
            with self.assertRaises(ValueError): fixed.specialize(bad,[1,1])

    def test_both_precisions_in_each_rolling_total(self):
        for key,programs in fixed.PROGRAMS.items():
            rows={f"{k}/{pc}/0/0":[n,n+2,0] for k,(pc,_,n) in programs.items()}
            blocks=[dict(first=5100,programs=rows),dict(first=5200,programs={})]
            counts=[v[0] for v in rows.values()]
            totals=" ".join(map(str,[sum(counts)+2*len(counts),1,*counts]))
            checks=f"[fixed-check] 5200 20 {totals}\n[fixed-check] 5300 33 {totals}\n"
            first="[fixed-count] 5200 13 7\n"
            end="[fixed-count] 5300 14 19"
            result=fixed.coverage(checks+first+end,key,blocks)
            self.assertEqual([(b["ftoi0"],b["ftoi4"]) for b in result["blocks"]],[(13,7),(1,12)])
            for bad in ("",end+"\n"+end,end.replace("5300","5400"),end.replace("14 19","12 21"),
                        end.replace("19","18"),end+"\n[normal-check]"):
                with self.assertRaises(ValueError): fixed.coverage(checks+first+bad,key,blocks)

    def test_same_object_and_exact_visits_in_both_arms(self):
        self.assertEqual(SELECTOR["fixed"],"leaf")
        for game,key in device.leaf.KEYS.items():
            results=[]
            for phase,cell,on in toca_split.PLACE_PLAN:
                lines=[f"[leaf-object] {device.OBJECT[key]}",f"[toca-fixed] {int(on)}"]
                lines.extend(f"[fixed-program] {k} {n if on else 0}" for k,(_,_,n) in fixed.PROGRAMS[key].items())
                raw="\n".join(lines)
                packet=device.receipt(raw,game,on)
                self.assertEqual(sum(packet["visits"].values()),(17970466 if game=="toca2" else 22419664)*on)
                results.append(dict(phase=phase,cell=cell,worker=False,fixed=on,vu_packet=packet,
                    metrics={k:20. if on else 22. for k in toca_split.METRICS},audio=dict(race=dict(xruns=0))))
                for bad in (raw+"0",raw+"\n[fixed-count] 1",raw+"\n[toca-normal] 1",raw[1:],raw+"\n"+lines[-1]):
                    with self.assertRaises(ValueError): device.receipt(bad,game,on)
            self.assertTrue(toca_split.compare(game,results,fixed=True)["improved"])
            for flags in (dict(worker=True),dict(bundle=False),dict(normal=False),dict(vu_packet={}),
                          dict(vu_packet=device.counters(game,False)),dict(fixed=1)):
                with self.assertRaises(ValueError):
                    toca_split.compare(game,[*results[:-1],dict(results[-1],**flags)],fixed=True)
            with self.assertRaises(ValueError): toca_split.compare(game,results,fixed=True,position=True)
            packet=device.counters(game,False)
            packet["visits"][next(iter(packet["visits"]))]=False
            with self.assertRaises(ValueError):
                toca_split.compare(game,[dict(results[0],vu_packet=packet),*results[1:]],fixed=True)
