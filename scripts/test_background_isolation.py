"""Regression cases for a partly flattened object and a moving haze over a fixed veil."""
from copy import deepcopy
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import background_export as playback
import background_isolation as audit
import background_repair as repair
import background_scene


class IsolationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.map = self.root / "Generated" / "mapa"
        self.png = self.map / "Sprites"
        self.png.mkdir(parents=True)
        self.clean = Image.new("RGBA", (16, 9), "#725126")
        self.clean.save(self.root / "ground.png")
        self.house = Image.new("RGBA", (6, 4), "#331a0c")
        self.house.putpixel((2, 2), (0, 0, 0, 0))
        self.house.save(self.root / "house.png")
        veil = Image.new("RGBA", (6, 4), (170, 191, 200, 30))
        veil.save(self.root / "veil.png")
        contaminated = self.clean.copy()
        contaminated.alpha_composite(self.house, (1, 1))
        contaminated.alpha_composite(veil, (9, 3))
        contaminated.save(self.png / "fondo.png")
        layers = []
        for name, x, y, poses in (("house", 2, 2, [self.house.crop((1, 1, 5, 3))]),
                                  ("fog", 10, 4, [Image.new("RGBA", (4, 2), (200, 210, 220, a))
                                                for a in (45, 117)])):
            directory = self.png / "capas" / name
            directory.mkdir(parents=True)
            frames = []
            for n, pose in enumerate(poses):
                path = directory / f"{n}.png"
                pose.save(path)
                (directory / f"{n}.png.meta").write_text("  spriteMode: 1\n  alignment: 0\n")
                frames.append({"file": path.relative_to(self.png).as_posix(), "x": x, "y": y})
            layers.append({"id": name, "kind": "scenery", "order": len(layers),
                           "frames": frames * (2 // len(poses))})
        self.data = {"width": 16, "height": 9, "frames": 2, "frame_ms": 80,
                     "palette": "paleta.png", "layers": layers}
        self.write_scene()
        visible = self.clean.copy()
        visible.alpha_composite(self.house, (1, 1))
        veil.alpha_composite(Image.new("RGBA", (4, 2), (200, 210, 220, 45)), (1, 1))
        visible.alpha_composite(veil, (9, 3))
        visible.save(self.root / "rest.png")
        self.clean.crop((0, 0, 8, 9)).save(self.root / "left.png")
        self.clean.crop((8, 0, 16, 9)).save(self.root / "right.png")
        self.recipe = {
            "isolation": {"ground": "ground.png", "groups": {"edificio": ["house"], "efecto": ["fog"]}},
            "isolation_checks": [
                {"hide": [], "expected": "rest.png", "frame": 0},
                {"hide": ["house"], "expected": "left.png"},
                {"hide": ["fog"], "expected": "right.png", "origin": [8, 0]},
                {"hide": ["house", "fog"], "expected": "ground.png"}]}
        self.recipe_file = self.root / "recipe.json"
        self.target = self.root / "fixed"

    def write_scene(self):
        (self.map / "escena.json").write_text(json.dumps(self.data))

    def fix(self, **kwargs):
        self.recipe["repair"] = {
            "source_sha256": audit.fingerprint(self.map, audit.open_map(self.map)),
            "layers": {"house": {"image": "house.png"}, "fog": {"behind": "veil.png"}}}
        self.recipe_file.write_text(json.dumps(self.recipe))
        repair.repair_map(self.map, self.recipe_file, self.target, **kwargs)

    def test_unchanged_legacy_loader_and_review_without_controls(self):
        with self.assertRaises(FileNotFoundError):
            playback.load_scene(self.map)
        report = audit.review(self.map, self.root / "review", groups={"bruma": ["fog"]})
        self.assertEqual(report["status"], "review")
        self.assertTrue((self.root / "review" / "fondo.png").exists())
        self.assertFalse(self.target.exists())

    def test_baked_pixels_fail_then_static_and_loop_are_repaired_on_copy(self):
        self.recipe_file.write_text(json.dumps(self.recipe))
        report = audit.review(self.map, self.root / "review", self.recipe_file)
        self.assertEqual(report["status"], "failed")
        self.assertIn("fondo.png", str(report["errors"]))
        self.assertIn("fog", str(report["errors"]))
        self.assertIn("house", str(report["errors"]))
        before = (self.png / "fondo.png").read_bytes()
        (self.map / "unit.prefab").write_bytes(b"original prefab")
        self.fix()
        self.assertEqual(audit.review(self.target, self.root / "ok", self.recipe_file)["status"], "passed")
        self.assertEqual((self.target / "unit.prefab").read_bytes(), b"original prefab")
        self.assertEqual(before, (self.png / "fondo.png").read_bytes())
        for path in self.png.rglob("*.meta"):
            self.assertEqual(path.read_bytes(), (self.target / path.relative_to(self.map)).read_bytes())
        result = audit.open_map(self.target)
        self.assertEqual(result.layers[0].frames[0].position, (1, 1))
        self.assertEqual(result.layers[1].frames[1].position, (9, 3))
        self.assertNotEqual(playback.compose_frame(result, 0).tobytes(), playback.compose_frame(result, 1).tobytes())
        with self.assertRaises(FileExistsError):
            repair.repair_map(self.map, self.recipe_file, self.target)

    def test_incomplete_controls_or_an_untrusted_reference_cannot_pass(self):
        self.fix()
        for edit in ("missing", "frame", "joint", "rest", "duplicate", "own", "path"):
            rec = deepcopy(self.recipe)
            checks = rec["isolation_checks"]
            if edit == "missing":
                checks.pop(1)
            if edit == "frame":
                checks[1]["frame"] = 0
            if edit == "joint":
                checks.pop()
            if edit == "rest":
                checks.pop(0)
            if edit == "duplicate":
                rec["isolation"]["groups"]["again"] = ["house"]
            if edit == "own":
                rec["isolation"]["ground"] = "fixed/Sprites/fondo.png"
            if edit == "path":
                rec["isolation"]["ground"] = "../ground.png"
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                audit.verify_recipe(self.target, self.root, rec)

    def test_accidental_omission_stops_strict_build_before_render(self):
        self.recipe_file.write_text(json.dumps({"layers": [{"kind": "wind", "id": "leaf"}]}))
        with patch.object(background_scene, "pack_layer") as render, self.assertRaisesRegex(ValueError, "isolation"):
            background_scene.build(self.root / "ground.png", self.recipe_file, self.target,
                                   approved=True, require_isolation=True)
        render.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_wrong_input_and_malformed_repair_keep_destination_empty(self):
        self.recipe["repair"] = {"source_sha256": "0" * 64, "layers": {"house": {"image": "house.png"}}}
        self.recipe_file.write_text(json.dumps(self.recipe))
        with self.assertRaisesRegex(ValueError, "source_sha256"):
            repair.repair_map(self.map, self.recipe_file, self.target)
        Image.new("RGBA", (5, 6), "brown").save(self.root / "house.png")
        with self.assertRaisesRegex(ValueError, "centr"):
            self.fix()
        self.assertFalse(self.target.exists())

    def test_repair_without_the_beams_cannot_publish_a_clean_but_incomplete_map(self):
        self.house.crop((1, 1, 5, 3)).save(self.root / "house.png")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.fix()
        self.assertFalse(self.target.exists())

    def test_loop_cannot_be_replaced_by_a_static_sprite(self):
        self.recipe["repair"] = {
            "source_sha256": audit.fingerprint(self.map, audit.open_map(self.map)),
            "layers": {"fog": {"image": "veil.png"}}}
        self.recipe_file.write_text(json.dumps(self.recipe))
        with self.assertRaisesRegex(ValueError, "poses"):
            repair.repair_map(self.map, self.recipe_file, self.target)
        self.recipe["repair"]["layers"]["fog"] = {"poses": ["veil.png"] * 2}
        self.recipe_file.write_text(json.dumps(self.recipe))
        with self.assertRaisesRegex(ValueError, "congela"):
            repair.repair_map(self.map, self.recipe_file, self.target)
        self.assertFalse(self.target.exists())

    def test_one_crop_for_a_different_member_does_not_cover_a_group(self):
        self.fix()
        self.recipe["isolation"]["groups"] = {"both": ["house", "fog"]}
        self.recipe["isolation_checks"] = [self.recipe["isolation_checks"][0],
            {"hide": ["house", "fog"], "expected": "left.png"}]
        with self.assertRaisesRegex(ValueError, "no cubren.*fog"):
            audit.verify_recipe(self.target, self.root, self.recipe)

    def test_wrong_pivot_or_source_alias_prevents_publication(self):
        self.recipe["isolation"]["ground"] = "Generated/mapa/Sprites/fondo.png"
        with self.assertRaisesRegex(ValueError, "independientes"):
            self.fix()
        self.recipe["isolation"]["ground"] = "ground.png"
        (self.png / "capas/house/0.png.meta").write_text("  spriteMode: 1\n  alignment: 9\n")
        with self.assertRaisesRegex(ValueError, "centrado"):
            self.fix()
        self.assertFalse(self.target.exists())

    def test_unity_patch_uses_existing_guids_and_only_changed_files(self):
        assets = [self.map / "escena.json", *self.png.rglob("*.png")]
        paths = {}
        for i, file in enumerate(assets, 1):
            uid = f"{i:032x}"
            paths[uid] = "Assets/Generated/mapa/" + file.relative_to(self.map).as_posix()
            Path(str(file) + ".meta").write_text(f"guid: {uid}\n  spriteMode: 1\n  alignment: 0\n")
        with self.assertRaisesRegex(ValueError, "unity-path"):
            self.fix(unity_path="Assets/../mapa")
        self.assertFalse(self.target.exists())
        self.fix(unity_path="Assets/Generated/mapa")
        with tarfile.open(self.target / "mapa.unitypackage", "r:gz") as archive:
            self.assertEqual(len(archive.getmembers()), len(assets) * 4)
            for uid, name in paths.items():
                self.assertEqual(archive.extractfile(uid + "/pathname").read().decode(), name)
                relative = Path(name).relative_to("Assets/Generated")
                self.assertEqual(archive.extractfile(uid + "/asset").read(), (self.target / relative).read_bytes())
                meta = archive.extractfile(uid + "/asset.meta").read()
                self.assertEqual(meta, Path(str(self.root / "Generated" / relative) + ".meta").read_bytes())

    def test_portable_repair_reencodes_preview_and_keeps_manifest_relocatable(self):
        self.data.pop("palette")
        self.write_scene()
        for path in self.png.iterdir():
            path.rename(self.map / path.name)
        self.png.rmdir()
        self.fix()
        repaired = playback.load_scene(self.target)
        self.assertEqual(repaired.frames, 2)
        with Image.open(self.target / "ambiente.gif") as preview:
            self.assertEqual(preview.n_frames, 2)
            self.assertEqual(preview.info["duration"], 80)

    def test_strict_example_and_regression_are_checked_before_gif_publication(self):
        demo = Path(__file__).resolve().parents[1] / "assets/examples/puesto-lunar"
        recipe = json.loads((demo / "receta.json").read_text(encoding="utf-8"))
        self.assertIn("isolation", recipe)
        # A generated pass that missed the plate cannot publish even with a matching rest frame.
        with patch.object(background_scene.Scenery, "uncover"), patch.object(background_scene, "export_gifs") as gifs:
            with self.assertRaisesRegex(ValueError, "fondo.png"):
                background_scene.build(demo / "reposo.png", demo / "receta.json", self.target,
                                       approved=True, require_isolation=True, frames=20)
            gifs.assert_not_called()
        self.assertFalse(self.target.exists())
