import unittest

from PIL import Image, ImageDraw

from turret_combat import DIRECTIONS, PHASES
from turret_workflow import Package
from turret_depth_review import require_authored_occlusion, review_occlusion


def fixture(plane="back",moving=True):
    size=(24,28)
    def blank():
        return Image.new("RGBA",size)
    images={"base":blank(),"front":blank(),"head":blank(),"ammo":blank()}
    ImageDraw.Draw(images["front"]).rectangle((10,5,13,24),fill="#347773")
    frames=[]
    for i,x in enumerate((6,9,13) if moving else (3,3,3)):
        key=str(i)
        frames.append(key)
        images[key]=blank()
        ImageDraw.Draw(images[key]).rectangle((x,10,x+5,17),fill="#c99338")
    spec=dict(size=list(size),base="base",front="front",initial_direction="e",id="campana",
              timing_ms={k:80 for k in PHASES},projectile={"file":"ammo","pivot":[0,0],"rotates":False},
              views={d:{k:[{"file":"head","loaded":False,"socket":[10,10]}] for k in PHASES} for d in DIRECTIONS},
              ambient=[dict(id="campana",plane=plane,frame_ms=40,frames=frames)],
              occlusion_review=[dict(id="montante",track="campana",box=[10,8,14,20])])
    return Package(spec,images)


def single_crossing(plane="front"):
    package = fixture(plane)
    for key, x in (("0", 3), ("2", 16)):
        package.images[key] = Image.new("RGBA", tuple(package.spec["size"]))
        ImageDraw.Draw(package.images[key]).rectangle((x, 10, x+5, 17), fill="#c99338")
    return package


class DepthTests(unittest.TestCase):
    def test_material_crosses_behind_and_emerges_in_the_window(self):
        result=review_occlusion(fixture())
        self.assertTrue(result["passed"],result)
        observation=result["observations"][0]
        self.assertGreater(observation["crossed_pixels"],0)
        self.assertEqual(observation["painted_over"],0)
        self.assertGreater(observation["visible_in_opening"],0)

    def test_front_order_and_non_crossing_cannot_pass(self):
        wrong=review_occlusion(fixture("front"))
        self.assertFalse(wrong["passed"])
        self.assertGreater(wrong["observations"][0]["painted_over"],0)
        self.assertFalse(review_occlusion(fixture(moving=False))["passed"])

    def test_default_review_and_export_gate_catch_directional_crossing(self):
        package = single_crossing()
        package.spec["ambient"][0]["direction"] = "e"
        rule = package.spec["occlusion_review"][0]
        rule["poses"] = [dict(direction="e", phase="ready", frame=1)]
        explicit = review_occlusion(package)["observations"][0]
        self.assertEqual(explicit["painted_over"], 32)
        del rule["poses"]

        default = review_occlusion(package)["observations"][0]
        self.assertEqual(default["painted_over"], 32)
        self.assertEqual(default["first_failure"]["ambient_frame"], 2)
        self.assertEqual(default["first_failure"]["direction"], "e")
        with self.assertRaisesRegex(ValueError, "montante"):
            require_authored_occlusion(package)

        package.spec["ambient"][0]["plane"] = "back"
        correct = require_authored_occlusion(package)["observations"][0]
        self.assertEqual(correct["sampled_frames"], 3)
        self.assertEqual(correct["crossed_pixels"], 32)
        self.assertEqual(correct["painted_over"], 0)

    def test_global_track_checks_the_crossing_against_every_heading_and_phase(self):
        package = single_crossing()
        spec = package.spec
        spec["views"]["nw"]["reload"][0]["file"] = spec.pop("front")
        spec["occlusion_review"][0]["occluder"] = "mechanism"

        result = review_occlusion(package)["observations"][0]
        self.assertEqual(result["painted_over"], 32)
        self.assertEqual(result["first_failure"]["direction"], "nw")
        self.assertEqual(result["first_failure"]["phase"], "reload")

    def test_explicit_poses_outside_subject_direction_count_no_coverage(self):
        package = single_crossing("back")
        spec = package.spec
        spec["ambient"][0]["direction"] = "e"
        spec["occlusion_review"][0]["poses"] = [dict(direction="w", phase="ready", frame=1)]

        result = review_occlusion(package)["observations"][0]
        self.assertFalse(result["passed"])
        self.assertEqual(result["sampled_frames"], 0)
        self.assertEqual(result["crossed_pixels"], 0)
        self.assertEqual(result["hidden_peak"], 0)

    def test_inactive_fixed_occluder_cannot_take_credit_for_another_layer(self):
        package = single_crossing("back")
        spec = package.spec
        spec["ambient"].append(dict(id="arco", plane="front", frame_ms=40,
                                    direction="w", frames=[spec["front"]]))
        rule = spec["occlusion_review"][0]
        rule.update(occluder_track="arco", poses=[dict(direction="e", phase="ready", frame=1)])

        result = review_occlusion(package)["observations"][0]
        self.assertFalse(result["passed"])
        self.assertEqual(result["sampled_frames"], 0)
        self.assertEqual(result["crossed_pixels"], 0)

        del rule["poses"]
        self.assertTrue(require_authored_occlusion(package)["passed"])
        spec["ambient"][0]["direction"] = "e"
        self.assertFalse(review_occlusion(package)["passed"])

    def test_exterior_head_covers_the_post_that_hides_the_interior_bell(self):
        package = fixture()
        spec = package.spec
        post = dict(id="arco", plane="back", frame_ms=40, frames=[spec.pop("front")])
        spec["ambient"].append(post)
        spec["occlusion_review"][0]["occluder_track"] = "arco"
        package.images["south"] = Image.new("RGBA", tuple(spec["size"]))
        ImageDraw.Draw(package.images["south"]).rectangle((9,8,14,15), fill="#f090b5")
        spec["views"]["s"]["reload"][0]["file"] = "south"
        spec["occlusion_review"].append(dict(
            id="equipo-sobre-arco", track="arco", occluder="mechanism", box=[9,8,15,16],
            poses=[{"direction":"s","phase":"reload","frame":1},{"direction":"e","phase":"ready","frame":1}]))
        self.assertTrue(review_occlusion(package)["passed"])
        post["plane"] = "front"
        rows = review_occlusion(package)["observations"]
        self.assertTrue(rows[0]["passed"])
        self.assertFalse(rows[1]["passed"])
        self.assertGreater(rows[1]["painted_over"], 0)
