from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

import background_export
from background_motion_review import review_scene


FRAME_MS = 80
BLACK = (0, 0, 0)
RED = (160, 0, 0)
GREEN = (0, 160, 0)


class SceneFixture:
    def __init__(self, directory, *, base_alpha=255):
        self.root = Path(directory)
        self.size = (7, 4)
        self.layers = []
        Image.new("RGBA", self.size, (*BLACK, base_alpha)).save(self.root / "fondo.png")

    def layer(self, identifier, samples, point=(1, 1), *, kind="wind", playback="loop", blend="source-over"):
        timeline = []
        for i, sample in enumerate(samples):
            if sample is None:
                timeline.append(None)
                continue
            patch = sample if isinstance(sample, Image.Image) else Image.new("RGBA", (1, 1), sample)
            file = f"{identifier}-{i}.png"
            patch.save(self.root / file)
            timeline.append({"file": file, "x": point[0], "y": point[1]})
        self.layers.append({"id": identifier, "kind": kind, "playback": playback, "blend": blend,
                            "order": len(self.layers), "frames": timeline})

    def manifest(self):
        (self.root / "escena.json").write_text(json.dumps({
            "schema": "tower_background_v1", "width": self.size[0], "height": self.size[1],
            "frames": len(self.layers[0]["frames"]), "frame_ms": FRAME_MS, "fauna_variant": "aves",
            "layers": self.layers,
        }), encoding="utf-8")

    def gif(self, frames, name="ambiente.gif", durations=None):
        colors = sorted({BLACK, *(color for frame in frames for color in frame.values())})
        palette = [value for color in colors for value in color]
        output = []
        for frame in frames:
            image = Image.new("P", self.size, colors.index(BLACK))
            image.putpalette(palette + [0] * (768 - len(palette)))
            for point, color in frame.items():
                image.putpixel(point, colors.index(color))
            output.append(image)
        output[0].save(self.root / name, save_all=True, append_images=output[1:],
                       loop=0, duration=durations or FRAME_MS, optimize=False)

    def review(self):
        self.manifest()
        return review_scene(self.root)


class BackgroundMotionReviewTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.fixture = SceneFixture(workspace.name)

    def test_binary_protection_catches_expected_color_and_closure(self):
        scene = self.fixture
        scene.layer("grass", [RED, GREEN])
        scene.gif([{(1, 1): RED}, {(1, 1): GREEN}])
        self.assertEqual(scene.review()["status"], "passed")
        path = scene.root / "mask.png"
        mask = Image.new("L", scene.size)
        mask.putpixel((0, 0), 255)
        mask.save(path)
        self.assertEqual(review_scene(scene.root, path)["status"], "passed")
        mask.putpixel((1, 1), 255)
        mask.save(path)
        report = review_scene(scene.root, path)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["variants"]["ambiente.gif"]["protected"],
                         dict(pixels=1, bbox=(1, 1, 2, 2), first_transition=[0, 1], closure_pixels=1))
        for invalid in (Image.new("L", (2, 3)), Image.new("L", scene.size, 128), mask.convert("RGB")):
            invalid.save(path)
            with self.assertRaises(ValueError):
                review_scene(scene.root, path)

    def test_jump_periodic_and_inactive(self):
        for values, status in (([0, 40, 80, 120], "review"), ([0, 40, 80, 40], "periodic")):
            scene = self.fixture
            scene.layers.clear()
            colors = [(v, 0, 0) for v in values]
            scene.layer("fog", colors)
            scene.layer("quiet", [GREEN]*4, (2, 1))
            scene.gif([{(1, 1): c, (2, 1): GREEN} for c in colors])
            layers = scene.review()["variants"]["ambiente.gif"]["layers"]
            self.assertEqual(layers["quiet"]["continuity"]["status"], "inactive")
            self.assertEqual(layers["fog"]["continuity"]["status"], status)
            self.assertEqual(layers["fog"]["continuity"]["transition"], [3, 0])
            self.assertEqual(layers["fog"]["continuity"]["ratios"]["rgb_sum"], values[-1]/40)

    def test_palette_can_erase_one_layer_while_the_other_still_moves(self):
        self.fixture.layer("low-contrast", [(28, 28, 28, 255), (29, 29, 29, 255)])
        self.fixture.layer("flame", [(*BLACK, 255), (*RED, 255)], (5, 2))
        self.fixture.gif([{(1, 1): (28, 28, 28)}, {(1, 1): (28, 28, 28), (5, 2): RED}])
        report = self.fixture.review()
        motion = report["variants"]["ambiente.gif"]["layers"]
        self.assertEqual(motion["low-contrast"]["status"], "lost_in_gif")
        self.assertEqual(motion["low-contrast"]["expected_exclusive_pixel_transitions"], 2)
        self.assertEqual(motion["low-contrast"]["decoded_exclusive_pixel_transitions"], 0)
        self.assertEqual(motion["flame"]["status"], "visible")
        self.assertEqual(report["status"], "failed")

    def test_actual_shared_change_does_not_prove_either_layer(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.layer("flicker", [(*BLACK, 128), (*RED, 128)])
        self.fixture.gif([{}, {(1, 1): RED}])
        report = self.fixture.review()
        motion = report["variants"]["ambiente.gif"]["layers"]
        for name in ("flow", "flicker"):
            self.assertEqual(motion[name]["status"], "shared_only")
            self.assertEqual(motion[name]["decoded_exclusive_pixel_transitions"], 0)
            self.assertEqual(motion[name]["decoded_shared_pixel_transitions"], 2)
        self.assertEqual(report["status"], "review")

    def test_layer_hidden_by_opaque_sibling_cannot_inherit_siblings_motion(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.layer("floor", [(*BLACK, 255), (*GREEN, 255)])
        self.fixture.gif([{}, {(1, 1): GREEN}])
        motion = self.fixture.review()["variants"]["ambiente.gif"]["layers"]
        self.assertEqual(motion["flow"]["status"], "not_visible_in_composite")
        self.assertEqual(motion["flow"]["rgba_pixel_transitions"], 2)
        self.assertEqual(motion["floor"]["status"], "visible")

    def test_overlap_at_different_transitions_can_have_exclusive_evidence(self):
        self.fixture.layer("under", [(*BLACK, 255), (*RED, 255), (*RED, 255), (*RED, 255)])
        self.fixture.layer("surface", [(*BLACK, 128), (*BLACK, 128), (*GREEN, 128), (*BLACK, 128)])
        self.fixture.gif([{}, {(1, 1): (80, 0, 0)}, {(1, 1): (80, 80, 0)}, {(1, 1): (80, 0, 0)}])
        motion = self.fixture.review()["variants"]["ambiente.gif"]["layers"]
        self.assertEqual(motion["under"]["decoded_exclusive_pixel_transitions"], 2)
        self.assertEqual(motion["surface"]["decoded_exclusive_pixel_transitions"], 2)
        self.assertEqual(motion["surface"]["decoded_shared_pixel_transitions"], 0)

    def test_negative_crop_offsets_and_legacy_matte_use_visible_source_pixels(self):
        fixture = SceneFixture(self.fixture.root, base_alpha=128)
        old = Image.new("RGBA", (2, 1), (*BLACK, 255))
        moved = Image.new("RGBA", (2, 1), (*RED, 255))
        fixture.layer("water", [old, moved], (-1, 1), kind="water", blend="source-atop")
        fixture.gif([{}, {(0, 1): (80, 0, 0)}])
        preview = fixture.review()["variants"]["ambiente.gif"]
        self.assertEqual(preview["layers"]["water"]["status"], "visible")
        self.assertEqual(preview["layers"]["water"]["rgba_pixel_transitions"], 2)
        self.assertEqual(preview["unexpected_changed_pixel_transitions"], 0)

    def test_reused_sprite_is_tracked_at_its_world_position(self):
        self.fixture.layer("boat", [(*RED, 255), (*RED, 255)], (0, 1))
        frames = self.fixture.layers[0]["frames"]
        frames[1]["file"] = frames[0]["file"]
        frames[1]["x"] = 4
        self.fixture.gif([{(0, 1): RED}, {(4, 1): RED}])
        boat = self.fixture.review()["variants"]["ambiente.gif"]["layers"]["boat"]
        self.assertEqual(boat["decoded_exclusive_pixel_transitions"], 4)
        self.assertEqual(boat["seam"]["decoded_exclusive_pixels"], 2)

    def test_fauna_is_checked_in_its_own_variant_and_seam_is_counted(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.layer("bird", [None, (*GREEN, 255)], (5, 2), kind="fauna", playback="event")
        self.fixture.gif([{}, {(1, 1): RED}])
        self.fixture.gif([{}, {(1, 1): RED, (5, 2): GREEN}], "ambiente-con-aves.gif")
        report = self.fixture.review()
        ambient = report["variants"]["ambiente.gif"]
        birds = report["variants"]["ambiente-con-aves.gif"]
        self.assertNotIn("bird", ambient["layers"])
        self.assertEqual(birds["layers"]["bird"]["status"], "visible")
        self.assertEqual(birds["layers"]["bird"]["seam"]["decoded_exclusive_pixels"], 1)
        self.assertEqual(birds["seam"]["decoded_changed_pixels"], 2)
        self.assertEqual(report["fauna_variant_comparison"]["unexpected_different_pixel_frames"], 0)

    def test_fauna_variant_detects_a_static_color_change_outside_fauna(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.layer("bird", [None, (*GREEN, 255)], (5, 2), kind="fauna", playback="event")
        self.fixture.gif([{}, {(1, 1): RED}])
        self.fixture.gif([{(6, 3): GREEN}, {(1, 1): RED, (5, 2): GREEN, (6, 3): GREEN}],
                         "ambiente-con-aves.gif")
        report = self.fixture.review()
        self.assertEqual(report["variants"]["ambiente-con-aves.gif"]["unexpected_changed_pixels"], 0)
        self.assertEqual(report["fauna_variant_comparison"]["unexpected_different_pixel_frames"], 2)
        self.assertEqual(report["status"], "failed")

    def test_cli_and_exporter_reject_an_ambient_copy_even_under_a_moving_one_pixel_bird(self):
        water = [Image.new("RGBA", (2, 1), (*color, 255)) for color in (BLACK, RED)]
        self.fixture.layer("agua", water)
        self.fixture.layer("ave", [(*GREEN, 255), (0, 0, 160, 255)], kind="fauna", playback="event")
        self.fixture.manifest()
        self.fixture.gif([{}, {(1, 1): RED, (2, 1): RED}])
        self.fixture.gif([{(1, 1): GREEN}, {(1, 1): (0, 0, 160), (2, 1): RED}], "ambiente-con-aves.gif")
        root = self.fixture.root
        ambient, fauna = root / "ambiente.gif", root / "ambiente-con-aves.gif"
        scene = background_export.load_scene(root)
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate):
                if duplicate:
                    fauna.write_bytes(ambient.read_bytes())
                    with self.assertRaisesRegex(RuntimeError, "lost visible fauna"):
                        background_export._verify_gifs(scene, ambient, fauna)
                result = subprocess.run(
                    [sys.executable, "-B", str(Path(__file__).with_name("background_motion_review.py")), str(root)],
                    capture_output=True, text=True, encoding="utf-8", timeout=15)
                self.assertEqual(result.returncode, int(duplicate), result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["status"], "failed" if duplicate else "passed")
                bird = report["variants"][fauna.name]["layers"]["ave"]
                self.assertEqual(bird["status"], "lost_in_gif" if duplicate else "visible")
                self.assertEqual(bird["decoded_exclusive_pixel_transitions"], 0 if duplicate else 2)
                self.assertEqual(bird["seam"]["decoded_exclusive_pixels"], 0 if duplicate else 1)
                counts = report["fauna_variant_comparison"]["tracks"]["ave"]
                self.assertEqual(counts["source_visible_pixel_frames"], 2)
                self.assertEqual(counts["decoded_visible_pixel_frames"], 0 if duplicate else 2)

    def test_one_visible_track_cannot_mask_a_missing_sibling_on_the_same_moving_water(self):
        water = [Image.new("RGBA", (3, 1), (*color, 255)) for color in (BLACK, RED)]
        self.fixture.layer("agua", water)
        for x in (1, 2):
            self.fixture.layer("ave" + str(x), [(*GREEN, 255), (0, 0, 160, 255)], (x, 1),
                               kind="fauna", playback="event")
        self.fixture.gif([{}, {(1, 1): RED, (2, 1): RED, (3, 1): RED}])
        self.fixture.gif([{(1, 1): GREEN}, {(1, 1): (0, 0, 160), (2, 1): RED, (3, 1): RED}],
                         "ambiente-con-aves.gif")
        report = self.fixture.review()
        birds = report["variants"]["ambiente-con-aves.gif"]
        self.assertEqual(birds["status"], "failed")
        self.assertEqual(birds["layers"]["ave1"]["status"], "visible")
        self.assertEqual(birds["layers"]["ave2"]["status"], "lost_in_gif")

    def test_palette_can_drop_part_of_a_visible_bird(self):
        self.fixture.layer("agua", [(*BLACK, 255), (*RED, 255)])
        self.fixture.layer("ave", [(1, 1, 1, 255), (*GREEN, 255)], (3, 1), kind="fauna", playback="event")
        self.fixture.gif([{}, {(1, 1): RED}])
        self.fixture.gif([{}, {(1, 1): RED, (3, 1): GREEN}], "ambiente-con-aves.gif")
        result = self.fixture.review()
        self.assertEqual(result["status"], "passed")
        counts = result["fauna_variant_comparison"]["tracks"]["ave"]
        self.assertEqual(counts["source_visible_pixel_frames"], 2)
        self.assertEqual(counts["decoded_visible_pixel_frames"], 1)

    def test_water_alone_does_not_prove_a_fauna_transition_between_two_missing_frames(self):
        water = [Image.new("RGBA", (2, 1), (*color, 255)) for color in (BLACK, RED, BLACK, RED)]
        self.fixture.layer("agua", water)
        blue = (0, 0, 160)
        self.fixture.layer("ave", [(*c, 255) for c in (GREEN, blue, GREEN, blue)],
                           kind="fauna", playback="event")
        self.fixture.gif([{}, {(1, 1): RED, (2, 1): RED}, {}, {(1, 1): RED, (2, 1): RED}])
        self.fixture.gif([{(1, 1): GREEN}, {(1, 1): RED, (2, 1): RED}, {}, {(1, 1): blue, (2, 1): RED}],
                         "ambiente-con-aves.gif")
        report = self.fixture.review()
        bird = report["variants"]["ambiente-con-aves.gif"]["layers"]["ave"]
        self.assertEqual(bird["expected_exclusive_pixel_transitions"], 4)
        self.assertEqual(bird["decoded_exclusive_pixel_transitions"], 3)

    def test_detects_unexplained_pixels_and_bad_frame_timing(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.gif([{}, {(1, 1): RED, (6, 3): GREEN}], durations=[80, 100])
        preview = self.fixture.review()["variants"]["ambiente.gif"]
        self.assertEqual(preview["unexpected_changed_pixel_transitions"], 2)
        self.assertEqual(preview["unexpected_changed_pixels"], 1)
        self.assertEqual(preview["duration_mismatches"], [{"frame": 1, "duration_ms": 100}])
        self.assertEqual(preview["seam"]["unexpected_changed_pixels"], 1)

    def test_cli_writes_a_standalone_json_report(self):
        self.fixture.layer("flow", [(*BLACK, 255), (*RED, 255)])
        self.fixture.gif([{}, {(1, 1): RED}])
        self.fixture.manifest()
        script = Path(__file__).with_name("background_motion_review.py")
        output = self.fixture.root / "report.json"
        result = subprocess.run([sys.executable, "-B", str(script), str(self.fixture.root), "--output", str(output)],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "passed")
        gif = self.fixture.root / "ambiente.gif"
        self.assertEqual(report["variants"][gif.name]["gif_sha256"], sha256(gif.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
