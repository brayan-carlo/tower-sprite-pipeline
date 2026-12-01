"""Checks for local light on hand-inventoried specimens."""

import unittest

import numpy as np
from PIL import Image

from background_species import glow_pose, measure_specimen, outline_mask


class BackgroundSpeciesTests(unittest.TestCase):
    def test_pulse_is_local_and_wraps_at_the_scene_seam(self):
        source = Image.new("RGB", (12, 8), (80, 49, 94))
        mask = outline_mask(source.size, [(1, 3), (7, 2), (9, 5), (6, 6), (2, 5)])
        first = glow_pose(source, mask, (5, 5), phase=0.3, crest=0.3, width=0.74, strength=42)
        later = glow_pose(source, mask, (5, 5), phase=1.3, crest=0.3, width=0.74, strength=42)
        self.assertEqual(first.tobytes(), later.tobytes())
        alpha = np.asarray(first)[:, :, 3]
        self.assertTrue(np.all(alpha[np.asarray(mask) == 0] == 0))
        self.assertGreater(first.getpixel((5, 5))[0], source.getpixel((5, 5))[0])
        darkness = glow_pose(source, mask, (5, 5), phase=0.81, crest=0.3, width=0.74, strength=42)
        self.assertIsNone(darkness.getbbox())

    def test_single_pixel_survives_clipped_outline_without_leaking(self):
        source = Image.new("RGB", (3, 3), (90, 49, 120))
        mask = outline_mask(source.size, [(0, 0), (0, 0), (0, 0)])
        pose = glow_pose(source, mask, (0, 0), phase=0, crest=0, width=0.7, strength=42)
        self.assertEqual(pose.getbbox(), (0, 0, 1, 1))
        self.assertGreaterEqual(pose.getpixel((0, 0))[0] - 90, 20)
        with self.assertRaises(ValueError):
            outline_mask(source.size, [(-1, 0), (0, 0), (1, 1)])

    def test_large_lamina_keeps_soft_transition_inside_the_outline(self):
        source = Image.new("RGB", (30, 30), (80, 49, 94))
        mask = outline_mask(source.size, [(2, 2), (24, 2), (24, 24), (2, 24)])
        pose = glow_pose(source, mask, (12, 12), phase=0.2, crest=0.2, width=0.9, strength=65)
        edge_lift = pose.getpixel((2, 12))[0] - 80
        center_lift = pose.getpixel((12, 12))[0] - 80
        self.assertGreater(center_lift, 45)
        self.assertLess(edge_lift, center_lift / 2)

    def test_measure_uses_the_control_and_rejects_a_static_tint(self):
        mask = outline_mask((2, 1), [(0, 0), (0, 0), (0, 0)])
        control = [np.array([[[20, 20, 20], [0, 0, 0]]], dtype=np.uint8)] * 3
        candidate = [np.array([[[20 + lift] * 3, [90, 90, 90]]], dtype=np.uint8) for lift in (0, 35, 4)]
        measured = measure_specimen(mask, control, candidate)
        self.assertEqual(measured["affected_pixels"], 1)
        self.assertEqual(measured["peak_luma_lift"], 35)
        self.assertEqual(measured["peak_luma_range"], 35)
        self.assertEqual(measured["rest_frame"], 0)
        self.assertEqual(measured["crest_frame"], 1)
        still = measure_specimen(mask, control, [candidate[1]] * 3)
        self.assertEqual(still["peak_luma_range"], 0)


if __name__ == "__main__":
    unittest.main()
