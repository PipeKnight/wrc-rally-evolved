"""Check same-field comparisons including migrations between the clock endpoints."""
import unittest
from unittest.mock import patch

from toca_matched import HIGH,aligned,group
from toca_policy import LOW,OutsidePolicy,slices
from toca_cohorts import collect,window


class Matched(unittest.TestCase):
    def test_control_median_is_one_vote_per_guest_range(self):
        def rec(i,k,t):
            return dict(first=i,end=i+8,observed=[k]*4,khz=k,main_ns=t*8000000,wall_ns=100,
                        render_ns=90,pending=0,xruns=0)
        profiles=[dict(name="first",slices=[rec(0,LOW,28),rec(8,HIGH,21),rec(16,HIGH,19)]),
                  dict(name="second",slices=[rec(0,LOW,24),rec(8,LOW,30),rec(16,HIGH,18)]),
                  dict(name="candidate",slices=[rec(0,LOW,21),rec(8,LOW,20),rec(16,LOW,24)])]
        rows=collect(profiles,50)
        self.assertIsNone(rows[-1]["control"])
        low=window(rows,0,24)["clocks"][str(LOW)]
        self.assertEqual((low["observed"],low["matched"],low["over"]),(3,2,1))
        self.assertEqual(low["main_ns"],dict(control=56*8000000,candidate=41*8000000,lower=2))
        self.assertEqual(window(rows,1,16)["clocks"][str(LOW)]["matched"],1)
        with self.assertRaises(ValueError): collect([*profiles,profiles[0]],50)
        profiles[-1]["slices"][1]["observed"][2]=HIGH
        with self.assertRaises(ValueError): collect(profiles,50)

    def test_unrelated_core_only_skips_optional_clock_review(self):
        from toca_review import matched
        cpu={i:[0,i,4,HIGH,0,0,i,5,HIGH,0] for i in range(9)}
        cpu[3][7]=7
        with self.assertRaises(OutsidePolicy): slices(0,8,cpu,{},{},{})
        with patch("toca_matched.run",side_effect=OutsidePolicy("outside policy3")),patch("toca_cohorts.run") as c:
            self.assertEqual(matched(None,"normal"),[])
            c.assert_not_called()
        with patch("toca_matched.run",side_effect=ValueError("different inputs")):
            with self.assertRaises(ValueError): matched(None,"normal")
            self.assertEqual(matched(None,"origins"),[])

    def test_partial_edges_and_sums(self):
        a=[dict(first=i,end=j,main_ns=m,render_ns=2*m,wall_ns=3*m,pending=p,xruns=x,
                core=4,main_group="3-4",render_group="5-6",khz=k)
           for i,j,m,p,x,k in [(4,8,7,4,50,None),(8,16,80,5,8,HIGH),(16,24,160,1,1,1286400),
                               (24,32,90,7,11,HIGH),(32,34,2,2,30,None)]]
        b=[dict(r) for r in a]
        b[1].update(main_ns=56,pending=0,xruns=3)
        b[2].update(main_ns=144,pending=3,xruns=2)
        b[3].update(khz=1286400)
        groups=aligned(4,34,a,b)["groups"]
        self.assertEqual(groups["full"]["starts"],[8,16,24])
        self.assertEqual(groups["clock"]["starts"],[8,16])
        self.assertEqual(groups["high"]["starts"],[8])
        self.assertEqual(groups["clock"]["xruns"],dict(control=9,candidate=5,lower=1))
        self.assertEqual(groups["clock"]["pending"],dict(control=6,candidate=3,lower=1))
        self.assertEqual(groups["clock"]["main_ns"]["median_saved_ns"],2.5)
        self.assertAlmostEqual(groups["clock"]["main_ns"]["gain_pct"],20)
        self.assertEqual(aligned(9,31,a,b)["groups"]["full"]["starts"],[16])

    def test_migrations(self):
        cpu={i:[0,0,3+(i%2)] for i in range(9)}
        self.assertEqual(group(cpu,0,8,2),"3-4")
        cpu[3][2]=6
        self.assertIsNone(group(cpu,0,8,2))
        def row(i):
            return dict(first=i,end=i+8,main_ns=100,render_ns=80,wall_ns=130,pending=1,xruns=0,
                        core=4,main_group="3-4",render_group="5-6",khz=HIGH)
        a=[row(i) for i in range(0,40,8)]
        b=[dict(x,main_ns=80) for x in a]
        b[0]["khz"]=None
        b[1]["main_group"]=None
        b[1]["core"]=None
        b[2]["core"]=3
        b[3]["render_group"]=None
        d=aligned(0,39,a,b)["groups"]
        self.assertEqual(d["high"]["starts"],[8,16,24])
        self.assertEqual(d["producer_group"]["starts"],[16,24])
        self.assertEqual(d["producer_core"]["starts"],[24])
        self.assertEqual(d["both_groups"]["starts"],[16])
        self.assertEqual(d["full"]["main_ns"]["gain_pct"],25)
        b[0]["end"]=7
        with self.assertRaises(ValueError): aligned(0,39,a,b)
