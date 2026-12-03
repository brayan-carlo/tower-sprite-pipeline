import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
import background_scene as scene


class SceneTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "base.jpg"
        Image.new("RGB", (32, 24), "wheat").save(self.source)
        self.recipe = self.root / "recipe.json"
        self.output = self.root / "package"

    def build(self, kind="wind", **options):
        self.recipe.write_text(json.dumps({"layers": [{"kind": kind, "id": "leaf"}]}))
        return scene.build(self.source, self.recipe, self.output, frames=4, **options)

    def test_fauna_requires_request(self):
        with self.assertRaisesRegex(ValueError, "fauna"):
            self.build("fauna", approved=True)
        self.assertFalse(self.output.exists())

    def test_unapproved_scene_stops(self):
        with self.assertRaisesRegex(ValueError, "approved"):
            self.build()

    def test_memory_preflight_runs_before_effects(self):
        with patch.object(scene, "available_memory", return_value=1), patch.object(scene, "render_layer") as render:
            with self.assertRaisesRegex(ValueError, "memory"):
                self.build(approved=True)
            render.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_dry_courtyard_with_cloth_exports_only_requested_wind(self):
        self.source = self.root / "courtyard.png"
        drawing = Image.new("RGB", (96, 64), "#887466")
        brush = ImageDraw.Draw(drawing)
        brush.rectangle((20, 10, 22, 56), fill="#483529")
        brush.polygon([(22, 12), (64, 13), (63, 31), (22, 35)], fill="#7a2420")
        drawing.save(self.source)
        self.recipe.write_text(json.dumps({"layers": [{"kind": "wind", "id": "bandera",
            "mask": [[23, 12], [64, 13], [63, 31], [23, 35]], "anchor": [23, 24],
            "bend_from": [63, 22], "sway_px": 3, "clean_offset": [0, 24], "feather_px": 0,
            "holes": [[[20, 10], [22, 10], [22, 56], [20, 56]]]}]}))
        scene.build(self.source, self.recipe, self.output, frames=6, approved=True)
        self.assertEqual(sorted(p.name for p in self.output.glob("*.gif")), ["ambiente.gif"])
        with Image.open(self.output / "ambiente.gif") as gif:
            initial = gif.convert("RGB")
            gif.seek(2)
            bent = gif.convert("RGB")
            self.assertNotEqual(initial.tobytes(), bent.tobytes())
            self.assertEqual(initial.crop((18, 10, 23, 56)).tobytes(),
                             bent.crop((18, 10, 23, 56)).tobytes())

    def test_interruption_allows_retry_and_files_relocate(self):
        with patch.object(scene, "render_layer", side_effect=ValueError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.build(approved=True)
        self.assertFalse(self.output.exists())
        patch_image = Image.new("RGBA", (4, 5), "green")
        positions = [(patch_image, x, 4) for x in (3, 4, 5, 3)]
        with patch.object(scene, "render_layer", side_effect=positions), patch.object(scene, "export_gifs"):
            self.build(approved=True)
            descriptor = json.loads((self.output / "escena.json").read_text())
            frames = descriptor["layers"][0]["frames"]
            self.assertEqual(len(frames), 4)
            self.assertEqual(frames[0], frames[3])
            self.assertTrue((self.output / frames[0]["file"]).is_file())
            with self.assertRaises(FileExistsError):
                self.build(approved=True)
