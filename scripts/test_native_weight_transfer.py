import math
import unittest

from native_weight_transfer import hip_sockets, knee_frame, support_share


class TransferTests(unittest.TestCase):
    def test_the_sum_is_one_through_both_asymmetric_exchanges(self):
        for t in range(-800, 1601):
            near = support_share(t, step=417, overlap=52, period=800)
            far = support_share(t-417, step=383, overlap=52, period=800)
            self.assertAlmostEqual(near + far, 1.)
            self.assertEqual(near > 0., 0 < t % 800 < 469)
            self.assertEqual(far > 0., 0 < (t-417) % 800 < 435)

    def test_contact_is_gradual_and_complementary(self):
        load = [support_share(i, step=400, overlap=60) for i in range(61)]
        self.assertEqual((load[0], load[30], load[60]), (0., .5, 1.))
        self.assertTrue(all(b > a for a, b in zip(load, load[1:])))
        self.assertLess(load[1], .0001)
        self.assertLess(1. - load[59], .0001)

    def test_reject_instant_exchange_or_no_single_support(self):
        for overlap in (0, -1, 383, 400, 800, math.nan, True):
            with self.assertRaises(ValueError):
                support_share(100, step=417, overlap=overlap, period=800)
        with self.assertRaises(ValueError):
            support_share(0, step=417, overlap=5, period=400)

    def test_sockets_keep_width_and_center_through_pitch_and_yaw(self):
        for i in range(100):
            c = (i, 4*math.cos(i), 12*math.sin(i))
            a, b = hip_sockets(c, width=136, yaw=17*math.cos(i), drop=-6*math.sin(i))
            self.assertAlmostEqual(math.dist(a, b), 136.)
            for x, y, z in zip(a, b, c):
                self.assertAlmostEqual((x+y)*.5, z)

    def test_advancing_and_unloading_hips_have_the_expected_sign(self):
        a, b = hip_sockets((0, 0, 0), width=42, yaw=12, drop=-4)
        self.assertGreater(a[0], b[0])
        self.assertLess(a[1], b[1])
        self.assertGreater(a[2], b[2])

    def test_angle_bisector_of_unequal_joint_lengths(self):
        axis, bend, k = knee_frame((0., 0., 0.), (0., 4., 0.), (3., 4., 0.))
        self.assertAlmostEqual(math.hypot(*axis), 1.)
        self.assertAlmostEqual(sum(x*y for x, y in zip(axis, bend)), 0.)
        self.assertAlmostEqual(k, math.sqrt(.5))
        self.assertEqual(bend, (-.5, .5, 0.))
        self.assertAlmostEqual(axis[0], axis[1])

    def test_straight_knee_is_continuous_and_invariant_to_translation(self):
        for offset in (0., 17., -100.):
            axis, bend, k = knee_frame((offset, 0., 3.), (offset, 4., 3.), (offset, 7., 3.))
            self.assertEqual((axis, bend, k), ((0., 1., 0.), (0., 0., 0.), 1.))

    def test_bad_geometry_is_not_drawn(self):
        for last in ((0, 4, 0), (0, 1, 0), (0, math.inf, 0), (3, 8)):
            with self.assertRaises(ValueError):
                knee_frame((0, 0, 0), (0, 4, 0), last)
        for width in (0., math.nan, -1.):
            with self.assertRaises(ValueError):
                hip_sockets((0., 0., 0.), width=width, yaw=0., drop=0.)


if __name__ == '__main__':
    unittest.main()
