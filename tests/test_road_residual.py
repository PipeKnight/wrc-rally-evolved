from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from road_residual import difference, worst_transition
from road_shadow import coverage, interior_dropouts, evaluate
from road_smoke import check as smoke_check
from road_posts import check as post_check
from road_supersample import kernel
from road_projection import stats as projection_stats, check as projection_check
from road_edges import passes, BOXES, excursions, check_four_taps, check_native_mips, check_distant_road
from road_edges import attribute_excursions, check_layers
import road_seams


class RoadJoins(unittest.TestCase):
    def test_stripe_needs_a_reproduced_error_and_retained_detail(self):
        stable = [[35]*5 for _ in range(3)]
        peak = [[35]*5, [60]*5, [35]*5]
        ref = dict.fromkeys(road_seams.BEND, stable)
        old = dict(ref, stripe=peak, tarmac=peak)
        self.assertTrue(road_seams.check_bend(ref, old, ref))
        self.assertFalse(road_seams.check_bend(ref, ref, ref))
        for key in ('wheel', 'paint', 'shadow', 'bend', 'far', 'stripe', 'tarmac'):
            with self.subTest(key=key):
                self.assertFalse(road_seams.check_bend(ref, old, dict(ref, **{key:peak})))
        # A featureless stripe also removes the reversal but loses detail.
        self.assertFalse(road_seams.check_bend(ref, old, dict(ref, stripe=[[5]*5]*3)))

    def test_road_improvement_cannot_hide_a_changed_shadow(self):
        stable = [[35]*5 for _ in range(3)]
        peak = [[35]*5, [60]*5, [35]*5]
        ref = dict.fromkeys(road_seams.HOUSE, stable)
        old = dict(ref, road=peak)
        self.assertTrue(road_seams.check_house(ref, old, ref))
        self.assertFalse(road_seams.check_house(ref, old, dict(ref, shadow=peak)))

    def test_smoke_must_remain_visible(self):
        clip = [(40, 100, 156)] * 21
        self.assertTrue(road_seams.smoke_samples(clip, [(40, 100, 156.01)] * 21))
        for changed in ((40, 100, 140), (42, 100, 156), (40, 101, 156)):
            self.assertFalse(road_seams.smoke_samples(clip, [changed] * 21))


class EventAttribution(unittest.TestCase):
    def test_one_remaining_strip_flash_fails_even_after_improvement(self):
        stable = [[35]*3 for _ in range(3)]
        peak = [[35]*3, [60]*3, [35]*3]
        one = [[35]*3, [35, 51, 35], [35]*3]
        ref = dict.fromkeys([*BOXES, 'tarmac', 'tape'], stable)
        flashes = dict(ref, bend=peak, far=peak)
        for key in ('bend', 'far'):
            with self.subTest(key=key):
                trial = dict(ref, **{key: one})
                self.assertTrue(check_distant_road(ref, flashes, trial))
                self.assertFalse(check_layers(ref, flashes, trial))

    def test_recovering_detail_alone_cannot_pass_as_a_flash_fix(self):
        stable = [[35]*3 for _ in range(3)]
        peak = [[35]*3, [60]*3, [35]*3]
        ref = dict.fromkeys([*BOXES, 'tarmac', 'tape'], stable)
        flashes = dict(ref, bend=peak, far=peak)
        self.assertTrue(check_layers(ref, flashes, ref))
        self.assertTrue(check_distant_road(flashes, ref, flashes))
        self.assertFalse(check_layers(flashes, ref, flashes))
        self.assertFalse(check_layers(ref, flashes, dict(ref, paint=peak)))

    def test_motion_and_missing_detail(self):
        # A shared moving line has no residual. The next four pixels
        # have a new flash, a missing line, opposite flashes and two
        # subthreshold changes whose difference reaches the threshold.
        edge = [50] * 5
        ref = [edge, [90, 50, 90, 70, 42], edge]
        out = [edge, [90, 34, 50, 30, 58], edge]
        expected = dict(neither=1, candidate=1, reference=1, both=1)
        self.assertEqual(attribute_excursions(ref, out), expected)
        self.assertEqual(sum(expected.values()), excursions(ref, out)[1])

    def test_aligned_inputs_required(self):
        ref = [[22], [22], [22]]
        for test in (ref[:-1], ref + [[22]], [[22], [], [22]]):
            with self.assertRaises(ValueError):
                attribute_excursions(ref, test)


class PostShadow(unittest.TestCase):
    def test_require_motion_detail_and_control_regions(self):
        ref = dict.fromkeys(('post','near','shadow','trunk','hood','road'), [[45,65]]*7)
        flashes = [[45,65],[65,65],[45,65]] + [[45,65]]*4
        old = dict(ref, post=flashes, road=flashes)
        self.assertTrue(post_check(ref, old, ref))
        self.assertFalse(post_check(ref, ref, ref))
        self.assertFalse(post_check(ref, old, dict(ref, post=[[48,62]]*7)))
        self.assertFalse(post_check(ref, old, dict(ref, shadow=flashes)))
        self.assertFalse(post_check(ref, old, dict(ref, road=flashes)))


class ProjectedMask(unittest.TestCase):
    def test_motion_and_lost_shadow(self):
        ref = [[0, 40, 64], [40, 64, 64], [64, 64, 64]]
        old = projection_stats(ref, [[0, 40, 64], [0, 64, 64], [64, 64, 64]])
        new = projection_stats(ref, ref)
        self.assertEqual((old['over24'], old['flashes']), (1, 2))
        self.assertEqual((new['strength'], new['temporal_peak']), (1, 0))
        self.assertTrue(projection_check(old, new))
        self.assertFalse(projection_check(new, new))
        self.assertFalse(projection_check(old, projection_stats(ref, [[0]*3]*3)))
        self.assertFalse(projection_check(old, projection_stats(ref, [[x-4 for x in row] for row in ref])))

    def test_dropouts_and_constant_offset_are_different(self):
        ref = [[40], [40], [40]]
        offset = projection_stats(ref, [[8], [8], [8]])
        self.assertEqual((offset['over24'], offset['flashes']), (3, 0))
        self.assertEqual(projection_stats(ref, [[40], [8], [40]])['flashes'], 2)

    def test_require_exact_field_match_even_at_2x(self):
        ref = [[40], [40], [40]]
        old = projection_stats(ref, [[32], [8], [32]])
        self.assertEqual(old['flashes'], 0)
        self.assertTrue(projection_check(old, projection_stats(ref, ref)))
        self.assertFalse(projection_check(old, projection_stats(ref, [[39], [40], [41]])))

    def test_require_complete_controls(self):
        ref = [[64], [40]]
        for trial in ([[64]], [[64], []], ref+[[40]]):
            with self.assertRaises(ValueError):
                projection_stats(ref, trial)
        with self.assertRaises(ValueError):
            projection_stats([[0], [0]], ref)


class ResidualExcursions(unittest.TestCase):
    def test_distance_weighting_preserves_the_near_field_and_tape(self):
        stable = [[35]*3 for _ in range(3)]
        noisy = [[35]*3,[60]*3,[35]*3]
        ref = dict.fromkeys([*BOXES,'tarmac','tape'],stable)
        old = dict(ref,bend=noisy,far=noisy)
        self.assertTrue(check_distant_road(ref,old,ref))
        for key in ref:
            with self.subTest(key=key):
                self.assertFalse(check_distant_road(ref,old,{**ref,key:noisy}))
        slight = [[35]*3,[36]*3,[35]*3]
        self.assertFalse(check_distant_road(ref,old,dict(ref,wheel=slight)))

    def test_native_mips_protect_near_asphalt_and_car(self):
        stable = [[35]*3 for _ in range(3)]
        noisy = [[35]*3,[60]*3,[35]*3]
        ref = dict.fromkeys([*BOXES,'tarmac'],stable)
        old = dict(ref,bend=noisy,far=noisy)
        self.assertTrue(check_native_mips(ref,old,ref))
        for key in ('tarmac','shadow','wheel','paint'):
            self.assertFalse(check_native_mips(ref,old,{**ref,key:noisy}))
        two_outliers = [[35]*3,[55,55,35],[35]*3]
        self.assertTrue(passes(ref,old,dict(ref,bend=two_outliers)))
        self.assertFalse(check_native_mips(ref,old,dict(ref,bend=two_outliers)))

    def test_lower_average_cannot_hide_a_flash(self):
        ref = {k:[[100],[100],[100]] for k in BOXES}
        old = dict(ref,bend=[[100],[132],[100]],far=[[100],[132],[100]])
        mild = dict(ref,bend=[[100],[115],[100]])
        flash = dict(mild,far=[[100],[84],[100]])
        self.assertTrue(passes(ref,old,flash))
        self.assertFalse(check_four_taps(ref,old,flash))
        self.assertTrue(check_four_taps(ref,old,mild))

    def test_motion_and_constant_offset_cancel(self):
        motion = [[40],[150],[12],[50]]
        self.assertEqual(excursions(motion,[[r[0]+15] for r in motion]),(0,0,0))

    def test_count_isolated_peaks_and_dips_only(self):
        ref = [[100]*4 for _ in range(3)]
        actual = [[100]*4,[108,84,108,140],[100,99,110,124]]
        self.assertEqual(excursions(ref,actual),(3,1,16))

    def test_incomplete_capture_is_an_error(self):
        ref = [[50],[50],[50]]
        for bad in (ref[:2], ref+[[50]], ref[:2]+[[]], [[50,50]]*3):
            with self.assertRaises(ValueError):
                excursions(ref,bad)
        with self.assertRaises(ValueError):
            excursions(ref[:2],ref[:2])


class SupersampleGrid(unittest.TestCase):
    def test_quality_requires_detail_and_stable_controls(self):
        ref={key:[[10],[20]] for key in BOXES}
        old=dict(ref,bend=[[5],[30]],far=[[16],[7]])
        self.assertTrue(passes(ref,old,ref))
        self.assertFalse(passes(ref,old,old))
        for key in ('paint','shadow','wheel','stripe'):
            with self.subTest(key=key):
                self.assertFalse(passes(ref,old,{**ref,key:[[10],[23]]}))

    def test_centered_reference_does_not_shift_a_ramp(self):
        samples = kernel(4, True)
        total = sum(w for x,y,w in samples)
        self.assertEqual(total,64)
        self.assertEqual(sum((60+2*x+3*y)*w for x,y,w in samples),60*total)
        self.assertEqual(kernel(1, True),[(0,0,1)])

    def test_old_offset_reproducible(self):
        self.assertEqual(kernel(4, False),[(x,y,1) for y in range(4) for x in range(4)])

    def test_centered_odd_grid(self):
        self.assertEqual(kernel(3, True),[(x,y,1) for y in range(-1,2) for x in range(-1,2)])
        with self.assertRaises(ValueError):
            kernel(0, True)


class SmokeFlash(unittest.TestCase):
    def test_require_the_flash_and_preserve_the_plume(self):
        fixed = [(20,31,147)]*21
        before = fixed.copy()
        before[9] = (28,38,148)
        self.assertTrue(smoke_check(before,fixed))
        self.assertFalse(smoke_check(fixed,fixed))
        self.assertFalse(smoke_check(before,before))
        self.assertFalse(smoke_check(before,[(20,31,74)]*21))
        self.assertFalse(smoke_check(before,fixed[:-1]))


class ShadowCoverage(unittest.TestCase):
    def test_custom_clip_and_crop(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as root:
            path = Path(root)
            ref = path/'control'
            ref.mkdir()
            raw = b'P6\n512 510\n255\n' + b'\x80'*(512*510*3)
            for n in range(54842,54845):
                name = f'frame_{n}.ppm'
                (ref/name).write_bytes(raw)
                frame = bytearray(raw)
                for y in range(410,413):
                    for x in range(48,52):
                        if n != 54843 or x != 50 or y != 411:
                            frame[-(512*(510-y)-x)*3+1] = 32
                (path/name).write_bytes(frame)
            self.assertEqual(evaluate(ref,path,1,54842,54844,(48,410,52,413)),(1,1))
            with self.assertRaises(ValueError):
                evaluate(ref,path,1,54842,54843)
            with self.assertRaises(ValueError):
                evaluate(ref,path,1,54842,54844,(0,0,512,510))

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
