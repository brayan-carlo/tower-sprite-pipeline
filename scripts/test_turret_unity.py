import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

from PIL import Image

from test_turret_workflow import fixture


class ImportableTurrets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.packages = []
        for name in ("ballesta", "arquero", "catapulta"):
            directory = self.root / name
            directory.mkdir()
            recipe = fixture(directory)
            recipe.update(id=name, demo_enemy="ammo.png")
            (directory/"torreta.json").write_text(json.dumps(recipe), encoding="utf8")
            self.packages.append(directory)
        Image.new("RGB", (160, 90), "#6e895b").save(self.root/"mapa.png")
        self.layout = {"pack_id": "Prueba", "map": "mapa.png", "pixels_per_unit": 50,
                       "art_scale": 0.5, "enemy_speed_px_s": 27,
                       "placements": [{"turret": p.name, "ground": [30+45*i, 50+i]}
                                      for i,p in enumerate(self.packages)],
                       "enemy_path": [[12, 42], [120, 26], [128, 74], [22, 74]]}
        self.destination = self.root/"Torre.unitypackage"

    def cli(self, dest=None):
        layout = self.root/"disposicion.json"
        layout.write_text(json.dumps(self.layout), encoding="utf8")
        return subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("turret_workflow.py")),
                               "unity", str(dest or self.destination), "--layout", str(layout),
                               "--torretas", *map(str,self.packages)], capture_output=True, text=True,
                              encoding="utf8", errors="replace")

    def test_default_occlusion_gate_blocks_wrong_first_pose_on_all_three_cli_paths(self):
        from test_turret_depth_review import masked_crossing
        from unity_package import inspect_package

        root = self.packages[0]
        self.packages = [root]
        self.layout["placements"] = self.layout["placements"][:1]
        recipe = json.loads((root / "torreta.json").read_text(encoding="utf8"))
        crossing = masked_crossing()
        spec = crossing.spec
        spec.update(schema=recipe["schema"], id=recipe["id"], demo_enemy="ammo.png",
                    projectile=recipe["projectile"], ground=[12, 23], pivot=[10, 10], base="base.png")
        for name, image in crossing.images.items():
            if name != "ammo":
                image.save(root / (name + ".png"))
        for layer in spec["ambient"]:
            layer["frames"] = [name + ".png" for name in layer["frames"]]
        for view in spec["views"].values():
            for poses in view.values():
                for pose in poses:
                    pose["file"] += ".png"
        command = [sys.executable, "-B", str(Path(__file__).with_name("turret_workflow.py"))]
        for correct in (False, True):
            if correct:
                spec["ambient"].reverse()
            (root / "torreta.json").write_text(json.dumps(spec), encoding="utf8")
            target = self.root / ("good" if correct else "bad")
            package = target.with_suffix(".unitypackage")
            for action, args in (("review-occlusion", []), ("demo", [str(target)]), ("unity", [])):
                with self.subTest(correct=correct, action=action):
                    result = self.cli(package) if action == "unity" else subprocess.run(
                        [*command, action, str(root), *args], capture_output=True, text=True, encoding="utf8")
                    self.assertEqual(result.returncode, 0 if correct else 1, result.stderr)
                    if action == "review-occlusion":
                        obs, = json.loads(result.stdout)["observations"]
                        self.assertEqual(obs["painted_over"], 0 if correct else 32)
                    elif not correct:
                        self.assertIn("montante", result.stderr)
                        self.assertFalse(package.exists() or target.exists())
                    elif action == "demo":
                        with Image.open(target / "reposo.gif") as gif:
                            gif.seek(4)
                            self.assertEqual(gif.convert("RGB").getpixel((34, 37)), (52, 119, 115))
                    else:
                        self.assertTrue(inspect_package(package))

    def test_normal_entry_creates_native_prefabs_scene_and_calibrated_sprite_imports(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        from unity_package import inspect_package
        contents = inspect_package(self.destination)
        data = {}
        with tarfile.open(self.destination, "r:gz") as archive:
            for path, guid in contents.items():
                if path.endswith((".cs", ".unity", ".prefab", ".asset", ".json", ".png")):
                    data[path] = (archive.extractfile(guid+"/asset").read(),
                                  archive.extractfile(guid+"/asset.meta").read())
        prefix = "Assets/TowerSpritePipeline/Prueba"
        scene = data[prefix+"/Scenes/DemoTorretas.unity"][0]
        self.assertEqual(scene.count(b"\nPrefabInstance:\n"), 3)
        self.assertEqual(len([p for p in data if p.endswith(".prefab")]), 3)
        for name in ("ballesta", "arquero", "catapulta"):
            path = prefix+"/Prefabs/"+name+".prefab"
            self.assertIn(contents[path].encode(), scene)
            definition = data[prefix+"/Definitions/"+name+".asset"][0]
            self.assertIn(b"pixelsPerUnit: 100", definition)
            self.assertIn(b"target", data[path][0])
        map_png, meta = data[prefix+"/Art/Mapa.png"]
        self.assertEqual(Image.open(io.BytesIO(map_png)).size, (160,90))
        self.assertIn(b"spritePixelsToUnits: 50", meta)
        self.assertIn(b"spritePixelsToUnits: 100", data[prefix+"/Art/Enemigo.png"][1])
        self.assertIn("Assets/TowerSpritePipeline/Runtime/TurretActor.cs", contents)
        self.assertIn("Assets/TowerSpritePipeline/Editor/TurretSceneCheck.cs", contents)
        portable = json.loads(data[prefix+"/Scenes/Disposicion.json"][0])
        self.assertEqual(portable["map"], "../Art/Mapa.png")
        self.assertEqual(portable["placements"], self.layout["placements"])

    def test_repeatable_exports_preserve_guids_and_do_not_replace_an_existing_file(self):
        first = self.cli()
        self.assertEqual(first.returncode, 0, first.stderr)
        content = self.destination.read_bytes()
        self.assertNotEqual(self.cli().returncode, 0)
        self.assertEqual(self.destination.read_bytes(), content)
        other = self.root/"Segundo.unitypackage"
        self.assertEqual(self.cli(other).returncode, 0)
        self.assertEqual(other.read_bytes(), content)

    def test_bad_calibration_and_missing_placement_do_not_publish(self):
        for key, value in (("pixels_per_unit", 0), ("art_scale", float("nan")),
                           ("enemy_speed_px_s", -1), ("enemy_path", [[40,45],[40,45]]),
                           ("placements", self.layout["placements"][:2]),
                           ("enemy_path", [[16,8],[161,100]])):
            with self.subTest(field=key):
                original = self.layout[key]
                self.layout[key] = value
                result = self.cli()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(key, result.stderr)
                self.assertFalse(self.destination.exists())
                self.layout[key] = original

    def test_editor_check_reports_a_dangling_guid_in_a_complete_archive(self):
        from unity_package import write_package, asset_meta
        files = {"Assets/Prueba.asset": (b"%YAML 1.1\nm_Script: {fileID: 11500000, guid: "
                                       + b"e"*32 + b", type: 3}\n", asset_meta("Assets/Prueba.asset"))}
        with self.assertRaisesRegex(ValueError, "GUID"):
            write_package(self.destination, files)
        self.assertFalse(self.destination.exists())

    def test_existing_guid_does_not_hide_a_broken_component_or_sprite_file_id(self):
        from unity_package import asset_meta, write_package
        from unity_turret_assets import guid
        texture = "Assets/Pieza.png"
        definition = "Assets/Torre.asset"
        for ref in ("{fileID: 17}", "{fileID: 42, guid: "+guid(texture)+", type: 3}"):
            with self.subTest(ref=ref):
                content = ("--- !u!114 &11400000\nMonoBehaviour:\n  baseSprite: "+ref+"\n").encode()
                files = {texture: ((self.root/"mapa.png").read_bytes(), asset_meta(texture,sprite_ppu=100)),
                         definition: (content,asset_meta(definition))}
                with self.assertRaisesRegex(ValueError,"fileID"):
                    write_package(self.destination, files)
                self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
