"""Verify the finite reservoir bound independently of the running queue recurrence."""
from fractions import Fraction
import math
import random
from types import SimpleNamespace
import unittest

from toca_gaps import NS,RATE,intervals,minimum,shortage,summarize


class WriteTiming(unittest.TestCase):
    def test_all_intervals(self):
        rng=random.Random(23122026)
        for _ in range(100):
            spans=[]
            t=10**14
            start=t
            for i in range(9):
                begin=t+rng.randrange(30_000_000)
                t=begin+rng.randrange(25_000_000)
                spans.append((begin,t,rng.choice((800,960))))
            capacity=rng.randint(1000,5772)
            initial=rng.randint(0,capacity)
            for gain in (0,1,16,50,100):
                # Direct constraints from each possible last full endpoint
                # to every later first/last write. No intra-span reservoir cap.
                rate=Fraction(100*RATE,(100+gain)*NS)
                worst=0
                for i,(begin,end,_) in enumerate(spans):
                    for j in range(i+1):
                        at,credit=(spans[j-1][1],capacity) if j else (start,initial)
                        for time,n in ((begin,i),(end,i+1)):
                            frames=sum(s[2] for s in spans[j:n])
                            worst=max(worst,(time-at)*rate-credit-frames)
                self.assertEqual(shortage(spans,start,initial,capacity,gain)[0],math.ceil(worst))

    def test_no_credit_before_first_write(self):
        first=SimpleNamespace(index=8700,before=0)
        result=minimum([(20_000_000,20_000_001,960)],first,480,5772)
        self.assertEqual(result["min_whole_gain_pct"],100)
        self.assertEqual(result["actual"],dict(frames_ceil=480,after=8700,edge="first"))
        empty=minimum([(1,20_000_000,960)],first,0,5772)
        self.assertIsNone(empty["min_whole_gain_pct"])
        self.assertEqual(empty["actual"]["frames_ceil"],1)
        self.assertEqual(minimum([(0,20_000_000,960)],first,0,5772)["min_whole_gain_pct"],0)
        with self.assertRaises(ValueError): shortage([(5,4,960)],0,960,5772,0)

    def test_read_query_bracket_and_counter_jump(self):
        def sample(i,**values):
            return SimpleNamespace(phase=1,index=i,**values)
        a=sample(100,written=1920,read=960,xruns=3,ns=0,last_write=9,before=20)
        b=sample(101,written=2880,read=1920,xruns=5,ns=4,first_write=20_000_015,
                 last_write=20_000_020,longest_gap=20_000_006)
        rows={100:(0,10),101:(0,20_000_030)}
        cpu={100:[0]*7,101:[20_000_010]*7}
        data=intervals([a,b],rows,cpu,50)
        w=summarize(data,100,101,50,960)
        self.assertEqual(w["from_query"]["uncertain"]["xruns"],2)
        self.assertEqual(w["gap_over"]["affected"],1)
        self.assertEqual(w["depth"]["one"]["over_cpu"],1)
        b.longest_gap+=1
        with self.assertRaises(ValueError): intervals([a,b],rows,cpu,50)
