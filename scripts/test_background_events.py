import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from background_events import event_frame_at, preview_frames
from background_export import Actor, compose_frame, load_scene
from background_scene import build
from background_motion_review import review_scene


class HabitatEventTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / "receta"
        self.work.mkdir()
        Image.new("RGB", (22, 18), (35, 40, 62)).save(self.work / "terrain.png")
        (self.work / "vida").mkdir()
        sprite = Image.new("RGBA", (3, 3), (230, 151, 43, 255))
        sprite.save(self.work / "vida/animal.png")
        gate = Image.new("RGBA", (5, 3), (65, 96, 97, 255))
        gate.putpixel((2, 1), (0, 0, 0, 0))
        gate.save(self.work / "gate.png")
        self.recipe = {"layers": [{"id":"gate","kind":"scenery","plane":"foreground","ground_y":12,
                                   "origin":[7,7],"image":"gate.png"}], "events":"vida/tracks.json"}
        self.track = {"id":"visit","label":"Visita","calm_loops":[3,5,4,6],"frames":[None,
            {"file":"animal.png","x":7,"y":7,"plane":"ground","feet_y":8},
            {"file":"animal.png","x":0,"y":0,"plane":"perch","anchor":"top"},
            {"file":"animal.png","x":7,"y":7,"plane":"ground","feet_y":13},None,None]}
        self.events = {"anchors":{"top":{"layer":"gate","points":[[7+i,7] for i in range(6)]}},
                       "events":[self.track]}

    def render(self):
        (self.work / "recipe.json").write_text(json.dumps(self.recipe))
        (self.work / "vida/tracks.json").write_text(json.dumps(self.events))
        return build(self.work/"terrain.png",self.work/"recipe.json",self.root/"out",frames=6,approved=True)

    def test_recipes_publish_a_separate_portable_clock_and_depth(self):
        out = self.render()
        scene = load_scene(out)
        self.assertEqual(json.loads((out/"escena.json").read_text())["events"], "eventos.json")
        self.assertTrue((out/"ambiente-con-vida.gif").is_file())
        resting = compose_frame(scene,0)
        behind = compose_frame(scene,0,event_frames={"visit":1})
        ahead = compose_frame(scene,0,event_frames={"visit":3})
        self.assertEqual(behind.getpixel((7,7)),resting.getpixel((7,7)))
        self.assertNotEqual(behind.getpixel((9,8)),resting.getpixel((9,8)))
        self.assertNotEqual(ahead.getpixel((7,7)),resting.getpixel((7,7)))
        perched = compose_frame(scene,4,event_frames={"visit":2})
        self.assertEqual(perched.getpixel((11,7)),(230,151,43,255))
        self.assertEqual(perched.getpixel((7,7)),resting.getpixel((7,7)))
        actor = Actor(Image.new("RGBA",(2,2),"white"),(11,7),16)
        self.assertEqual(compose_frame(scene,4,actors=[actor],event_frames={"visit":2}).getpixel((11,7)),
                         (255,255,255,255))
        event = scene.events.tracks[0]
        self.assertEqual(preview_frames(scene.events,1),{"visit":1})
        for tick,expected in [(0,0),(5,5),(6,None),(23,None),(24,0),(29,5),(30,None),(59,None),(60,0)]:
            self.assertEqual(event_frame_at(event,tick*80,scene.frames,scene.frame_ms),expected)
        with self.assertRaises(ValueError):
            compose_frame(scene,0,event_frames={"absent":0})
        report = review_scene(out)
        self.assertEqual(report["encounters"]["status"],"passed")
        self.assertGreater(report["encounters"]["tracks"]["visit"]["decoded_visible_pixel_frames"],0)
        self.assertEqual(report["encounters"]["unexpected_changed_pixel_frames"],0)

    def test_ignoring_an_existing_track_fails_decoded_visibility_review(self):
        out = self.render()
        (out/"ambiente-con-vida.gif").write_bytes((out/"ambiente.gif").read_bytes())
        self.assertEqual(review_scene(out)["status"],"failed")

    def test_a_single_interior_flash_is_reported_with_its_native_frame(self):
        shown = {"file":"animal.png","x":14,"y":5,"plane":"air"}
        self.track["frames"] = [shown,None,None,shown,shown,None]
        result = review_scene(self.render())["encounters"]["tracks"]["visit"]
        self.assertEqual(result["isolated_interior_frames"], [0])
        self.assertEqual(result["visible_intervals"], [[0,0],[3,4]])
        self.assertEqual(result["contrast_pixels_by_frame"][0], 9)

    def test_occluder_namespace_is_independent_of_animal_id(self):
        self.track["id"] = "oclusores"
        Image.new("L",(1,1),255).save(self.work/"vida/mask.png")
        self.events["occluders"] = {"post":{"file":"mask.png","origin":[0,0]}}
        self.track["frames"][1]["behind"] = "post"
        out = self.render()
        self.assertTrue((out/"ambiente-con-vida.gif").is_file())

    def test_overlapping_encounters_use_manifest_draw_order(self):
        Image.new("RGBA",(3,3),"blue").save(self.work/"vida/blue.png")
        first = {"file":"animal.png","x":12,"y":5,"plane":"air"}
        second = dict(first,file="blue.png",x=13)
        self.events["events"] = [{"id":"first","frames":[first]*6},{"id":"second","frames":[second]*6}]
        scene = load_scene(self.render())
        normal = compose_frame(scene,0,event_frames={"first":0,"second":0})
        reversed_keys = compose_frame(scene,0,event_frames={"second":0,"first":0})
        self.assertEqual(normal.getpixel((13,5)),(0,0,255,255))
        self.assertEqual(reversed_keys.tobytes(),normal.tobytes())

    def test_palette_cannot_credit_a_hidden_track_for_another_tracks_pixels(self):
        palette = Image.new("RGB",(16,16),"black")
        palette.putpixel((1,0),(128,128,128))
        palette.putpixel((2,0),(255,255,255))
        palette.save(self.work/"palette.png")
        self.recipe["palette"] = "palette.png"
        for file,size,grey in [("lower",(2,1),90),("upper",(1,1),91)]:
            Image.new("RGB",size,(grey,)*3).save(self.work/"vida"/(file+".png"))
        self.events["events"] = [{"id":name,"frames":[{"file":name+".png","x":12,"y":3,"plane":"air"}]*6}
                                 for name in ("lower","upper")]
        with self.assertRaisesRegex(RuntimeError, "visibility"):
            self.render()

    def test_wrong_encounter_gif_frame_count_returns_a_failed_review(self):
        out = self.render()
        Image.new("RGB",(22,18),"black").save(out/"ambiente-con-vida.gif",loop=0,duration=80)
        result = review_scene(out)
        self.assertEqual(result["status"],"failed")
        self.assertIn("error",result["encounters"])

    def test_flying_pose_can_pass_behind_a_painted_pillar(self):
        mask = Image.new("L", (2, 2), 255)
        mask.putpixel((1, 1), 0)
        mask.save(self.work/"vida/pillar.png")
        self.events["occluders"] = {"pillar":{"file":"pillar.png","origin":[3,4]}}
        self.track["frames"][1] = {"file":"animal.png","x":3,"y":4,"plane":"air","behind":"pillar"}
        self.track["frames"][3] = {"file":"animal.png","x":3,"y":4,"plane":"air"}
        scene = load_scene(self.render())
        base = compose_frame(scene,1)
        behind = compose_frame(scene,1,event_frames={"visit":1})
        front = compose_frame(scene,1,event_frames={"visit":3})
        self.assertEqual(behind.getpixel((3,4)),base.getpixel((3,4)))
        self.assertEqual(behind.getpixel((4,5)),front.getpixel((4,5)))
        self.assertNotEqual(front.getpixel((3,4)),base.getpixel((3,4)))

    def test_invalid_support_and_path_fail_before_publishing(self):
        self.track["frames"][2]["anchor"]="missing"
        with self.assertRaisesRegex(ValueError,"anchor"):
            self.render()
        self.assertFalse((self.root/"out").exists())
        self.track["frames"][2]["anchor"]="top"
        self.track["frames"][1]["file"]="../gate.png"
        with self.assertRaises(ValueError):
            self.render()
        self.assertFalse((self.root/"out").exists())

    def test_legacy_recipe_works_without_the_event_manifest(self):
        self.recipe.pop("events")
        out=self.render()
        self.assertFalse((out/"eventos.json").exists())
        self.assertFalse((out/"ambiente-con-vida.gif").exists())
        self.assertIsNone(load_scene(out).events)
