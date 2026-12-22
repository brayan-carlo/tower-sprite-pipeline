import unittest

import numpy as np

from native_rigid_torso import RigidTorso, check_rigid_landmarks


class TorsoTests(unittest.TestCase):
    rest = np.array([[-48., -52., -13.], [47., -50., 19.], [0., -20., 21.],
                     [-23., 24., 7.], [30., 24., 11.], [0., 55., 15.]])

    def test_sternum_and_grid_use_same_pose(self):
        pivot = (421, 389, 8)
        model = RigidTorso(self.rest[2], pivot, yaw=9, pitch=-2, roll=5)
        grid = model.transform(self.rest.reshape(2, 3, 3))
        np.testing.assert_allclose(grid[0, 2], pivot)
        for point, original in zip(grid.reshape(-1, 3), self.rest):
            np.testing.assert_allclose(point, model.transform(original))
        self.assertAlmostEqual(np.linalg.det(model.rotation), 1)

    def test_turn_changes_projection_without_stretching(self):
        model = RigidTorso((0, 0, 0), (0, 0, 0), yaw=60)
        points = np.array([[-4, 0, 0], [4, 0, 0], [0, 6, 0]])
        rotated = model.transform(points)
        self.assertAlmostEqual(rotated[1, 0] - rotated[0, 0], 4)
        self.assertGreater(rotated[1, 2], rotated[0, 2])
        self.assertLess(check_rigid_landmarks(points, rotated), 1e-12)

    def test_turn_and_weight_transfer_preserve_rib_diagonals(self):
        for phase in np.linspace(0, 2*np.pi, 81):
            model = RigidTorso(self.rest[2], (600 + 50*np.cos(phase), 450 + 14*np.cos(2*phase), 12),
                               yaw=7*np.cos(phase), pitch=np.sin(2*phase), roll=2*np.cos(phase))
            self.assertLess(check_rigid_landmarks(self.rest, model.transform(self.rest)), 1e-10)

    def test_detects_pelvis_shear_even_with_identical_rib_width(self):
        shear = self.rest.copy()
        shear[3:, 0] += 17
        self.assertEqual(shear[4, 0]-shear[3, 0], self.rest[4, 0]-self.rest[3, 0])
        with self.assertRaisesRegex(ValueError, "Chest span"):
            check_rigid_landmarks(self.rest, shear)

    def test_registration_and_depth_are_both_required(self):
        slide = self.rest + [15., -1., 38.]
        self.assertEqual(check_rigid_landmarks(self.rest, slide), 0)
        slide[-1, 2] += 2
        with self.assertRaises(ValueError):
            check_rigid_landmarks(self.rest, slide)
        with self.assertRaises(ValueError):
            check_rigid_landmarks(self.rest[:, :2], self.rest[:, :2])

    def test_undefined_pose_and_weak_landmark_sets(self):
        for bad in [(1, 2), (0, np.inf, 2), ("x", 1, 2)]:
            with self.assertRaises(ValueError):
                RigidTorso(bad, self.rest[2])
        with self.assertRaises(ValueError):
            RigidTorso(self.rest[0], self.rest[2], pitch=np.nan)
        for subset in [self.rest[:2], np.zeros((3, 3)), np.arange(12).reshape(4, 3)]:
            with self.assertRaises(ValueError):
                check_rigid_landmarks(subset, subset)
        for tol in [-1, np.nan, np.inf]:
            with self.assertRaises(ValueError):
                check_rigid_landmarks(self.rest, self.rest, tolerance=tol)


if __name__ == "__main__":
    unittest.main()
