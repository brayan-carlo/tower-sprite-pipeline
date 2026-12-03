import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from background_export import Actor, compose_frame, load_scene
from background_scene import build
from background_scenery import Scenery


class SceneryPoseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ground = Image.new("RGB", (24, 18), "#42354a")
        self.ground.save(self.root / "ground.png")
        self.colors = [(251, 141, 41, 255), (230, 64, 36, 255), (99, 29, 91, 255)]
        for i, color in enumerate(self.colors):
            sprite = Image.new("RGBA", (6, 7))
            sprite.putpixel((2, 3), color)
            sprite.save(self.root / f"{i}.png")
        self.layer = {"id": "kiln", "kind": "scenery", "plane": "foreground",
                      "ground_y": 13, "origin": [9, 7], "pose_cycles": 2,
                      "poses": ["0.png", "1.png", "2.png"]}

    def test_native_poses_preserve_palette_pivot_timing_and_actor_depth(self):
        path = self.root / "recipe.json"
        path.write_text(json.dumps({"layers": [self.layer]}))
        package = build(self.root / "ground.png", path, self.root / "game", frames=12, approved=True)
        scene = load_scene(package)
        layer, = json.loads((package / "escena.json").read_text())["layers"]
        self.assertEqual(layer["playback"], "loop")
        self.assertEqual(len({e["file"] for e in layer["frames"]}), 3)
        actor = Actor(Image.new("RGBA", (6, 7), "cyan"), (9, 7), 12)
        for i, entry in enumerate(layer["frames"]):
            self.assertEqual((entry["x"], entry["y"]), (9, 7))
            frame = compose_frame(scene, i, actors=[actor])
            self.assertEqual(frame.getpixel((11, 10)), self.colors[i // 2 % 3])
            self.assertEqual(frame.getpixel((12, 10)), (0, 255, 255, 255))

    def test_an_empty_pose_can_release_the_background(self):
        Image.new("RGBA", (6, 7)).save(self.root / "empty.png")
        self.layer["poses"][0] = "empty.png"
        part = Scenery.load(self.layer, self.root, self.ground.size)
        self.assertIsNone(part.frame(0, 12))
        self.assertIsNotNone(part.frame(2, 12))

    def test_cannot_skip_a_pose_at_the_requested_scene_cadence(self):
        part = Scenery.load(self.layer, self.root, self.ground.size)
        with self.assertRaisesRegex(ValueError, "steps|frames"):
            part.frame(0, 4)

    def test_incompatible_art_or_timing_fails_before_export(self):
        Image.new("RGBA", (9, 7), "red").save(self.root / "wide.png")
        invalid = [
            {"poses": ["0.png", "wide.png"]}, {"poses": ["0.png"]},
            {"poses": ["0.png", "../1.png"]}, {"image": "0.png"},
            {"wind": {"material": "wood"}}, {"pose_cycles": 0}, {"pose_cycles": 1.5},
            {"pose_cycles": True},
        ]
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Scenery.load(dict(self.layer, **changes), self.root, self.ground.size)
