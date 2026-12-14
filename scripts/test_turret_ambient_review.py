import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from test_turret_workflow import fixture
from turret_demo import save_loop
import turret_ambient_review as review
import turret_workflow as workflow


class AmbientReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.spec = fixture(self.root)
        base = Image.new("RGBA", (24, 20))
        ImageDraw.Draw(base).rectangle((3, 5, 20, 17), fill="#453847")
        base.save(self.root / "base.png")
        self.detail = {"id": "banderín", "track": "tela", "moving": [5, 9, 12, 14],
                       "anchor": [4, 6, 8, 8]}
        self.spec["ambient_review"] = [self.detail]
        self.spec["ambient"] = [
            {"id": "tela", "plane": "front", "frame_ms": 90, "frames": ["a.png", "b.png"]},
        ]
        self.cloth("a.png", 6)
        self.cloth("b.png", 9)

    def cloth(self, name, free_x, knot_x=5):
        image = Image.new("RGBA", (24, 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle((knot_x, 6, knot_x+1, 7), fill="#e99a37")
        draw.rectangle((free_x, 10, free_x+1, 12), fill="#ff7128")
        image.save(self.root / name)

    def package(self):
        (self.root / "torreta.json").write_text(json.dumps(self.spec), encoding="utf-8")
        return workflow.load_package(self.root)

    def render(self, package, name):
        # Render the actual GIFs even for deliberately broken candidates; this
        # fixture supplies the observations to the auditor after publication.
        render_spec = {k: v for k, v in package.spec.items() if k != "ambient_review"}
        target = self.root / name
        workflow.demo(workflow.Package(render_spec, package.images), target)
        return target

    def test_real_gifs_give_native_movement_and_repeated_combat_evidence(self):
        package = self.package()
        result = review.review_ambient(package, self.render(package, "bueno"))
        self.assertTrue(result["passed"], result)
        detail, = result["observations"]
        self.assertEqual(detail["id"], "banderín")
        for name in ("reposo", "combate"):
            clip = detail[name]
            self.assertEqual(clip["moving_pixels_peak"], 12)
            self.assertEqual(clip["anchor_pixels_peak"], 0)
            self.assertGreaterEqual(clip["observed_transitions"], 2)
            self.assertTrue(clip["examples"])
            self.assertTrue(clip["passed"])
        self.assertGreaterEqual(detail["combate"]["non_release_transitions"], 2)

    def test_missing_inventory_is_an_explicit_failure_even_for_legacy_packages(self):
        del self.spec["ambient_review"]
        package = self.package()
        review.validate_ambient_review(package.spec)
        result = review.review_ambient(package, self.root)
        self.assertFalse(result["passed"])
        self.assertTrue(result["reasons"])
        package.spec["ambient_review"] = []
        self.assertFalse(review.review_ambient(package, self.root)["passed"])

    def test_malformed_or_unbound_observations_fail_validation(self):
        for invalid in ([], {}, [7], [self.detail, self.detail],
                        [dict(self.detail, track="inexistente")], [dict(self.detail, id=" ")],
                        [dict(self.detail, moving=[0, 0, 25, 1])],
                        [dict(self.detail, moving=[1, 1, 1, 4])],
                        [dict(self.detail, anchor=[0, False, 2, 3])],
                        [dict(self.detail, anchor=[0, 0, 2.5, 3])],
                        [dict(self.detail, anchor=[0, 1, 2])],
                        [dict(self.detail, min_pixels=False)], [dict(self.detail, min_pixels=0)],
                        [dict(self.detail, min_delta=256)], [dict(self.detail, min_delta=0)]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                review.validate_ambient_review(dict(self.spec, ambient_review=invalid))

    def test_regions_sharing_one_track_are_evaluated_independently(self):
        self.spec["ambient_review"].append(dict(self.detail, id="detalle fijo", moving=[4, 6, 8, 8]))
        package = self.package()
        result = review.review_ambient(package, self.render(package, "dos"))
        self.assertFalse(result["passed"])
        self.assertTrue(result["observations"][0]["combate"]["passed"])
        self.assertFalse(result["observations"][1]["combate"]["passed"])

    def test_animated_overlapping_track_cannot_supply_a_fixed_details_movement(self):
        self.spec["ambient"][0]["frames"] = ["a.png"]
        self.spec["ambient"].append({"id": "otro", "plane": "front", "frame_ms": 90,
                                     "frames": ["a.png", "b.png"]})
        package = self.package()
        result = review.review_ambient(package, self.render(package, "ajeno"))
        self.assertFalse(result["passed"])
        detail, = result["observations"]
        for name in ("reposo", "combate"):
            self.assertEqual(detail[name]["observed_transitions"], 0)
            self.assertEqual(detail[name]["anchor_pixels_peak"], 0)

    def test_moving_anchor_is_reported_with_the_frame_and_native_pixel_count(self):
        self.cloth("b.png", 9, knot_x=6)
        package = self.package()
        result = review.review_ambient(package, self.render(package, "vibra"))
        self.assertFalse(result["passed"])
        detail, = result["observations"]
        for name in ("reposo", "combate"):
            clip = detail[name]
            self.assertGreater(clip["observed_transitions"], 0)
            self.assertEqual(clip["anchor_pixels_peak"], 4)
            self.assertTrue(any(example["anchor_pixels"] for example in clip["examples"]))
        self.assertTrue(any("cuadros 2 y 3" in reason for reason in detail["reposo"]["reasons"]))

    def test_crossing_enemy_does_not_make_the_mount_vibrate(self):
        self.detail["anchor"] = [10, 15, 14, 18]
        package = self.package()
        demo = self.render(package, "cruce")
        trace = json.loads((demo / "recorrido.json").read_text(encoding="utf-8"))
        origin, scale = trace["tower_origin_on_canvas"], trace["combat_display_scale"]
        center = tuple(int((p+off+.5)*scale) for p, off in zip((12, 16), origin))
        colors = set()
        with Image.open(demo / "combate.gif") as gif:
            for i, row in enumerate(trace["frames"]):
                if row["depth"] == "front" and not row["flight"]:
                    gif.seek(i)
                    colors.add(gif.convert("RGB").getpixel(center))
        self.assertGreater(len(colors), 1, "el enemigo debe cruzar el punto de control")
        clip = review.review_ambient(package, demo)["observations"][0]["combate"]
        self.assertTrue(clip["passed"], clip)
        self.assertEqual(clip["anchor_pixels_peak"], 0)

    def test_one_flickering_pixel_requires_an_explicit_small_detail_threshold(self):
        with Image.open(self.root / "a.png") as initial:
            frame = initial.copy()
        frame.putpixel((5, 10), (255, 255, 255, 255))
        frame.save(self.root / "b.png")
        package = self.package()
        demo = self.render(package, "punto")
        result = review.review_ambient(package, demo)
        self.assertFalse(result["passed"])
        detail, = result["observations"]
        self.assertEqual((detail["min_pixels"], detail["min_delta"]), (2, 8))
        self.assertEqual(detail["reposo"]["perceptible_pixels_peak"], 1)
        package.spec["ambient_review"][0]["min_pixels"] = 1
        self.assertTrue(review.review_ambient(package, demo)["passed"])

    def test_faint_brightness_change_is_measured_but_needs_an_explicit_lower_contrast(self):
        for name, red in (("a.png", 200), ("b.png", 207)):
            art = Image.new("RGBA", (24, 20))
            ImageDraw.Draw(art).rectangle((7, 10, 10, 12), fill=(red, 64, 64, 255))
            art.save(self.root / name)
        package = self.package()
        demo = self.render(package, "sutil")
        detail, = review.review_ambient(package, demo)["observations"]
        self.assertFalse(detail["passed"])
        self.assertEqual(detail["reposo"]["peak_delta"], 7)
        self.assertEqual(detail["reposo"]["perceptible_pixels_peak"], 0)
        self.assertGreater(detail["reposo"]["observed_transitions"], 0)
        package.spec["ambient_review"][0]["min_delta"] = 6
        self.assertTrue(review.review_ambient(package, demo)["passed"])

    def test_one_soft_transition_does_not_invalidate_other_clear_changes(self):
        with Image.open(self.root / "a.png") as initial:
            frame = initial.copy()
        frame.putpixel((5, 10), (255, 255, 255, 255))
        frame.save(self.root / "small.png")
        self.spec["ambient"][0]["frames"] = ["a.png", "small.png", "b.png"]
        package = self.package()
        detail, = review.review_ambient(package, self.render(package, "mixto"))["observations"]
        self.assertTrue(detail["passed"], detail)
        idle = detail["reposo"]
        self.assertGreater(idle["observed_transitions"], idle["perceptible_transitions"])
        self.assertGreaterEqual(idle["perceptible_transitions"], 2)

    def test_reduced_fractional_display_only_counts_native_pixels_present_in_the_gif(self):
        package = self.package()
        demo = self.render(package, "reducido")
        trace_path = demo / "recorrido.json"
        trace = json.loads(trace_path.read_text(encoding="utf-8"))
        with Image.open(demo / "combate.gif") as gif:
            palette = gif.copy()
            native = tuple(round(n/trace["combat_display_scale"]) for n in gif.size)

            def frames():
                for i, row in enumerate(trace["frames"]):
                    gif.seek(i)
                    yield gif.convert("RGB").resize(native, Image.Resampling.NEAREST), row["gif_duration_ms"]

            save_loop(demo / "pequeno.gif", frames(), palette, scale=.6)
        (demo / "pequeno.gif").replace(demo / "combate.gif")
        trace["combat_display_scale"] = .6
        for metadata in ({}, {"combat_canvas_size": list(native)}):
            with self.subTest(metadata=metadata):
                trace_path.write_text(json.dumps(dict(trace, **metadata)), encoding="utf-8")
                clip = review.review_ambient(package, demo)["observations"][0]["combate"]
                self.assertTrue(clip["passed"], clip)
                self.assertGreater(clip["moving_pixels_peak"], 0)
                self.assertLess(clip["moving_pixels_peak"], 12)

    def test_frozen_published_combat_cannot_pass_using_good_idle_or_source_pngs(self):
        package = self.package()
        animated = self.render(package, "animado")
        self.spec["ambient"][0]["frames"] = ["a.png"]
        still = self.render(self.package(), "quieto")
        shutil.copyfile(still / "combate.gif", animated / "combate.gif")
        result = review.review_ambient(package, animated)
        detail, = result["observations"]
        self.assertTrue(detail["reposo"]["passed"])
        self.assertFalse(detail["combate"]["passed"])
        self.assertGreater(detail["combate"]["expected_transitions"], 0)
        self.assertEqual(detail["combate"]["observed_transitions"], 0)
        self.assertTrue(any("cuadros 2 y 3" in reason for reason in detail["combate"]["reasons"]))

    def test_ambient_movement_confined_to_release_is_insufficient(self):
        package = self.package()
        animated = self.render(package, "todo")
        self.spec["ambient"][0]["frames"] = ["a.png"]
        still = self.render(self.package(), "fijo")
        trace = json.loads((animated / "recorrido.json").read_text(encoding="utf-8"))
        with Image.open(animated / "combate.gif") as moving, Image.open(still / "combate.gif") as frozen:
            palette = moving.copy()

            def frames():
                for index, row in enumerate(trace["frames"]):
                    source = moving if row["phase"] == "release" else frozen
                    source.seek(index)
                    yield source.convert("RGB"), row["gif_duration_ms"]

            save_loop(animated / "solo-suelta.gif", frames(), palette)
        (animated / "solo-suelta.gif").replace(animated / "combate.gif")
        result = review.review_ambient(package, animated)
        clip = result["observations"][0]["combate"]
        self.assertFalse(clip["passed"])
        self.assertEqual(clip["non_release_transitions"], 0)

    def test_trace_cannot_be_shifted_relative_to_the_decoded_gif(self):
        package = self.package()
        demo = self.render(package, "tiempo")
        path = demo / "recorrido.json"
        trace = json.loads(path.read_text(encoding="utf-8"))
        trace["frames"][15]["gif_duration_ms"] += 10
        path.write_text(json.dumps(trace), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "combate"):
            review.review_ambient(package, demo)

    def test_both_continuous_previews_require_an_explicit_infinite_repeat(self):
        package = self.package()
        demo = self.render(package, "bucles")
        infinite = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
        finite = infinite[:-3] + b"\x01\x00\x00"
        for name, other in (("reposo", "combate"), ("combate", "reposo")):
            path = demo / (name + ".gif")
            data = path.read_bytes()
            self.assertEqual(data.count(infinite), 1)
            for replacement, expected_loop in ((finite, 1), (b"", None)):
                with self.subTest(name=name, loop=expected_loop):
                    path.write_bytes(data.replace(infinite, replacement))
                    with Image.open(path) as gif:
                        self.assertEqual(gif.info.get("loop"), expected_loop)
                    result = review.review_ambient(package, demo)
                    self.assertFalse(result["passed"])
                    detail, = result["observations"]
                    self.assertTrue(detail[other]["passed"])
                    self.assertFalse(detail[name]["passed"])
                    self.assertIn("loop", " ".join(detail[name]["reasons"]))
            path.write_bytes(data)
        self.assertTrue(review.review_ambient(package, demo)["passed"])


if __name__ == "__main__":
    unittest.main()
