from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from road_residual import difference, worst_transition
from road_shadow import coverage, interior_dropouts
from road_supersample import kernel


class SupersampleGrid(unittest.TestCase):
    def test_centered_reference_does_not_shift_a_ramp(self):
        samples = kernel(4, True)
        total = sum(w for x,y,w in samples)
        self.assertEqual(total,64)
        self.assertEqual(sum((60+2*x+3*y)*w for x,y,w in samples),60*total)
        self.assertEqual(kernel(1, True),[(0,0,1)])

    def test_old_offset_reproducible(self):
        self.assertEqual(kernel(4, False),[(x,y,1) for y in range(4) for x in range(4)])
        with self.assertRaises(ValueError):
            kernel(3, True)


class ShadowCoverage(unittest.TestCase):
    def test_interior_and_moving_edge(self):
        shadow = bytes([1]*9)
        hole = bytes([1]*4+[0]+[1]*4)
        self.assertEqual(interior_dropouts(shadow,hole,shadow,3,1),1)
        self.assertEqual(interior_dropouts(shadow,hole,bytes([0]+[1]*8),3,1),0)

    def test_isolated_gap(self):
        area,holes,_ = coverage([128]*9,[20]*4+[128]+[20]*4,3,3)
        self.assertEqual((area,holes),(8,1))

    def test_small_changes_and_brightening_are_not_shadow(self):
        self.assertEqual(coverage([80]*9,[70,90,80]*3,3,3)[:2],(0,0))

    def test_mismatched_images(self):
        with self.assertRaises(ValueError):
            coverage([90]*8,[50]*9,3,3)


class RoadResidual(unittest.TestCase):
    def test_find_the_first_bad_transition_amid_normal_motion(self):
        ref = [[0,0],[150,10],[0,20],[101,30]]
        actual = [[0,0],[150,10],[0,80],[101,30]]
        self.assertEqual(worst_transition(ref,actual),(1,1))

    def test_motion_common_to_both_sequences_cancels(self):
        motion = [[40,100],[100,40],[40,100]]
        self.assertEqual(difference(motion,motion),(0,0,0,0))

    def test_flattening_the_image_is_not_a_pass(self):
        rms, change, p99, peak = difference([[0],[200],[0]],[[100],[100],[100]])
        self.assertEqual((rms,change,p99,peak),(100,200,200,200))

    def test_flash_and_static_offset_are_different(self):
        expected = [[25],[25],[25]]
        self.assertEqual(difference(expected,[[35],[35],[35]]),(10,0,0,0))
        self.assertEqual(difference(expected,[[25],[35],[25]])[1:],(10,10,10))

    def test_reject_incomplete_or_different_crops(self):
        for other in ([],[[1]],[[1,2],[1,2]],[[1],[]]):
            with self.assertRaises(ValueError):
                difference([[1],[1]],other)


if __name__ == '__main__':
    unittest.main()
