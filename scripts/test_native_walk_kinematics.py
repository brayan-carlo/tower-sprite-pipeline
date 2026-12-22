import math
import unittest

from native_walk_kinematics import (
    bend_knee, foot_landmark, knee_in_space, rolling_foot, sole_in_space, view,
)


class ContactTests(unittest.TestCase):
    profile = dict(heel=-5, toe=19, height=11)

    def test_roll_pins_the_loaded_end_and_releases_the_other(self):
        for pitch in (35, 12, 0, -10, -41):
            with self.subTest(pitch=pitch):
                shoe = rolling_foot(20, 45, pitch=pitch, lift=0, **self.profile)
                loaded, free = ("heel", "toe") if pitch >= 0 else ("toe", "heel")
                point = (20 + self.profile[loaded], 45)
                self.assertLess(math.dist(shoe[loaded], point), 1e-10)
                self.assertAlmostEqual(45 - shoe[free][1], 24 * abs(math.sin(math.radians(pitch))))
                self.assertLess(shoe["heel"][0], shoe["toe"][0])
                self.assertAlmostEqual(math.dist(shoe["heel"], shoe["toe"]), 24)
                self.assertEqual(foot_landmark(shoe["ankle"], pitch, 0, 0), shoe["ankle"])

    def test_routed_contact_is_stationary_relative_to_moving_ground(self):
        for heading in (36, -46):
            for end, sign in (("heel", 1), ("toe", -1)):
                positions = []
                for i in range(21):
                    pos = sole_in_space(60-2*i, 300, -29, yaw=heading, pitch=i*sign,
                                        lift=0, **self.profile)
                    x, y, z = pos[end]
                    positions.append((x+2*i, y, z))
                    self.assertAlmostEqual(math.dist(pos["heel"], pos["toe"]), 24)
                    self.assertAlmostEqual(y, 300)
                self.assertLess(max(math.dist(positions[0], p) for p in positions), 1e-10)

    def test_swing_keeps_clearance_at_either_pitch(self):
        for pitch in (-40, 0, 25):
            for yaw in (-20, 0, 15):
                shoe = sole_in_space(0, 100, 12, yaw=yaw, pitch=pitch, lift=9, **self.profile)
                self.assertAlmostEqual(max(shoe[e][1] for e in ("heel", "toe")), 91)
                self.assertAlmostEqual(math.dist(shoe["ankle"], shoe["toe"]), math.hypot(11, 19))

    def test_equal_yaw_on_one_lane_and_different_roll(self):
        for yaw in (-15, 0, 15):
            pos = sole_in_space(11, 7, 3, yaw=yaw, pitch=0, lift=0, **self.profile)
            self.assertEqual(pos["ankle"], (11, -4, 3))
            self.assertAlmostEqual(pos["toe"][2], 3 - 19*math.sin(math.radians(yaw)))

    def test_invalid_geometry_and_nonfinite_inputs(self):
        settings = dict(self.profile, pitch=0, lift=0, yaw=0)
        for field, value in (("heel", 1), ("toe", 0), ("height", -1), ("lift", -1),
                             ("pitch", 90), ("pitch", -91), ("yaw", math.nan),
                             ("toe", math.inf), ("pitch", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                sole_in_space(10, 20, 5, **(settings | {field: value}))


class KneeAndCameraTests(unittest.TestCase):
    def test_swivel_sign_tracks_toe_on_a_vertical_leg(self):
        hip, ankle = (2, 1, -7), (2, 9, -7)
        self.assertEqual(knee_in_space(hip, ankle, 5, 5), (5, 5, -7))
        for angle in (-30, 0, 30):
            result = knee_in_space(hip, ankle, 5, 5, swivel=angle)
            expected = (2 + 3*math.cos(math.radians(angle)), 5,
                        -7 - 3*math.sin(math.radians(angle)))
            self.assertLess(math.dist(result, expected), 1e-12)

    def test_oblique_bend_keeps_lengths_and_rotation_angle(self):
        hip, ankle = (-10, -490, 72), (83, -106, 34)
        neutral = knee_in_space(hip, ankle, 234, 189)
        length = math.dist(hip, ankle)
        fraction = (234**2 - 189**2 + length**2)/(2*length**2)
        center = tuple(a+(b-a)*fraction for a, b in zip(hip, ankle))
        radius = math.dist(neutral, center)
        for angle in (-34, -12, 0, 17, 42):
            knee = knee_in_space(hip, ankle, 234, 189, swivel=angle)
            self.assertAlmostEqual(math.dist(knee, hip), 234)
            self.assertAlmostEqual(math.dist(knee, ankle), 189)
            self.assertAlmostEqual(math.dist(knee, center), radius)
            self.assertAlmostEqual(math.dist(knee, neutral),
                                   2*radius*math.sin(math.radians(abs(angle)/2)))

    def test_swivel_cannot_move_a_fully_extended_knee(self):
        for angle in (-40, 0, 33):
            knee = knee_in_space((1, 1, 1), (1, 10, 1), 5, 4, swivel=angle)
            self.assertLess(math.dist(knee, (1, 6, 1)), 1e-12)
            with self.assertRaises(ValueError):
                knee_in_space((1, 1, 1), (1, 11, 1), 5, 4, swivel=angle)

    def test_rejects_reverse_and_invalid_swivels(self):
        for angle in (-90, 90, 180, math.nan, math.inf, True, "12"):
            with self.subTest(angle=angle), self.assertRaises(ValueError):
                knee_in_space((0, 0, 1), (0, 8, 1), 5, 4, swivel=angle)

    def test_reach_limits_and_forward_bend(self):
        self.assertEqual(bend_knee((0, 0), (0, 9), 5, 4), (0, 5))
        self.assertEqual(bend_knee((0, 0), (0, 1), 5, 4), (0, 5))
        self.assertEqual(bend_knee((0, 0), (0, 8), 5, 5), (3, 4))
        for ankle in ((0, 9.01), (0, .99), (0, 0), (2, -4)):
            with self.assertRaises(ValueError):
                bend_knee((0, 0), ankle, 5, 4)

    def test_lateral_pelvis_shift_preserves_both_true_lengths(self):
        for side in (-21, 0, 13):
            hip, ankle = (6, 12, side), (24, 86, -8)
            knee = knee_in_space(hip, ankle, 45, 40)
            self.assertGreater(knee[0], ankle[0])
            for heading, elevation in ((0, 0), (44, 5), (90, 0), (-32, 15)):
                h, k, a = [view(p[:2], p[2], heading=heading, elevation=elevation)
                           for p in (hip, knee, ankle)]
                self.assertAlmostEqual(math.dist(h, k), 45)
                self.assertAlmostEqual(math.dist(k, a), 40)
                self.assertLess(math.dist(k[:2], a[:2]), 40)

    def test_view_convention_and_foreshortening(self):
        self.assertEqual(view((10, 30), -7, heading=0, elevation=0), (-7, 30, 10))
        self.assertAlmostEqual(view((10, 30), -7, heading=90, elevation=0)[0], -10)
        self.assertAlmostEqual(view((10, 30), -7, heading=-90, elevation=0)[0], 10)
        with self.assertRaises(ValueError):
            view((0, 0), 0, heading=0, elevation=math.inf)

    def test_lateral_reach_cannot_be_hidden_by_projection(self):
        for ankle in ((0, 8, 6), (0, 1, 9), (0, 1, math.nan)):
            with self.assertRaises(ValueError):
                knee_in_space((0, 0, 0), ankle, 5, 4)


if __name__ == "__main__":
    unittest.main()
