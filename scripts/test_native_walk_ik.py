import math
import unittest

from native_walk_ik import project, sole_pitch, solve_leg


class WalkIKTests(unittest.TestCase):
    def setUp(self):
        self.chain = (20, 10), (16, 35), (22, 60)
        self.options = dict(hip_target=(45, 18), foot_point=(12, 71),
                            foot_target=(35, 72), pitch=-12, facing="left")

    def test_two_links_reconstruct_pinned_heel_at_different_pitches(self):
        hip, knee, ankle = self.chain
        for pitch in (-28, -12, 0, 12):
            leg = solve_leg(*self.chain, **(self.options | dict(pitch=pitch)))
            for point, origin, target, angle, expected in (
                (knee, hip, leg["hip"], leg["thigh_angle"], leg["knee"]),
                (ankle, knee, leg["knee"], leg["shin_angle"], leg["ankle"]),
                (self.options["foot_point"], ankle, leg["ankle"], pitch, self.options["foot_target"]),
            ):
                self.assertLess(math.dist(project(point, origin, target, angle), expected), 1e-8)

    def test_facing_changes_knee_side_only(self):
        args = self.options | dict(foot_point=self.chain[-1], foot_target=(45, 62))
        left = solve_leg(*self.chain, **args)
        right = solve_leg(*self.chain, **(args | dict(facing="right")))
        self.assertLess(left["knee"][0], 45)
        self.assertGreater(right["knee"][0], 45)
        self.assertEqual(left["ankle"], right["ankle"])

    def test_floor_height_alone_misses_a_tilted_or_reversed_boot(self):
        for facing, direction in (("left", -1), ("right", 1)):
            toe_x = 20 + direction * 15
            self.assertEqual(sole_pitch((20, 80), (toe_x, 80), facing=facing), 0)
            self.assertAlmostEqual(sole_pitch((20, 80), (toe_x, 65), facing=facing), 45)
            self.assertAlmostEqual(sole_pitch((20, 65), (toe_x, 80), facing=facing), -45)
            for toe in ((20, 80), (20, 75), (20 - direction, 80), (toe_x, math.nan)):
                with self.assertRaises(ValueError):
                    sole_pitch((20, 80), toe, facing=facing)

    def test_boot_pitch_relative_to_its_projected_rest_pose(self):
        heel, toe = (110, 89), (10, 94)
        rest = sole_pitch(heel, toe, facing="left")
        for angle in (8, 0, -7, -22):
            pair = [project(p, (80, 10), (220, 300), angle) for p in (heel, toe)]
            self.assertAlmostEqual(sole_pitch(*pair, facing="left") - rest, angle)

    def test_oblique_walk_keeps_heel_and_both_bone_lengths_in_walk_plane(self):
        for facing in ("left", "right"):
            ratio = 0.68
            leg = solve_leg(*self.chain, **(self.options | dict(facing=facing)),
                            stride_projection=ratio)
            hip, knee, ankle = (leg[name] for name in ("hip", "knee", "ankle"))
            heel = project(self.options["foot_point"], self.chain[-1], ankle, leg["foot_angle"])
            self.assertLess(math.dist(heel, self.options["foot_target"]), 1e-8)
            for j, (a, b) in enumerate(((hip, knee), (knee, ankle))):
                rest = math.dist(*self.chain[j:j+2])
                self.assertAlmostEqual(math.hypot((a[0]-b[0])/ratio, a[1]-b[1]), rest)
                self.assertLess(math.dist(a, b), rest)
                rotation = leg[("thigh_angle", "shin_angle")[j]]
                tip = project(self.chain[j+1], self.chain[j], a, rotation)
                self.assertAlmostEqual(math.dist(a, b) + math.dist(b, tip), rest)

    def test_projection_is_fixed_geometry_not_a_reach_workaround(self):
        args = self.options | dict(foot_point=self.chain[-1], foot_target=(15, 52))
        self.assertEqual(solve_leg(*self.chain, **args),
                         solve_leg(*self.chain, **args, stride_projection=1))
        for invalid in (0, -1, True, 1.1, math.nan, math.inf, "0.6", 0.5):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                solve_leg(*self.chain, **args, stride_projection=invalid)

    def test_bad_and_unreachable_targets_fail(self):
        for change in (dict(facing="front"), dict(foot_target=(250, 300)), dict(pitch=math.nan),
                       dict(hip_target=(True, 2)), dict(foot_point=self.chain[-1], foot_target=(45, 18))):
            with self.assertRaises(ValueError):
                solve_leg(*self.chain, **(self.options | change))
