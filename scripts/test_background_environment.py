import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image, ImageDraw

from background_effects import render_layer
from background_scene import build, validate_layers
from background_wind import render_wind
from test_background_wind import canvas_pixels, hanging_banner, marker_x, wood_fixture


def with_wind(layers, direction=(-1, 0), intensity=0.8, cycles=1):
    return validate_layers({"layers": layers, "environment": {"wind": {
        "direction": list(direction), "intensity": intensity, "cycles": cycles}}}, False)


def scenery(wind):
    return {"id": "branch", "kind": "scenery", "plane": "foreground", "ground_y": 70,
            "image": "branch.png", "origin": [6, 7], "wind": wind}


def map_fixture():
    base = Image.new("RGBA", (68, 50), (18, 37, 63, 255))
    draw = ImageDraw.Draw(base)
    draw.rectangle((18, 10, 23, 30), fill=(70, 45, 31, 255))
    draw.rectangle((18, 10, 23, 13), fill=(255, 0, 0, 255))
    draw.line([(37, 18), (48, 21), (56, 39)], fill=(59, 87, 103, 255), width=3)
    branch = {"id": "branch-mask", "kind": "wind", "mask": [[17, 9], [24, 9], [24, 31], [17, 31]],
              "anchor": [20, 30], "bend_from": [20, 10], "clean_offset": [18, 0],
              "sway_px": 6, "feather_px": 0}
    water = {"id": "canal", "kind": "water", "mask": [[32, 9], [63, 9], [63, 42], [32, 42]],
             "flow_px": [5, 1], "amplitude_px": 1, "ripples": [{"center": [40, 12]}]}
    return base, branch, water


def masked_tip(base, layer, index, count):
    canvas = base.copy()
    result = render_layer(base, layer, index, count, Path("."))
    if result is not None:
        patch, x, y = result
        canvas.alpha_composite(patch, (x, y))
    pixels = np.asarray(canvas)
    ys, xs = np.nonzero((pixels[..., 0] >= 220) & (pixels[..., 1] < 30))
    assert xs.size, "tracking marker disappeared"
    return np.array([xs.mean(), ys.mean()])


class BackgroundEnvironmentTests(unittest.TestCase):
    def test_validates_shared_wind_before_rendering(self):
        _, branch, _ = map_fixture()
        good = {"direction": [-1, 0], "intensity": 0.6, "cycles": 2}
        for key, value in [("direction", [0, 0]), ("direction", [1, True]),
                           ("direction", [1, float("inf")]), ("direction", [1]),
                           ("intensity", -0.1), ("intensity", 1.1), ("intensity", True),
                           ("intensity", float("nan")), ("cycles", 0), ("cycles", 1.5),
                           ("cycles", True)]:
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, f"wind.{key}"):
                validate_layers({"layers": [branch], "environment": {"wind": dict(good, **{key: value})}},
                                False)

    def test_inverting_direction_reverses_real_wood_and_cloth_deflection(self):
        count = 48
        for fixture in (wood_fixture, hanging_banner):
            sprite, wind = fixture()
            rest = marker_x((sprite, 0, 0), "red")
            for sign in (-1, 1):
                with self.subTest(material=wind["material"], sign=sign):
                    selected = with_wind([scenery(wind)], (sign * 4, 0))[0]["wind"]
                    track = np.array([sign * (marker_x(render_wind(sprite, selected, i, count), "red") - rest)
                                      for i in range(count)])
                    self.assertGreater(track.max(), 2)
                    self.assertGreater(track.mean(), 1)
                    self.assertGreaterEqual(track.min(), -0.3)
                    first = render_wind(sprite, selected, 0, count)
                    repeated = render_wind(sprite, selected, count, count)
                    self.assertEqual(first[1:], repeated[1:])
                    self.assertEqual(first[0].tobytes(), repeated[0].tobytes())

    def test_intensity_scales_cloth_travel_and_keeps_the_seam(self):
        sprite, wind = hanging_banner()
        count = 48
        rest = marker_x((sprite, 0, 0), "yellow")
        peaks = []
        for intensity in (0.5, 1):
            selected = with_wind([scenery(wind)], (1, 0), intensity)[0]["wind"]
            frames = [render_wind(sprite, selected, i, count) for i in range(count)]
            peaks.append(max(marker_x(patch, "yellow") for patch in frames) - rest)
            rows, cols = np.indices((sprite.height, sprite.width))
            seam = 15 + (cols - 28) * 0.25
            pin = (cols >= 28) & (cols <= 76) & (rows <= seam + 0.5)
            for frame in frames:
                np.testing.assert_array_equal(canvas_pixels(frame, sprite.size)[pin], np.asarray(sprite)[pin])
        self.assertGreater(peaks[0], 1)
        self.assertAlmostEqual(peaks[0] / peaks[1], 0.5, delta=0.12)

    def test_common_clock_overrides_old_local_cycles_and_direction(self):
        sprite, wind = hanging_banner()
        first, = with_wind([scenery(wind)], (1, 0), cycles=3)
        second, = with_wind([scenery(dict(wind, cycles=1, direction=[0, 2]))], (1, 0), cycles=3)
        tracks = []
        for i in range(24):
            a = render_wind(sprite, first["wind"], i, 24)
            b = render_wind(sprite, second["wind"], i, 24)
            self.assertEqual((a[1:], a[0].tobytes()), (b[1:], b[0].tobytes()))
            tracks.append(marker_x(a, "yellow"))
        np.testing.assert_array_equal(tracks[:8], tracks[8:16])
        np.testing.assert_array_equal(tracks[:8], tracks[16:])
        self.assertGreater(np.ptp(tracks[:8]), 3)

    def test_local_phase_only_offsets_a_small_part_of_the_shared_cycle(self):
        sprite, wind = hanging_banner()
        count = 48
        peaks = []
        for phase in (-0.4, 0.4):
            layer, = with_wind([scenery(dict(wind, phase=phase))], (1, 0))
            tracks = [marker_x(render_wind(sprite, layer["wind"], i, count), "yellow")
                      for i in range(count)]
            peaks.append(int(np.argmax(tracks)))
        self.assertLess(peaks[1], peaks[0])
        self.assertLessEqual(peaks[0] - peaks[1], 10)

    def test_masked_wind_uses_both_direction_components_and_does_not_change_water(self):
        base, branch, water = map_fixture()
        for direction in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            wind, current = with_wind([branch, water], direction)
            self.assertIs(current, water)
            rest = masked_tip(base, branch, 0, 24)
            tracks = np.array([masked_tip(base, wind, step, 24) for step in range(24)]) - rest
            with self.subTest(direction=direction):
                self.assertGreater(np.mean(tracks @ direction), 0.8)
                for i in range(24):
                    a = render_layer(base, current, i, 24, Path("."))
                    b = render_layer(base, water, i, 24, Path("."))
                    self.assertIsNotNone(a)
                    self.assertEqual((a[1:], a[0].tobytes()), (b[1:], b[0].tobytes()))

    def test_zero_intensity_publishes_both_layer_types_at_rest(self):
        base, branch, _ = map_fixture()
        sprite, wind = hanging_banner()
        expected = base.copy()
        expected.alpha_composite(sprite, (6, 7))
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / "map.png"
            base.save(source)
            sprite.save(folder / "branch.png")
            recipe = folder / "recipe.json"
            recipe.write_text(json.dumps({"layers": [branch, scenery(wind)], "environment": {"wind": {
                "direction": [-1, 0], "intensity": 0, "cycles": 1}}}), encoding="utf-8")
            package = build(source, recipe, folder / "game", frames=6, approved=True)
            manifest = json.loads((package / "escena.json").read_text(encoding="utf-8"))
            for layer in manifest["layers"]:
                self.assertEqual(layer["playback"], "static")
                self.assertEqual(layer["frames"], [layer["frames"][0]] * 6)
                self.assertIsNotNone(layer["frames"][0])
            from background_export import compose_frame, load_scene
            scene = load_scene(package)
            for index in range(scene.frames):
                self.assertEqual(compose_frame(scene, index).tobytes(), expected.tobytes())

    def test_recipe_without_environment_keeps_legacy_output(self):
        sprite, wind = hanging_banner()
        layer = scenery(wind)
        self.assertIs(validate_layers({"layers": [layer]}, False)[0], layer)
        legacy = hashlib.sha256()
        for i in (0, 7, 19):
            patch, x, y = render_wind(sprite, layer["wind"], i, 32)
            legacy.update(f"{patch.size}:{x}:{y}".encode("ascii"))
            legacy.update(patch.tobytes())
        self.assertEqual(legacy.hexdigest(), "0c9b91995da7c874961987f0364a31222855400dd7be5a524ff226e210a0da56")


if __name__ == "__main__":
    unittest.main()
