import unittest

import numpy as np
from PIL import Image, ImageDraw

from background_wind import render_wind


def wood_fixture():
    sprite = Image.new("RGBA", (104, 112))
    draw = ImageDraw.Draw(sprite)
    draw.line([(50, 106), (50, 48), (23, 17)], fill="#68452f", width=9)
    draw.line([(49, 49), (77, 17)], fill="#68452f", width=7)
    draw.rectangle((47, 80, 53, 84), fill="#ffff00")
    draw.rectangle((17, 12, 25, 20), fill="#ff0000")
    draw.rectangle((75, 12, 83, 20), fill="#0000ff")
    wind = {"material": "wood", "root": [50, 105], "tip": [50, 14],
            "amplitude_px": 18, "direction": [1, 0], "cycles": 1,
            "phase": 0, "weight": 0.35}
    return sprite, wind


def cloth_fixture():
    sprite = Image.new("RGBA", (84, 84))
    draw = ImageDraw.Draw(sprite)
    draw.rectangle((9, 8, 74, 10), fill="#feab5d")
    draw.polygon([(12, 11), (71, 11), (71, 73), (42, 67), (12, 73)], fill="#a14d39")
    draw.rectangle((19, 55, 29, 62), fill="#ff0000")
    draw.rectangle((54, 55, 64, 62), fill="#0000ff")
    wind = {"material": "cloth", "root": [42, 8], "tip": [42, 73],
            "amplitude_px": 15, "direction": [1, 0], "cycles": 1,
            "phase": 0, "weight": 0.20}
    return sprite, wind


def hanging_banner():
    sprite = Image.new("RGBA", (104, 122))
    draw = ImageDraw.Draw(sprite)
    left, right = (28, 15), (76, 27)
    draw.polygon([left, right, (77, 104), (58, 99), (28, 105)], fill="#734a37")
    draw.line([left, right], fill="#d09262", width=3)
    for y, color in [(38, "red"), (61, "blue"), (91, "yellow")]:
        draw.rectangle((49, y - 2, 53, y + 2), fill=color)
    wind = {"material": "cloth", "root": [52, 21], "tip": [52, 104],
            "attachment_edge": [left, right], "amplitude_px": 14, "weight": 0.42}
    return sprite, wind


def canvas_pixels(frame, size):
    image, dx, dy = frame
    canvas = Image.new("RGBA", size)
    canvas.paste(image, (dx, dy))
    return np.asarray(canvas)


def marker_x(frame, color):
    image, dx, _ = frame
    pixels = np.asarray(image)
    if color == "red":
        marker = (pixels[..., 0] > 180) & (pixels[..., 1] < 45) & (pixels[..., 2] < 45)
    elif color == "blue":
        marker = (pixels[..., 2] > 180) & (pixels[..., 0] < 45) & (pixels[..., 1] < 45)
    else:
        marker = (pixels[..., 0] > 180) & (pixels[..., 1] > 180) & (pixels[..., 2] < 45)
    _, x = np.nonzero(marker & (pixels[..., 3] > 100))
    assert x.size, "tracking marker disappeared"
    return float(x.mean()) + dx


class BackgroundWindTests(unittest.TestCase):
    def test_nonpositive_amplitude_is_invalid(self):
        sprite, wind = cloth_fixture()
        with self.assertRaisesRegex(ValueError, "amplitude_px"):
            render_wind(sprite, dict(wind, amplitude_px=0), 0, 24)

    def test_fractional_cycles_are_invalid(self):
        sprite, wind = wood_fixture()
        with self.assertRaisesRegex(ValueError, "cycles"):
            render_wind(sprite, dict(wind, cycles=1.5), 0, 24)

    def test_wood_roots_are_pixel_stable_and_upper_branches_travel(self):
        sprite, wind = wood_fixture()
        original = np.asarray(sprite)
        frames = [render_wind(sprite, wind, i, 32) for i in range(32)]
        for frame in frames:
            np.testing.assert_array_equal(canvas_pixels(frame, sprite.size)[95:], original[95:])
        upper_span = np.ptp([marker_x(frame, "red") for frame in frames])
        trunk_span = np.ptp([marker_x(frame, "yellow") for frame in frames])
        self.assertGreater(upper_span, 15)
        self.assertLess(trunk_span, upper_span / 4)

    def test_wood_branches_have_relative_motion_and_inertia(self):
        sprite, wind = wood_fixture()
        frames = [render_wind(sprite, wind, i, 48) for i in range(48)]
        red_x = np.array([marker_x(frame, "red") for frame in frames])
        blue_x = np.array([marker_x(frame, "blue") for frame in frames])
        trunk_x = np.array([marker_x(frame, "yellow") for frame in frames])
        self.assertGreaterEqual(abs(int(red_x.argmax()) - int(blue_x.argmax())), 2)
        self.assertGreater(np.ptp(blue_x - red_x), 3)
        self.assertLess(int(trunk_x.argmax()), int(blue_x.argmax()))

    def test_heavier_wood_has_less_travel(self):
        sprite, wind = wood_fixture()
        light = [marker_x(render_wind(sprite, dict(wind, weight=0.05), i, 24), "red") for i in range(24)]
        heavy = [marker_x(render_wind(sprite, dict(wind, weight=0.9), i, 24), "red") for i in range(24)]
        self.assertLess(np.ptp(heavy), np.ptp(light) * 0.8)

    def test_cloth_pins_the_full_bar_and_propagates_fold_motion(self):
        sprite, wind = cloth_fixture()
        original = np.asarray(sprite)
        frames = [render_wind(sprite, wind, i, 48) for i in range(48)]
        for frame in frames:
            np.testing.assert_array_equal(canvas_pixels(frame, sprite.size)[8:11], original[8:11])
        red_x = np.array([marker_x(frame, "red") for frame in frames])
        blue_x = np.array([marker_x(frame, "blue") for frame in frames])
        self.assertGreater(np.ptp(red_x), 8)
        self.assertGreater(np.ptp(blue_x - red_x), 4)

    def test_cloth_folds_change_lighting_without_recoloring_wood(self):
        sprite = Image.new("RGBA", (64, 84), (160, 80, 40, 255))
        wind = {"root": [32, 4], "tip": [32, 71], "amplitude_px": 15}
        wood = []
        cloth = []
        for i in range(24):
            for material, colors in [("wood", wood), ("cloth", cloth)]:
                frame = render_wind(sprite, dict(wind, material=material), i, 24)
                colors.append(canvas_pixels(frame, sprite.size)[48, 31, 0])
        self.assertLessEqual(np.ptp(wood), 3)
        self.assertGreater(np.ptp(cloth), 7)
        self.assertLess(np.ptp(cloth), 35)

    def test_the_actual_sloping_attachment_is_fixed_across_its_width(self):
        sprite, wind = hanging_banner()
        rows, cols = np.indices((sprite.height, sprite.width))
        seam = 15 + (cols - 28) * 0.25
        attachment = (cols >= 28) & (cols <= 76) & (rows <= seam + 0.5)
        original = np.asarray(sprite)
        for index in range(32):
            frame = canvas_pixels(render_wind(sprite, wind, index, 32), sprite.size)
            np.testing.assert_array_equal(frame[attachment], original[attachment])

    def test_a_fold_moves_upper_middle_and_lower_fabric_in_sequence(self):
        sprite, wind = hanging_banner()
        count = 48
        frames = [render_wind(sprite, wind, i, count) for i in range(count)]
        tracks = np.array([[marker_x(frame, color) for frame in frames]
                           for color in ("red", "blue", "yellow")])
        upper, middle, lower = np.ptp(tracks, axis=1)
        self.assertGreater(lower, 10)
        self.assertGreater(upper, lower * 0.26)
        self.assertGreater(middle, lower * 0.58)
        self.assertLess(upper, middle)
        self.assertLess(middle, lower)
        phase = np.angle(np.fft.rfft(tracks, axis=1)[:, 1])
        delays = (phase[:-1] - phase[1:]) % (2 * np.pi) / (2 * np.pi)
        self.assertTrue(np.all((delays > 0.035) & (delays < 0.28)), delays)
        first = render_wind(sprite, wind, 0, count)
        repeated = render_wind(sprite, wind, count, count)
        self.assertEqual(first[1:], repeated[1:])
        self.assertEqual(first[0].tobytes(), repeated[0].tobytes())

    def test_attachment_edge_must_span_the_fabric_across_its_hanging_axis(self):
        sprite, wind = hanging_banner()
        for edge in ([], [[52, 21], [52, 49]], [[28, 14], [float("nan"), 25]]):
            with self.subTest(edge=edge), self.assertRaisesRegex(ValueError, "attachment_edge"):
                render_wind(sprite, dict(wind, attachment_edge=edge), 0, 24)

    def test_short_free_panel_limits_the_stroke_by_the_distance_from_seam_to_tip(self):
        sprite, wind = hanging_banner()
        wind.update(root=[52, 20], tip=[52, 105], attachment_edge=[[28, 88], [76, 92]])
        free_length = 15
        expected = render_wind(sprite, dict(wind, amplitude_px=0.28 * free_length), 3, 24)
        actual = render_wind(sprite, dict(wind, amplitude_px=500), 3, 24)
        self.assertEqual(actual[1:], expected[1:])
        self.assertEqual(actual[0].tobytes(), expected[0].tobytes())

    def test_warp_wraps_exactly_and_uses_a_contiguous_last_to_first_step(self):
        for fixture in (wood_fixture, cloth_fixture):
            sprite, wind = fixture()
            for cycles in (1, 2):
                with self.subTest(material=wind["material"], cycles=cycles):
                    wind["cycles"] = cycles
                    frames = [render_wind(sprite, wind, i, 32) for i in range(33)]
                    self.assertEqual(frames[0][1:], frames[32][1:])
                    self.assertEqual(frames[0][0].tobytes(), frames[32][0].tobytes())
                    points = np.array([marker_x(frame, "red") for frame in frames])
                    self.assertLessEqual(abs(points[0] - points[31]), np.max(np.abs(np.diff(points[:32]))) + 1)
                    self.assertTrue(np.any(np.diff(points[:32])))

    def test_output_includes_a_transparent_halo_and_ignores_hidden_rgb(self):
        sprite = Image.new("RGBA", (55, 57), (0, 255, 0, 0))
        ImageDraw.Draw(sprite).line([(8, 56), (8, 0)], fill=(200, 0, 0, 255), width=7)
        wind = {"material": "wood", "root": [8, 56], "tip": [8, 0], "amplitude_px": 19}
        frames = [render_wind(sprite, wind, i, 24) for i in range(24)]
        self.assertTrue(any(dx + image.getbbox()[0] < 0 for image, dx, _ in frames))
        for image, _, _ in frames:
            x0, y0, x1, y1 = image.getbbox()
            self.assertGreater(x0, 0)
            self.assertGreater(y0, 0)
            self.assertLess(x1, image.width)
            self.assertLess(y1, image.height)
            pixels = np.asarray(image)
            np.testing.assert_array_equal(pixels[..., 1], 0)
            np.testing.assert_array_equal(pixels[..., 0][pixels[..., 3] > 0], 200)
            np.testing.assert_array_equal(pixels[..., :3][pixels[..., 3] == 0], 0)

    def test_horizontal_wood_uses_its_local_axis(self):
        sprite, wind = wood_fixture()
        sprite = sprite.transpose(Image.Transpose.ROTATE_90)
        wind = dict(wind, root=[105, 53], tip=[14, 53], direction=[0, -1])
        original = np.asarray(sprite)
        extrema = []
        for i in (0, 8, 16, 24):
            pixels = canvas_pixels(render_wind(sprite, wind, i, 32), sprite.size)
            np.testing.assert_array_equal(pixels[:, 95:], original[:, 95:])
            marker = (pixels[..., 0] > 180) & (pixels[..., 1] < 45) & (pixels[..., 2] < 45)
            extrema.append(np.flatnonzero(np.any(marker & (pixels[..., 3] > 100), axis=1)).mean())
        self.assertGreater(np.ptp(extrema), 12)


if __name__ == "__main__":
    unittest.main()
