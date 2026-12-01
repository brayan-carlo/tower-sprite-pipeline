from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

from background_effects import render_layer


class BackgroundEffectsTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.recipe_dir = Path(self.directory.name)

    def composite(self, base, layer, index, count=12):
        output = base.copy()
        patch = render_layer(base, layer, index, count, self.recipe_dir)
        if patch is not None:
            pixels, left, top = patch
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(left + pixels.width, base.width)
            self.assertLessEqual(top + pixels.height, base.height)
            output.alpha_composite(pixels, (left, top))
        return output

    def test_water_animates_painted_texture_inside_mask_while_skipping_dock(self):
        base = Image.new('RGBA', (50, 40))
        for y in range(base.height):
            for x in range(base.width):
                base.putpixel((x, y), ((x * y) % 85, 30 + (y % 3) * 9, 60, 255))
        layer = {
            'kind': 'water', 'mask': [[2, 2], [44, 4], [45, 35], [2, 35]],
            'holes': [[[11, 10], [21, 10], [21, 20], [11, 20]]],
        }
        first = self.composite(base, layer, 0)
        second = self.composite(base, layer, 3)
        self.assertNotEqual(first.tobytes(), second.tobytes())
        self.assertEqual(first.tobytes(), self.composite(base, layer, 12).tobytes())
        self.assertEqual(second.getpixel((0, 8)), base.getpixel((0, 8)))
        self.assertEqual(second.getpixel((15, 15)), base.getpixel((15, 15)))

    def test_water_matte_excludes_textured_island_and_keeps_adjacent_water_alive(self):
        base = Image.new('RGBA', (64, 42))
        for y in range(base.height):
            for x in range(base.width):
                base.putpixel((x, y), ((7*x + 13*y) % 150, 40 + x % 5, 76, 255))
        matte = Image.new('L', base.size, 255)
        draw = ImageDraw.Draw(matte)
        draw.polygon([(20, 12), (30, 10), (38, 17), (34, 25), (21, 22)], fill=0)
        matte.save(self.recipe_dir / 'river.png')
        layer = {'kind': 'water', 'mask': [[1, 2], [61, 2], [61, 37], [1, 37]],
                 'mask_image': 'river.png', 'amplitude_px': 3, 'feather_px': 2}
        frames = [self.composite(base, layer, i) for i in range(12)]
        for frame in frames:
            self.assertEqual(frame.crop((23, 14, 32, 21)).tobytes(), base.crop((23, 14, 32, 21)).tobytes())
            self.assertEqual(frame.getpixel((18, 41)), base.getpixel((18, 41)))
        self.assertGreater(len({frame.getpixel((49, 19)) for frame in frames}), 2)

    def test_water_matte_requires_map_sized_grayscale_png(self):
        base = Image.new('RGBA', (22, 18))
        layer = {'kind': 'water', 'mask': [[1, 1], [17, 3], [2, 15]], 'mask_image': 'wet.png'}
        for mode, size in [('L', (12, 12)), ('RGB', base.size)]:
            with self.subTest(mode=mode, size=size):
                Image.new(mode, size).save(self.recipe_dir / 'wet.png')
                with self.assertRaisesRegex(ValueError, 'mask_image'):
                    self.composite(base, layer, 1)

    def test_wind_bends_original_branch_from_fixed_attachment(self):
        base = Image.new('RGBA', (42, 42), (116, 102, 72, 255))
        for y in range(8, 36):
            base.putpixel((16, y), (16, 12, 9, 255))
        layer = {
            'kind': 'wind', 'mask': [[16, 8], [16, 35], [17, 35], [17, 8]],
            'anchor': [16, 35], 'bend_from': [16, 8], 'sway_px': 5,
            'clean_offset': [8, 0], 'feather_px': 0,
        }
        bent = self.composite(base, layer, 3)
        self.assertEqual(bent.getpixel((16, 35)), base.getpixel((16, 35)))
        self.assertGreater(bent.getpixel((16, 9))[0], 100)
        self.assertLess(bent.getpixel((21, 9))[0], 45)
        self.assertEqual(bent.getpixel((3, 9)), base.getpixel((3, 9)))

    def test_water_highlight_moves_downstream_and_fades_at_wrap(self):
        base = Image.new('RGBA', (40, 30), (30, 42, 47, 255))
        layer = {
            'kind': 'water', 'mask': [[1, 1], [38, 1], [38, 28], [1, 28]],
            'amplitude_px': 0, 'cycles': 1, 'flow_px': [20, 0],
            'ripples': [{'center': [5, 10], 'length': 5}],
        }
        first = self.composite(base, layer, 3)
        second = self.composite(base, layer, 6)
        self.assertGreater(first.getpixel((10, 10))[0], 30)
        self.assertEqual(second.getpixel((10, 10)), base.getpixel((10, 10)))
        self.assertGreater(second.getpixel((15, 10))[0], 30)
        self.assertIsNone(render_layer(base, layer, 12, 12, self.recipe_dir))

    def test_wind_hole_preserves_fixed_foreground_over_a_moving_mask(self):
        base = Image.new('RGBA', (42, 42), (116, 102, 72, 255))
        for y in range(8, 36):
            base.putpixel((16, y), (16, 12, 9, 255))
            base.putpixel((19, y), (250, 238, 221, 255))
        layer = {
            'kind': 'wind', 'mask': [[16, 8], [16, 35], [22, 35], [22, 8]],
            'holes': [[[19, 7], [19, 36], [20, 36], [20, 7]]],
            'anchor': [16, 35], 'bend_from': [16, 8], 'sway_px': 5,
            'clean_offset': [8, 0], 'feather_px': 0,
        }
        bent = self.composite(base, layer, 3)
        self.assertEqual(bent.getpixel((19, 9)), base.getpixel((19, 9)))
        self.assertLess(bent.getpixel((21, 9))[0], 45)

    def test_fire_replaces_existing_tip_and_changes_while_anchor_remains_lit(self):
        base = Image.new('RGBA', (50, 50), (38, 31, 26, 255))
        base.putpixel((21, 12), (255, 0, 0, 255))
        layer = {
            'kind': 'fire', 'anchor': [25, 29], 'width': 11, 'height': 14,
            'source_mask': [[20, 10], [22, 10], [22, 15], [20, 15]],
            'clean_offset': [5, 0], 'glow_radius': 0, 'feather_px': 0,
        }
        first = self.composite(base, layer, 0)
        second = self.composite(base, layer, 3)
        self.assertEqual(first.getpixel((21, 12)), base.getpixel((21, 11)))
        self.assertGreater(first.getpixel((25, 28))[0], 100)
        self.assertGreater(second.getpixel((25, 28))[0], 100)
        self.assertNotEqual(first.tobytes(), second.tobytes())

    def test_fauna_uses_pose_files_tracks_motion_and_clips_at_scene_edges(self):
        base = Image.new('RGBA', (60, 40), (120, 100, 70, 255))
        for pose, color in enumerate(((0, 0, 0, 255), (240, 0, 0, 255))):
            Image.new('RGBA', (9, 9), color).save(self.recipe_dir / f'pose-{pose}.png')
        layer = {
            'kind': 'fauna', 'sprites': ['pose-0.png', 'pose-1.png'],
            'path': [[0, 20], [48, 20]], 'active': [0.25, 0.75],
            'flap_cycles': 1,
        }
        self.assertIsNone(render_layer(base, layer, 0, 12, self.recipe_dir))
        entered = self.composite(base, layer, 3)
        passed = self.composite(base, layer, 6)
        self.assertEqual(entered.getpixel((0, 20)), (0, 0, 0, 255))
        self.assertEqual(passed.getpixel((24, 20)), (240, 0, 0, 255))
        self.assertEqual(passed.getpixel((0, 20)), base.getpixel((0, 20)))
        self.assertIsNone(render_layer(base, layer, 9, 12, self.recipe_dir))

    def test_layer_rejects_unsupported_kind(self):
        base = Image.new('RGBA', (10, 10))
        with self.assertRaisesRegex(ValueError, 'rain'):
            render_layer(base, {'kind': 'rain'}, 0, 12, self.recipe_dir)


if __name__ == '__main__':
    unittest.main()
