"""Use unequal clock coverage to check alignment, weighting and workload conservation."""
import unittest

from toca_policy import HIGH,LOW,window
from toca_work import join,summarize


class Work(unittest.TestCase):
    def test_one_vote_per_guest_range(self):
        fields={i:{"starts":i,"vu/1":2,"path1":3} for i in range(24)}
        def row(i,m,k):
            return dict(first=i,end=i+8,main_ns=m*10**6,render_ns=80000000,wall_ns=170000000,
                        observed=[k]*4,khz=k,pending=2,xruns=3)
        a=dict(name="a",slices=[row(0,170,HIGH),row(8,160,HIGH),row(16,190,LOW)])
        b=dict(name="b",slices=[row(0,160,HIGH),row(8,210,LOW),row(16,220,LOW)])
        rows=join(fields,[a,b],50)
        report=summarize(rows,window([a,b],50,0,24),50)
        self.assertEqual([r["over"] for r in rows],[True,False])
        self.assertEqual(report["all"]["main_ns"],325000000)
        self.assertEqual(report["all"]["xruns"],6)
        self.assertEqual(report["over"]["work"]["starts"],sum(range(8)))
        self.assertEqual(report["within"]["work"]["starts"],sum(range(8,16)))
        self.assertEqual(report["all"]["work"]["vu/1"],32)
        with self.assertRaises(ValueError): summarize(rows[1:],window([a,b],50,0,24),50)
        b["slices"][0]["observed"][1]=LOW
        with self.assertRaises(ValueError): join(fields,[a,b],50)
        b["slices"][0]=row(1,150,HIGH)
        with self.assertRaises(ValueError): join(fields,[a,b],50)
