"""Observable displacement, wrapping and exclusion for a channel with a bend."""
import unittest
import numpy as np
from PIL import Image
from background_effects import _water


class CurrentTests(unittest.TestCase):
    def render(self, t):
        base = Image.new('RGBA', (82, 58), (48, 86, 90, 255))
        route = [[10, 16], [50, 16], [50, 46]]
        layer = {'mask': [[2, 2], [78, 2], [78, 55], [2, 55]],
                 'holes': [[[49, 35], [54, 35], [54, 38], [49, 38]]],
                 'cycles': 1, 'feather_px': 0, 'amplitude_px': 0,
                 'current': {'path': route, 'travel_px': 16, 'foam': [
                     {'offset_px': 0, 'cross_px': 0, 'length_px': 4, 'width_px': 2,
                      'color': [240, 245, 232], 'opacity': 1}]}}
        patch = _water(base, layer, t, '.')
        if patch:
            base.alpha_composite(patch[0], patch[1:])
        return np.asarray(base)[:, :, :3]

    def test_highlight_travels_around_bend(self):
        centers = []
        for t in (.2, .4, .6, .76):
            y, x = np.nonzero(self.render(t)[:, :, 0] > 150)
            self.assertTrue(len(x), 'missing transported crest')
            centers.append((np.median(x), np.median(y)))
        self.assertGreater(centers[1][0], centers[0][0] + 7)
        self.assertGreater(centers[3][1], centers[2][1] + 7)

    def test_closed_period_and_protected_hole(self):
        np.testing.assert_array_equal(self.render(.3), self.render(1.3))
        self.assertTrue(np.all(self.render(.86)[35:39, 49:55, 0] == 48))

    def test_texture_moves_downstream_even_across_loop_boundary(self):
        x = np.arange(80)
        stripe = np.uint8(120 + 60 * np.cos(2 * np.pi * x / 10))
        rgb = np.tile(stripe[None, :, None], (20, 1, 3))
        base = Image.fromarray(rgb).convert('RGBA')
        layer = {'mask': [[0, 0], [79, 0], [79, 19], [0, 19]],
                 'cycles': 1, 'feather_px': 0,
                 'current': {'path': [[0, 10], [79, 10]], 'travel_px': 20}}
        marks = []
        for t in (.9, .95, 0, .05, .1):
            image = base.copy()
            patch = _water(base, layer, t, '.')
            if patch:
                image.alpha_composite(patch[0], patch[1:])
            marks.append(int(np.argmax(np.asarray(image)[10, 36:45, 0])))
        self.assertEqual(marks, [2, 3, 4, 5, 6])

    def test_flat_water_cannot_inherit_color_from_a_dry_bank(self):
        base = Image.new('RGBA', (45, 18), (255, 30, 240, 255))
        base.paste((47, 90, 85, 255), (11, 3, 32, 15))
        layer = {'mask': [[11, 3], [31, 3], [31, 14], [11, 14]],
                 'feather_px': 0, 'current': {'path': [[12, 8], [30, 8]], 'travel_px': 9}}
        self.assertIsNone(_water(base, layer, .19, '.'))
