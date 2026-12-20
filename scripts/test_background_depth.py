"""Exercise the package a game receives, including the gaps between gate posts."""
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageDraw
import background_export as playback
import background_scene


class DepthTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ground = Image.new("RGBA", (60, 44), (169, 144, 87, 255))
        self.gate = Image.new("RGBA", (18, 19))
        posts = ImageDraw.Draw(self.gate)
        posts.rectangle((0, 0, 3, 18), fill="sienna")
        posts.rectangle((14, 0, 17, 18), fill="sienna")
        posts.rectangle((1, 5, 16, 7), fill="brown")
        self.original = self.ground.copy()
        self.origin = (19, 11)
        self.original.alpha_composite(self.gate, self.origin)
        self.original.save(self.root / "map.png")
        self.gate.save(self.root / "gate.png")
        clean = self.ground.crop((19, 11, 37, 30))
        clean.putalpha(self.gate.getchannel("A"))
        clean.save(self.root / "clean.png")
        self.layer = {"id": "gate", "kind": "scenery", "image": "gate.png",
                      "origin": list(self.origin), "underlay": "clean.png",
                      "plane": "foreground", "ground_y": 30}

    def build(self, layers, **options):
        recipe = self.root / "recipe.json"
        recipe.write_text(json.dumps({"layers": layers, **options}), encoding="utf-8")
        return background_scene.build(self.root / "map.png", recipe, self.root / "game",
                                      approved=True, frames=4)

    def test_isolation_rejects_a_beam_left_on_the_ground_even_when_the_full_view_matches(self):
        self.ground.save(self.root / "terrain.png")
        with Image.open(self.root / "clean.png") as opened:
            incomplete = opened.copy()
        incomplete.putpixel((2, 5), (0, 0, 0, 0))
        incomplete.save(self.root / "clean.png")
        checks = [{"hide": [], "expected": "map.png"},
                  {"hide": ["gate"], "expected": "terrain.png"}]
        with self.assertRaisesRegex(ValueError, r"gate.*frame 0.*\(21, 16, 22, 17\)"):
            self.build([self.layer], isolation_checks=checks)
        self.assertFalse((self.root / "game").exists())

    def test_isolation_catches_partly_baked_fog_and_preserves_independent_layers(self):
        fog = {"id": "fog", "kind": "scenery", "plane": "terrain",
               "origin": [15, 9], "poses": ["mist0.png", "mist1.png"]}
        for i, alpha in enumerate((48, 112)):
            mist = Image.new("RGBA", (32, 24), (190, 190, 190, alpha))
            mist.save(self.root / f"mist{i}.png")
        self.ground.save(self.root / "terrain.png")
        mist_over_ground = self.ground.copy()
        mist_over_ground.alpha_composite(mist, (15, 9))
        mist_over_ground.crop((15, 9, 47, 33)).save(self.root / "fog-only.png")
        checks = [{"hide": ["gate"], "frame": 2, "origin": [15, 9], "expected": "fog-only.png"},
                  {"hide": ["fog"], "expected": "original.png"},
                  {"hide": ["gate", "fog"], "expected": "terrain.png"}]
        self.original.save(self.root / "original.png")
        stained = self.original.copy()
        stained.putpixel((16, 10), mist_over_ground.getpixel((16, 10)))
        stained.save(self.root / "map.png")
        with self.assertRaisesRegex(ValueError, r"fog.*frame 0"):
            self.build([self.layer, fog], isolation_checks=checks[1:])
        self.original.save(self.root / "map.png")
        package = self.build([self.layer, fog], isolation_checks=checks)
        scene = playback.load_scene(package)
        self.assertEqual(scene.background.tobytes(), self.ground.tobytes())
        self.assertEqual(playback.compose_frame(scene, 2).getpixel((20, 21)), self.original.getpixel((20, 21)))
        self.assertEqual(playback.compose_frame(scene, 2).getpixel((27, 21)), mist_over_ground.getpixel((27, 21)))

    def test_isolation_checks_every_pose_for_residue_on_another_layer(self):
        self.ground.save(self.root / "terrain.png")
        Image.new("RGBA", self.gate.size).save(self.root / "empty.png")
        leak = {"id": "other", "kind": "scenery", "plane": "terrain",
                "origin": list(self.origin), "poses": ["empty.png", "gate.png"]}
        with self.assertRaisesRegex(ValueError, "gate.*frame 2"):
            self.build([self.layer, leak], isolation_checks=[{"hide": ["gate"], "expected": "terrain.png"}])
        self.assertFalse((self.root / "game").exists())

    def test_isolation_rejects_unrelated_crops_and_bad_controls(self):
        self.ground.crop((0, 0, 5, 5)).save(self.root / "corner.png")
        check = {"hide": ["gate"], "expected": "corner.png"}
        for invalid in ([], [check], [dict(check, hide=["typo"])], [dict(check, frame=4)],
                        [dict(check, origin=[58, 40])], [dict(check, expected="../other.png")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.build([self.layer], isolation_checks=invalid)
            self.assertFalse((self.root / "game").exists())

    def test_gate_is_a_real_cutout_and_ground_actor_sorts_at_its_feet(self):
        package = self.build([self.layer])
        descriptor = json.loads((package / "escena.json").read_text())
        self.assertEqual(descriptor["schema"], "tower_background_v2")
        self.assertEqual(descriptor["actor_depth"]["coordinate"], "feet_y")
        layer, = descriptor["layers"]
        self.assertEqual((layer["plane"], layer["playback"], layer["ground_y"]), ("foreground", "static", 30))
        self.assertEqual(len({p["file"] for p in layer["frames"]}), 1)
        with Image.open(package / "fondo.png") as clean:
            self.assertEqual(clean.convert("RGBA").tobytes(), self.ground.tobytes())
        scene = playback.load_scene(package)
        self.assertEqual(playback.compose_frame(scene, 2).tobytes(), self.original.tobytes())
        actor = Image.new("RGBA", (18, 19), "lime")
        behind = playback.compose_frame(scene, 2, actors=[playback.Actor(actor, self.origin, 29)])
        self.assertEqual(behind.getpixel((20, 21)), self.original.getpixel((20, 21)))
        self.assertEqual(behind.getpixel((27, 17)), self.original.getpixel((27, 17)))
        self.assertEqual(behind.getpixel((27, 21)), (0, 255, 0, 255))
        in_front = playback.compose_frame(scene, 2, actors=[playback.Actor(actor, self.origin, 30)])
        self.assertEqual(in_front.getpixel((20, 21)), (0, 255, 0, 255))

    def test_missing_depth_cannot_silently_flatten_a_foreground_object(self):
        del self.layer["ground_y"]
        with self.assertRaisesRegex(ValueError, "ground_y"):
            self.build([self.layer])

    def test_terrain_cannot_silently_discard_a_requested_depth(self):
        self.layer["plane"] = "terrain"
        with self.assertRaisesRegex(ValueError, "ground_y"):
            self.build([self.layer])

    def test_first_layered_map_retains_its_palette_for_future_corrections(self):
        package = self.build([self.layer])
        descriptor = json.loads((package / "escena.json").read_text())
        self.assertEqual(descriptor.get("palette"), "paleta.png")
        palette = playback.load_scene(package).palette
        with Image.open(palette) as image:
            self.assertEqual(image.size, (16, 16))

    def test_attached_art_must_stay_under_the_recipe_directory(self):
        self.layer["image"] = "../gate.png"
        with self.assertRaisesRegex(ValueError, "recipe"):
            self.build([self.layer])

    def test_underlay_can_restore_transparent_ground(self):
        self.gate.getchannel("A").save(self.root / "erase.png")
        Image.new("RGBA", self.gate.size).save(self.root / "clean.png")
        self.layer["underlay_mask"] = "erase.png"
        scene = playback.load_scene(self.build([self.layer]))
        self.assertEqual(scene.background.getpixel((20, 21))[3], 0)
        self.assertEqual(playback.compose_frame(scene, 1).tobytes(), self.original.tobytes())

    def test_revision_can_reuse_the_reviewed_gif_palette(self):
        palette = Image.new("RGBA", (16, 16), (150, 140, 80, 255))
        palette.putpixel((0, 0), (61, 24, 3, 255))
        palette.putpixel((15, 15), (0, 0, 0, 0))
        palette.save(self.root / "reference.png")
        recipe = self.root / "recipe.json"
        recipe.write_text(json.dumps({"palette": "reference.png", "layers": [self.layer]}))
        package = background_scene.build(self.root / "map.png", recipe, self.root / "game",
                                         approved=True, frames=4)
        with Image.open(package / "paleta.png") as saved:
            self.assertEqual(saved.convert("RGBA").tobytes(), palette.tobytes())
        with Image.open(package / "ambiente.gif") as gif:
            self.assertEqual(gif.convert("RGB").getpixel((0, 0)), (150, 140, 80))

    def test_sorted_depths_keep_two_actors_on_their_respective_sides(self):
        near = dict(self.layer, id="near", origin=[20, 10], ground_y=35)
        far = dict(self.layer, id="far", ground_y=25)
        scene = playback.load_scene(self.build([near, far]))
        box = Image.new("RGBA", (18, 19), "cyan")
        image = playback.compose_frame(scene, 0, actors=[
            playback.Actor(Image.new("RGBA", (1, 1), "red"), (21, 20), 40),
            playback.Actor(box, self.origin, 30)])
        self.assertEqual(image.getpixel((19, 20)), (0, 255, 255, 255))
        self.assertEqual(image.getpixel((20, 20)), self.gate.getpixel((0, 10)))
        self.assertEqual(image.getpixel((21, 20)), (255, 0, 0, 255))
