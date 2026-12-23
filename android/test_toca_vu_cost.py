"""Use unequal batches to catch per-program weight, kick and clock mistakes."""
import unittest

import toca_vu_cost as cost


class Cost(unittest.TestCase):
    def test_complete_order_and_totals(self):
        counts=[dict(key=k,count=n,kicks=n+(27 if i==0 else 0),multiple=10 if i==0 else 0)
                for i,(k,n) in enumerate(zip(cost.arm.recip.device.recip.PROGRAMS["dtm"],[846,640,211,86],strict=True))]
        lines=[f'verified {t["key"]} {t["count"]} {t["kicks"]} {t["multiple"]}' for t in counts]
        for i,j in enumerate(cost.dispatch.ORDER):
            for t in counts:
                calls=t["count"]*48
                cpu=calls*([100,80,100,120][j] if t["count"]==640 else 100)
                lines.append(f'cost {i} {j} {t["key"]} {calls} {t["kicks"]*48} {cpu} {cpu+calls*10}')
            lines.append(f"clock {i} {j} 4 2592000 2592000")
        lines.extend(cost.arm.reports("dtm",433))
        def verify(rows): return cost.results("dtm","\n".join(rows),counts)
        report=verify(lines)
        self.assertEqual(len(report["totals"]),42)
        self.assertTrue(all(r["calls"]==85584 and r["kicks"]==86880 for r in report["totals"]))
        self.assertEqual(report["programs"][counts[1]["key"]]["summary"]["cpu_ns"]["median_gain_pct"]["normal"],25)
        self.assertAlmostEqual(report["summary"]["cpu_ns"]["ns_per_call"]["normal"],100-20*640/1783)
        self.assertEqual(report["summary"]["wall_ns"]["noise_pct"],0)
        for i,edited in ((0,lines[1]),(4,lines[4].replace("41904","41903")),(8,"clock 0 0 5 2592000 2592000"),
                         (8,"clock 0 0 4 2592001 2592000"),(8,"clock 0 0 4 2592000 -1"),
                         (4,lines[4].replace("40608 ","40609 ")),(4,lines[4].replace("4060800 ","0 ")),
                         (9,lines[4]),(-1,lines[-1]+"0"),(-10,"[toca-recip] 1 1")):
            mutation=lines.copy()
            mutation[i]=edited
            with self.assertRaises(ValueError): verify(mutation)
        with self.assertRaises(ValueError): verify(lines[:-1])
