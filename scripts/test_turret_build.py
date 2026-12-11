import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from test_turret_workflow import fixture
from turret_build import build_package
from turret_workflow import load_package


class BuildingFromArt(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.original = self.root / "dibujo.jpg"
        Image.new("RGB", (40, 30), "tan").save(self.original)
        self.art = self.root / "editables"
        self.art.mkdir()
        self.spec = fixture(self.art)
        self.recipe = self.art / "mi-receta.json"
        self.out = self.root / "torre lista"

    def build(self):
        self.recipe.write_text(json.dumps(self.spec), encoding="utf8")
        return build_package(self.original, self.recipe, self.out)

    def test_build_copies_source_and_only_the_referenced_art(self):
        nested = self.art / "capas"
        nested.mkdir()
        (self.art / "pose.png").rename(nested / "pose.png")
        for phases in self.spec["views"].values():
            for poses in phases.values():
                poses[0]["file"] = "capas/pose.png"
        self.spec["demo_enemy"] = "ammo.png"
        (self.art / "descartado.txt").write_text("borrador")
        self.assertEqual(self.build(), self.out)
        published = load_package(self.out)
        self.assertEqual(published.spec["views"], self.spec["views"])
        ref = published.spec["source"]
        self.assertEqual((self.out / ref["file"]).read_bytes(), self.original.read_bytes())
        self.assertEqual(ref["sha256"], hashlib.sha256(self.original.read_bytes()).hexdigest())
        self.assertTrue((self.out / "capas/pose.png").is_file())
        self.assertFalse((self.out / "descartado.txt").exists())
        with self.assertRaises(FileExistsError):
            self.build()

    def test_failure_keeps_existing_work_and_leaves_no_partial_package(self):
        self.spec["front"] = "perdida.png"
        with self.assertRaises((ValueError, OSError)):
            self.build()
        self.assertFalse(self.out.exists())
        self.assertTrue((self.art / "front.png").is_file())
        self.spec["front"] = "front.png"
        self.spec["views"]["w"]["release"][0]["loaded"] = True
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.out.exists())

    def test_external_layer_is_rejected(self):
        Image.new("RGBA", (24, 20)).save(self.root / "ajena.png")
        self.spec["base"] = "../ajena.png"
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.out.exists())

    def test_published_source_must_be_present_and_match_the_recorded_hash(self):
        self.build()
        ref = load_package(self.out).spec["source"]
        saved = self.out / ref["file"]
        saved.write_bytes(b"referencia distinta")
        with self.assertRaises(ValueError):
            load_package(self.out)
        saved.unlink()
        with self.assertRaises(ValueError):
            load_package(self.out)

    def test_bound_art_cannot_be_published_with_another_original(self):
        self.build()
        other = self.root / "otro.jpg"
        Image.new("RGB", (40, 30), "navy").save(other)
        with self.assertRaises(ValueError):
            build_package(other, self.out / "torreta.json", self.root / "otra-entrega")

    def test_animated_source_is_rejected(self):
        self.original = self.root / "animada.png"
        still = Image.new("RGB", (20, 20), "red")
        still.save(self.original, save_all=True, append_images=[Image.new("RGB", still.size, "blue")])
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
