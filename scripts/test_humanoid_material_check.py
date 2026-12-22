import unittest
import numpy as np
from humanoid_material_check import check_material_frame, check_motion, check_geometry_frame

class MaterialCheck(unittest.TestCase):
    def setUp(self):
        self.a = np.full((4, 6, 4), 255, 'u1')
        self.a[0, 0] = 0
        self.mask = np.zeros((4, 6), bool)
        self.mask[1:3, 2:4] = True
        self.b = self.a.copy()
        self.b[self.mask, :3] = 100

    def test_local_color(self):
        self.assertEqual(check_material_frame(self.a, self.b, self.mask),
                         dict(visible=4, changed=4, outside=0))

    def test_occluded(self):
        self.assertEqual(check_material_frame(self.a, self.a, self.mask & False)['visible'], 0)

    def test_leak(self):
        self.b[3, 5, 0] -= 1
        with self.assertRaisesRegex(ValueError, 'outside'):
            check_material_frame(self.a, self.b, self.mask)

    def test_interior_alpha(self):
        self.b[1, 2, 3] -= 1
        with self.assertRaisesRegex(ValueError, 'Alpha'):
            check_material_frame(self.a, self.b, self.mask)

    def test_mask(self):
        for m in (self.mask[:-1], self.mask.astype('u1'), ~self.mask):
            with self.assertRaises(ValueError):
                check_material_frame(self.a, self.b, m)

    def test_geometry_reveals_and_occludes(self):
        left, right = self.mask.copy(), self.mask.copy()
        left[:, 3] = False
        right[:, 2] = False
        self.b[left, 3] = 0
        self.a[right, 3] = 0
        self.assertEqual(check_geometry_frame(self.a, self.b, left, right)['alpha_changed'], 4)
        self.b[1, 4, 0] = 100
        with self.assertRaisesRegex(ValueError, 'outside'):
            check_geometry_frame(self.a, self.b, left, right)
        check_geometry_frame(self.a, self.b, left, right, outline=True)
        self.b[1, 5, 3] = 0
        with self.assertRaisesRegex(ValueError, 'outside'):
            check_geometry_frame(self.a, self.b, left, right, outline=True)

    def test_no_border_wrap(self):
        edge = np.zeros_like(self.mask)
        edge[:, 0] = True
        b = self.a.copy()
        b[1, -1, 3] = 0
        with self.assertRaisesRegex(ValueError, 'outside'):
            check_geometry_frame(self.a, b, edge, edge, outline=True)

    def test_motion_and_subframes(self):
        a = np.tile(np.eye(4), (5, 2, 1, 1))
        self.assertEqual(check_motion(a, a), 10)
        b = a.copy()
        b[3, 1, 0, 3] = .00001
        with self.assertRaisesRegex(ValueError, 'sample 3, bone 1'):
            check_motion(a, b)
        for bad in (a[:-1], a * np.nan):
            with self.assertRaises(ValueError):
                check_motion(a, bad)

if __name__ == '__main__':
    unittest.main()
