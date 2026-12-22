import math
import unittest

from native_stride import airborne_origin, ankle_boundary, descent_for_reach
from native_walk_kinematics import knee_in_space, sole_in_space


class StrideTests(unittest.TestCase):
    boot = dict(heel=-34., toe=112., height=79.)

    def test_velocity_matches_the_rolling_sole_on_both_edges(self):
        for pitch, rate in ((-32., -31.), (27., -5.)):
            for yaw in (-15., 0., 9.):
                with self.subTest(pitch=pitch, yaw=yaw):
                    def ankle(t):
                        foot = sole_in_space(35. - 88.*t, 0., -45., pitch=pitch + rate*t,
                                             yaw=yaw, lift=0., **self.boot)
                        return foot["ankle"][::2]
                    x, v = ankle_boundary(35., -45., speed=88., pitch=pitch,
                                          pitch_rate=rate, yaw=yaw, **self.boot)
                    dt = 1.e-5
                    numeric = [(b-a)/(2*dt) for a, b in zip(ankle(-dt), ankle(dt))]
                    self.assertLess(math.dist(x, ankle(0.)), 1.e-9)
                    self.assertLess(math.dist(v, numeric), 1.e-6)

    def test_flat_contact_follows_the_ground(self):
        self.assertEqual(ankle_boundary(-3., 16., pitch=0., pitch_rate=0.,
                                         speed=11., yaw=-13., **self.boot),
                         ((-3., 16.), (-11., 0.)))

    def test_pitch_reversal_does_not_move_the_airborne_ankle_sideways(self):
        for pitch in (-43., -.001, 0., .001, 31.):
            for yaw in (-18., 0., 24.):
                profile = dict(self.boot, pitch=pitch, yaw=yaw)
                origin, lane = airborne_origin(91., -12., **profile)
                foot = sole_in_space(origin, 7., lane, lift=24., **profile)
                self.assertLess(math.dist(foot["ankle"][::2], (91., -12.)), 1.e-9)
                self.assertAlmostEqual(max(foot[k][1] for k in ("toe", "heel")), -17.)

    def test_invalid_geometry_or_unresolved_flat_pivot(self):
        initial = dict(self.boot, pitch=-1., pitch_rate=12., speed=1., yaw=0.)
        for change in (dict(height=0), dict(toe=0), dict(heel=2), dict(pitch=0),
                       dict(pitch=-90), dict(yaw=math.nan), dict(speed=True)):
            with self.assertRaises(ValueError):
                ankle_boundary(0., 0., **dict(initial, **change))
        with self.assertRaises(ValueError):
            airborne_origin(0., math.inf, pitch=3., yaw=5., **self.boot)

    def test_required_descent_preserves_knee_bend_and_link_lengths(self):
        hip, ankle = (0., -103., 0.), (24., 0., 31.)
        delta = descent_for_reach(hip, ankle, thigh=54., shin=46., min_bend=17.)
        self.assertGreater(delta, 0.)
        lowered = (hip[0], hip[1]+delta, hip[2])
        knee = knee_in_space(lowered, ankle, 54., 46., swivel=-13.)
        self.assertAlmostEqual(math.dist(lowered, knee), 54.)
        self.assertAlmostEqual(math.dist(knee, ankle), 46.)
        cosine = (math.dist(lowered, ankle)**2 - 54**2 - 46**2)/(2*54*46)
        self.assertAlmostEqual(math.degrees(math.acos(cosine)), 17.)

    def test_already_bent_needs_no_extra_descent(self):
        self.assertEqual(descent_for_reach((8, -70, 0), (18, 0, 4),
                                            thigh=54, shin=46, min_bend=10), 0.)

    def test_unreachable_or_invalid_constraints(self):
        for ankle in ((0, 0), (0, -111, 0), (0, -99, 0), (100, 0, 15), (0, 0, math.inf)):
            with self.assertRaises(ValueError):
                descent_for_reach((0, -100, 0), ankle, thigh=54, shin=46, min_bend=12)
        for angle in (-1, 180, True):
            with self.assertRaises(ValueError):
                descent_for_reach((0, -100, 0), (10, 0, 5), thigh=54, shin=46, min_bend=angle)


if __name__ == "__main__":
    unittest.main()
