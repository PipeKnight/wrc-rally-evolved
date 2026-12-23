"""Use the four policy readings only at the two measured endpoints."""
import unittest

from toca_policy import LOW,HIGH,slices,window


class Policy(unittest.TestCase):
    def test_partial_and_mixed(self):
        cpu={f:[0,f*15,4,HIGH if not f%8 else -1,0,0,f*10,3,HIGH if not f%8 else -1,0]
             for f in range(4,29)}
        clocks={f:[0,20*f] for f in cpu}
        audio={f:int(f>=16)+int(f>=28) for f in cpu}
        latency={f:dict(parts=dict(prior_call=int(f==16))) for f in cpu}
        cpu[24][8]=LOW
        rows=slices(4,28,cpu,clocks,audio,latency)
        self.assertEqual([(r["first"],r["end"],r["khz"],r["xruns"],r["pending"]) for r in rows],
                         [(4,8,None,0,0),(8,16,HIGH,1,0),(16,24,None,0,1),(24,28,None,1,0)])
        cpu[10][2]=7
        with self.assertRaises(ValueError): slices(4,28,cpu,clocks,audio,latency)

    def test_match_by_field_not_by_profile(self):
        def profile(a,b,c):
            return dict(slices=[dict(first=i*8,end=(i+1)*8,khz=f,main_ns=x*8000000,render_ns=8000000,
                                     wall_ns=x*8000000,pending=0,xruns=0) for i,(f,x) in enumerate((a,b,c))])
        rows=[profile((LOW,35),(LOW,30),(HIGH,18)),profile((LOW,25),(HIGH,20),(LOW,27)),
              profile((LOW,25),(HIGH,22),(LOW,23))]
        data=window(rows,50,0,24)
        self.assertEqual(data["summary"]["main"]["high_ms"],19.5)
        self.assertEqual(data["summary"]["main"]["low_ms"],27.5)
        self.assertEqual(data["high"]["main_over"],1)
        self.assertEqual([x["first"] for x in window(rows,50,1,23)["matched"]],[8])
        rows[0]["slices"][1]["first"]=9
        with self.assertRaises(ValueError): window(rows,50,0,24)
