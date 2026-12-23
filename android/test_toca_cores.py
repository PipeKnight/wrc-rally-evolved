"""Match only full same-core producer intervals on an identical drive."""
import unittest

from toca_cores import HIGH,LOW,WORK,compare,samples


class Cores(unittest.TestCase):
    def test_between_boundaries(self):
        cpu={f:[0,5*f,4,HIGH,0,0,4*f,3,HIGH,0] for f in range(9)}
        row=dict(first=0,end=8,observed=[HIGH]*4,khz=HIGH,main_ns=40,render_ns=32)
        self.assertEqual(samples(cpu,row),4)
        for i in range(9):
            cpu[i][2]=3
            self.assertIsNone(samples(cpu,row))
            cpu[i][2]=4
        cpu[8][8]=LOW
        with self.assertRaises(ValueError): samples(cpu,row)

    def test_no_weight_for_repeats_or_crossings(self):
        fields={i:dict.fromkeys(WORK,i) for i in range(24)}
        def rec(i,c,t,k=HIGH):
            return dict(first=i,end=i+8,core=c,khz=k,main_ns=t*8000000,render_ns=1,wall_ns=2,
                        xruns=0,pending=0,name=str(c))
        groups=[[rec(i,3,26),rec(i,4,22),rec(i,6,20),rec(i,None,41),rec(i,6,32,LOW)] for i in (0,8,16)]
        r=compare(groups,fields,1,23,"core")
        self.assertEqual((r["pairs"],r["work"]["prims"]),(1,sum(range(8,16))))
        self.assertEqual(r["metrics"]["main_ms"]["median_delta"],4)
        groups[0][1]["first"]=1
        with self.assertRaises(ValueError): compare(groups,fields,0,24,"core")
