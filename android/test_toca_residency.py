import unittest

from toca_residency import partition


class HintBoundary(unittest.TestCase):
    def test_end_samples_and_overlapping_capture_windows(self):
        work={f:(f*10,f,c) for f,c in enumerate([5,2,1,7,3,0,6],1)}
        data=partition(work,{1,2,6,7},2,7)
        self.assertEqual([v["field"] for v in data["transitions"]],[2,4,6,7])
        self.assertEqual([v["capture_lags"] for v in data["transitions"]],[[0,1],[2],[0],[0,1]])
        self.assertEqual([(v["start_exclusive"],v["end_inclusive"]) for v in data["segments"]],
                         [(2,3),(3,5),(5,6),(6,7)])
        self.assertEqual(data["after_capture"]["n"],3)
        self.assertEqual(data["other"]["work_ns"],110)
        self.assertEqual(data["moving"]["call_ns"],25)
        self.assertEqual(partition(work,set(),2,7)["after_capture"]["n"],0)

    def test_reject_incomplete_or_unphysical_journals(self):
        work={1:(5,0,3),2:(7,0,4),3:(4,1,2)}
        for bad in ({1:work[1],3:work[3]},work|{2:(7,0,8)},work|{2:(7,-1,4)},work|{2:(0,0,4)}):
            with self.assertRaises(ValueError): partition(bad,{1},1,3)
        with self.assertRaises(ValueError): partition(work,{4},1,3)
