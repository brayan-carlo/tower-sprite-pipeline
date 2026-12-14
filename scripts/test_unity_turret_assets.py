"""Verify serialized references and the initial state Unity displays before Play."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image
from test_turret_workflow import fixture
from turret_workflow import compose_actors, load_package

try:
    import yaml
except ImportError:
    yaml = None  # Optional independent parser. The reference audit is stdlib-only.

import unity_turret_assets as exporter


HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)\n(\w+):\n", re.MULTILINE)
REFERENCE = re.compile(r"{fileID: (-?\d+)(?:, guid: ([0-9a-f]{32}), type: (\d+))?}")
ROOT = "Assets/TowerSpritePipeline/bosque"
RUNTIME = "Assets/TowerSpritePipeline/Runtime/"
UNITY_YAML_MERGE = os.environ.get("UNITY_YAML_MERGE") or shutil.which("UnityYAMLMerge")


def documents(source):
    matches = list(HEADER.finditer(source))
    records = {}
    for index, header in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        local_id = int(header[2])
        if local_id in records:
            raise AssertionError(f"fileID duplicado: {local_id}")
        records[local_id] = (int(header[1]), header[3], source[header.end():end])
    return records


def parsed(source):
    return {key: (kind, yaml.safe_load(body)) for key, (_, kind, body) in documents(source).items()}


def of_type(records, kind):
    return [(key, obj) for key, (name, obj) in records.items() if kind == name]


class UnityTurretAssets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        recipe = fixture(self.directory)
        recipe.update(id='Faro: "Norte" 🧭', unity_file_id="faro-norte", initial_direction="w", ground=[6, 17])
        recipe["ambient"][0]["id"] = 'Paño: "antiguo"'
        recipe["views"]["w"]["ready"][0].update(ammo_angle=90, ammo_scale=0.5)
        recipe["projectile"]["pivot"] = [1, 3]
        (self.directory / "torreta.json").write_text(json.dumps(recipe), encoding="utf-8")
        self.package = load_package(self.directory)
        self.textures = {name: ROOT + "/Art/" + name for name in self.package.images}
        self.definition = ROOT + "/Definitions/faro-norte.asset"
        self.prefab = ROOT + "/Prefabs/faro-norte.prefab"
        self.map = ROOT + "/Art/mapa.png"
        self.enemy = ROOT + "/Art/lobo.png"
        self.layout = {
            "pixels_per_unit": 10, "art_scale": 0.5,
            "placements": [{"turret": "faro-norte", "ground": [55, 60]},
                           {"turret": "faro-norte", "ground": [145, 30]}],
            "enemy_path": [[80, 25], [120, 85], [110, 30]], "enemy_speed_px_s": 30,
            "enemy_size": [12, 20], "enemy_ground": [3, 16],
        }

    def assets(self):
        return exporter.turret_assets(self.package, ROOT, self.textures, 10)

    def scene(self):
        return exporter.scene_asset(ROOT, self.layout, (200, 100), self.map, self.enemy,
                                    {"faro-norte": self.prefab})

    def test_actor_depth_matches_the_compositor_before_at_and_after_contact(self):
        tower = Image.new("RGBA", (5, 6), "blue")
        enemy = Image.new("RGBA", (5, 6), "red")
        self.layout["placements"] = [{"turret": "faro-norte", "ground": [80, 45]}]
        for ppu in (50, 100, 256):
            for scale in (.5, 1.0):
                for feet in (44, 45, 46):
                    with self.subTest(ppu=ppu, scale=scale, feet=feet):
                        self.layout.update(pixels_per_unit=ppu, art_scale=scale, enemy_path=[[80, feet], [70, 50]])
                        scene = exporter.scene_asset(ROOT, self.layout, (160, 90), self.map, self.enemy,
                                                     {"faro-norte": self.prefab})
                        background, actor = map(int, re.findall(r"m_SortingOrder: (-?\d+)", scene))
                        order = int(re.search(r'propertyPath: "m_SortingOrder"\s+value: (-?\d+)', scene)[1])
                        frame = Image.new("RGBA", (160, 90))
                        compose_actors(frame, tower, (78, 40), 45, enemy, (80, feet))
                        self.assertGreater(min(actor, order), background)
                        self.assertNotEqual(actor, order)
                        self.assertEqual(actor > order, frame.getpixel((80, 42)) == enemy.getpixel((2, 2)))

    def test_fractional_levels_are_unique_sorted_and_independent_of_input_order(self):
        self.layout.update(pixels_per_unit=256, enemy_path=[[0, 45.125], [10, 45.25]],
                           placements=[{"turret": "faro-norte", "ground": [x, y]}
                                       for x, y in enumerate((45.25, 45.125, 45.25, 45.124))])
        scene = self.scene()
        actor = int(re.findall(r"m_SortingOrder: (-?\d+)", scene)[1])
        orders = list(map(int, re.findall(r'propertyPath: "m_SortingOrder"\s+value: (-?\d+)', scene)))
        self.assertEqual(orders[0], orders[2])
        self.assertLess(orders[3], orders[1])
        self.assertLess(orders[1], actor)
        self.assertLess(actor, orders[0])

    def test_unrepresentable_depths_fail_before_serializing_an_ambiguous_scene(self):
        self.layout["placements"][0]["ground"][1] = 30.00000001
        with self.assertRaisesRegex(ValueError, "float32"):
            self.scene()
        self.layout["placements"].pop(0)
        self.layout["enemy_path"][0][1] = 29.99999999
        with self.assertRaisesRegex(ValueError, "float32"):
            self.scene()
        self.layout["placements"] = [{"turret": "faro-norte", "ground": [1, i / 1000]}
                                     for i in range(16001)]
        with self.assertRaisesRegex(ValueError, "16000"):
            self.scene()

    def test_unicode_names_are_escaped_across_document_boundaries(self):
        for name, source in self.assets().items():
            with self.subTest(path=name):
                self.assertTrue(source.isascii(), "UnityYAMLMerge 2022.3 loses the next document after raw UTF-8")

    @unittest.skipUnless(UNITY_YAML_MERGE, "UnityYAMLMerge disponible por PATH o UNITY_YAML_MERGE")
    def test_unity_reader_accepts_each_asset_with_unicode_names(self):
        for name, source in {**self.assets(), "Demo.unity": self.scene()}.items():
            with self.subTest(path=name):
                output = self.directory / Path(name).name
                output.write_bytes(source.encode("utf-8"))
                result = subprocess.run([UNITY_YAML_MERGE, "diff", str(output), str(output)],
                                        capture_output=True, text=True, errors="replace", timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_serialized_reference_resolves_with_its_native_type(self):
        artists = self.assets()
        self.assertEqual(set(artists), {self.definition, self.prefab})
        self.assertEqual(artists, self.assets())
        self.assertEqual(self.scene(), self.scene())
        scripts = ["TurretDefinition", "TurretActor", "TurretPatrol", "TurretMapCamera"]
        external = {exporter.guid(RUNTIME + name + ".cs"): (3, {11500000}) for name in scripts}
        external.update({exporter.guid(path): (3, {21300000}) for path in [*self.textures.values(), self.map, self.enemy]})
        external["0000000000000000f000000000000000"] = (0, {10754})
        external[exporter.guid(self.definition)] = (2, set(documents(artists[self.definition])))
        external[exporter.guid(self.prefab)] = (3, {100100000, *documents(artists[self.prefab])})
        for asset in [*artists.values(), self.scene()]:
            self.assertTrue(asset.startswith("%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n"))
            entries = documents(asset)
            self.assertTrue(entries)
            self.assertEqual(len(entries), asset.count("--- !u!"))
            for _, (_, _, serialized) in entries.items():
                refs = REFERENCE.findall(serialized)
                self.assertEqual(len(refs), serialized.count("{fileID:"))
                for number, guid, kind in refs:
                    if guid:
                        ref_type, ids = external[guid]
                        self.assertEqual(int(kind), ref_type)
                        self.assertIn(int(number), ids)
                    else:
                        self.assertIn(int(number), {0, *entries})

    @unittest.skipUnless(yaml, "PyYAML opcional para análisis independiente de documentos")
    def test_definition_and_prefab_preserve_authored_pose_layering_and_projectile_pivot(self):
        sources = self.assets()
        definition, = of_type(parsed(sources[self.definition]), "MonoBehaviour")
        self.assertEqual(definition[0], 11400000)
        fields = definition[1]
        self.assertEqual(fields["m_Script"]["guid"], exporter.guid(RUNTIME + "TurretDefinition.cs"))
        self.assertEqual(fields["m_Name"], "faro-norte")
        self.assertEqual(fields["turretId"], 'Faro: "Norte" 🧭')
        self.assertEqual(fields["canvasSize"], {"x": 24, "y": 20})
        self.assertEqual(fields["pixelsPerUnit"], 10)
        self.assertEqual(fields["initialDirection"], 4)
        self.assertEqual(fields["timingMs"], "8c0000009600000050000000f0000000")
        self.assertEqual([v["ready"][0]["socket"]["x"] for v in fields["views"]], list(range(12, 20)))
        self.assertTrue(all(len(view[phase]) == 1 for view in fields["views"]
                            for phase in ("ready", "prepare", "release", "reload")))
        pose = fields["views"][4]["ready"][0]
        self.assertEqual((pose["loaded"], pose["hasAngle"], pose["ammoAngle"], pose["ammoScale"]), (1, 1, 90, 0.5))
        self.assertEqual(fields["views"][1]["release"][0]["hasAngle"], 0)
        self.assertEqual(fields["ambient"][0]["id"], 'Paño: "antiguo"')
        self.assertEqual([track["front"] for track in fields["ambient"]], [0, 1])

        prefab = parsed(sources[self.prefab])
        actor, = [o for _, o in of_type(prefab, "MonoBehaviour")]
        self.assertEqual(actor["definition"]["guid"], exporter.guid(self.definition))
        group, = [o for _, o in of_type(prefab, "SortingGroup")]
        self.assertEqual(group["m_GameObject"], actor["m_GameObject"])
        self.assertEqual(group["m_SortAtRoot"], 1)
        root_id = actor["m_GameObject"]["fileID"]
        root = prefab[root_id][1]
        self.assertEqual(root["m_Name"], "faro-norte")
        transforms = {t["m_GameObject"]["fileID"]: (k, t) for k, t in of_type(prefab, "Transform")}
        root_transform_id, root_transform = transforms[root_id]
        self.assertEqual(root_transform["m_Father"]["fileID"], 0)
        self.assertIn(root_transform_id, [c["component"]["fileID"] for c in root["m_Component"]])
        children = [ref["fileID"] for ref in root_transform["m_Children"]]
        self.assertEqual(len(children), 6)
        ambient = actor["ambientRenderers"]
        ordered = [actor["baseRenderer"], ambient[0], actor["bodyRenderer"], actor["ammoRenderer"],
                   actor["frontRenderer"], ambient[1]]
        sprite_names = ["base.png", "back.png", "pose.png", "ammo.png", "front.png", "glow.png"]
        orders = []
        for field, sprite_name in zip(ordered, sprite_names):
            sr = prefab[field["fileID"]][1]
            self.assertEqual(sr["m_Sprite"]["guid"], exporter.guid(self.textures[sprite_name]))
            self.assertEqual(sr["m_Enabled"], 1)
            self.assertEqual(sr["m_Color"], {"r": 1, "g": 1, "b": 1, "a": 1})
            self.assertEqual(sr["m_Materials"][0]["fileID"], 10754)
            key, tr = transforms[sr["m_GameObject"]["fileID"]]
            self.assertIn(key, children)
            self.assertEqual(tr["m_Father"]["fileID"], root_transform_id)
            self.assertIn(field["fileID"], [c["component"]["fileID"] for c in prefab[sr["m_GameObject"]["fileID"]][1]["m_Component"]])
            if sprite_name == "ammo.png":
                self.assertAlmostEqual(tr["m_LocalPosition"]["x"], 1.05)
                self.assertAlmostEqual(tr["m_LocalPosition"]["y"], 0.625)
                self.assertAlmostEqual(tr["m_LocalRotation"]["z"], -math.sqrt(0.5))
                self.assertAlmostEqual(tr["m_LocalRotation"]["w"], math.sqrt(0.5))
                self.assertEqual(tr["m_LocalScale"], {"x": 0.5, "y": 1, "z": 1})
            else:
                self.assertEqual(tr["m_LocalPosition"], {"x": 0.6, "y": 0.7, "z": 0})
            orders.append(sr["m_SortingOrder"])
        self.assertEqual(orders, sorted(set(orders)))
        self.assertGreater(orders[4] - orders[3], 1, "debe caber vuelo por detrás del parapeto")

    @unittest.skipUnless(yaml, "PyYAML opcional para análisis independiente de documentos")
    def test_scene_uses_true_prefab_instances_aiming_at_the_same_moving_enemy(self):
        prefab = parsed(self.assets()[self.prefab])
        scene = parsed(self.scene())
        scripts = {o["m_Script"]["guid"]: o for _, o in of_type(scene, "MonoBehaviour")}
        patrol = scripts[exporter.guid(RUNTIME + "TurretPatrol.cs")]
        camera_size = scripts[exporter.guid(RUNTIME + "TurretMapCamera.cs")]["mapSize"]
        self.assertEqual(camera_size, {"x": 20, "y": 10})
        camera, = [o for _, o in of_type(scene, "Camera")]
        self.assertEqual(camera["orthographic"], 1)
        self.assertEqual(scene[camera["m_GameObject"]["fileID"]][1]["m_TagString"], "MainCamera")
        self.assertGreaterEqual(camera["orthographic size"], 5)
        transforms = {o["m_GameObject"]["fileID"]: (k, o) for k, o in of_type(scene, "Transform")}
        self.assertEqual(transforms[camera["m_GameObject"]["fileID"]][1]["m_LocalPosition"]["z"], -10)
        self.assertEqual(patrol["waypoints"], [{"x": -2, "y": 2.5}, {"x": 2, "y": -3.5}, {"x": 1, "y": 2}])
        self.assertEqual(patrol["speed"], 3)
        feet, enemy_root = transforms[patrol["m_GameObject"]["fileID"]]
        self.assertEqual(enemy_root["m_LocalPosition"], {"x": -2, "y": 2.5, "z": 0})
        enemy_body = scene[patrol["body"]["fileID"]][1]
        self.assertEqual(enemy_body["m_Sprite"]["guid"], exporter.guid(self.enemy))
        self.assertEqual(patrol["towerWorldY"], [2, -1])
        self.assertEqual(enemy_body["m_SortingOrder"], -4)
        _, body_transform = transforms[enemy_body["m_GameObject"]["fileID"]]
        self.assertEqual(body_transform["m_Father"]["fileID"], feet)
        self.assertEqual(body_transform["m_LocalPosition"], {"x": 0.15, "y": 0.3, "z": 0})
        map_renderer, = [o for _, o in of_type(scene, "SpriteRenderer") if o["m_Sprite"]["guid"] == exporter.guid(self.map)]
        self.assertEqual(map_renderer["m_SortingOrder"], -32760)
        instances = of_type(scene, "PrefabInstance")
        self.assertEqual(len(instances), 2)
        root_orders = [tr["m_RootOrder"] for _, tr in transforms.values() if tr["m_Father"]["fileID"] == 0]
        for (_, instance), coords in zip(instances, [(-4.5, -1, 2), (4.5, 2, -2)]):
            self.assertEqual(instance["m_Modification"]["m_TransformParent"]["fileID"], 0)
            self.assertEqual(instance["m_SourcePrefab"], {"fileID": 100100000, "guid": exporter.guid(self.prefab), "type": 3})
            overrides = {m["propertyPath"]: m for m in instance["m_Modification"]["m_Modifications"]}
            root_orders.append(int(overrides["m_RootOrder"]["value"]))
            self.assertEqual(overrides["target"]["objectReference"]["fileID"], feet)
            self.assertIs(scene[overrides["depthReference"]["objectReference"]["fileID"]][1], patrol)
            actor = prefab[overrides["target"]["target"]["fileID"]][1]
            self.assertEqual(actor["m_Script"]["guid"], exporter.guid(RUNTIME + "TurretActor.cs"))
            self.assertEqual(prefab[overrides["m_SortingOrder"]["target"]["fileID"]][0], "SortingGroup")
            self.assertEqual(prefab[overrides["m_LocalPosition.x"]["target"]["fileID"]][0], "Transform")
            self.assertEqual([float(overrides[p]["value"]) for p in ("m_LocalPosition.x", "m_LocalPosition.y", "m_SortingOrder")], list(coords))
        self.assertEqual(sorted(root_orders), list(range(5)))

    @unittest.skipUnless(yaml, "PyYAML opcional para análisis independiente de documentos")
    def test_far_apart_world_heights_stay_inside_the_sorting_range(self):
        self.layout.update(pixels_per_unit=1, enemy_path=[[0, 0], [1000, 1000]],
                           placements=[{"turret": "faro-norte", "ground": [500, 497.655]},
                                       {"turret": "faro-norte", "ground": [500, 900]}])
        source = exporter.scene_asset(ROOT, self.layout, (1000, 1000), self.map, self.enemy,
                                      {"faro-norte": self.prefab})
        scene = parsed(source)
        orders = [m["value"] for _, obj in of_type(scene, "PrefabInstance")
                  for m in obj["m_Modification"]["m_Modifications"] if m["propertyPath"] == "m_SortingOrder"]
        self.assertEqual(orders, [-2, 2])
        enemy, = [sr for _, sr in of_type(scene, "SpriteRenderer") if sr["m_Sprite"]["guid"] == exporter.guid(self.enemy)]
        self.assertEqual(enemy["m_SortingOrder"], -4)

    def test_unloaded_initial_pose_and_missing_optional_layers_remain_valid(self):
        self.package.spec.update(front=None, ambient=[])
        self.package.spec["views"]["w"]["ready"][0]["loaded"] = False
        assets = self.assets()
        prefab = documents(assets[self.prefab])
        actor, = [s for _, name, s in prefab.values() if name == "MonoBehaviour"]
        ammo_id = int(re.search(r"ammoRenderer: {fileID: (\d+)}", actor)[1])
        self.assertRegex(prefab[ammo_id][2], r"m_Enabled: 0\n")
        self.assertIn("ambientRenderers: []", actor)
        self.assertIn("frontSprite: {fileID: 0}", assets[self.definition])


if __name__ == "__main__":
    unittest.main()
