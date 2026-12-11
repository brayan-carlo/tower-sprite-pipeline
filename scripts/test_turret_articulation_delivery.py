"""Check what the public demo and Unity exporter actually accept as articulated art."""
import json
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from test_turret_articulation import sample_rig
from test_turret_workflow import fixture
from turret_articulation_build import bake_articulation
from turret_articulation_review import review_articulation
from turret_workflow import load_package, demo
import turret_unity


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


class ArticulationDeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.original = self.root / "original"
        self.original.mkdir()
        spec = fixture(self.original)
        spec.update(size=[128,96], pivot=[64,48], ground=[64,90])
        for name in ("base","pose","back","front","glow"):
            Image.new("RGBA", (128,96)).save(self.original / (name+".png"))
        save(self.original/"torreta.json", spec)
        master = Image.new("RGBA", (100,50))
        draw = ImageDraw.Draw(master)
        draw.rectangle((6,23,84,40), fill="#357951")
        draw.rectangle((40,4,76,24), fill="#eeb441")
        draw.rectangle((77,8,96,17), fill="#f8ece2")
        master.save(self.original/"master.png")
        self.rig = sample_rig()
        self.rig["registration"] = dict(head="master.png", width=58, pivot=[.45,.5], depth=.55)
        for mark in self.rig["witnesses"]:
            mark["expect"] = "moving"
        self.rig["witnesses"].append(dict(label="soporte", part="core", xy=[.18,.68], expect="fixed"))
        self.layout = dict(pack_id="qa", map="map.png", pixels_per_unit=100, art_scale=.4,
                           enemy_speed_px_s=40, placements=[dict(turret="fixture",ground=[64,82])],
                           enemy_path=[[20,60],[105,60]])
        Image.new("RGB",(128,96),"#294652").save(self.root/"map.png")

    def bake(self):
        rig_file = self.root/"rig.json"
        save(rig_file,self.rig)
        return bake_articulation(self.original,rig_file,self.root/"baked")

    def export(self, directories):
        path = self.root/"layout.json"
        save(path,self.layout)
        return turret_unity.export_unity(self.root/"result.unitypackage",path,directories)

    def test_a_working_joint_cannot_mask_a_frozen_required_one(self):
        for phase in self.rig["phases"].values():
            phase["curves"].pop("pin.dx",None)
        baked = self.bake()
        report = review_articulation(baked,.4)
        self.assertFalse(report["passed"])
        self.assertIn("jaw",report["visible_articulated_parts"])
        with self.assertRaisesRegex(ValueError, "pasador"):
            self.export([baked])
        self.assertFalse((self.root/"result.unitypackage").exists())
        with self.assertRaisesRegex(ValueError, "pasador"):
            demo(load_package(baked),self.root/"demo")
        self.assertFalse((self.root/"demo/reposo.gif").exists())

    def test_fixed_witness_can_be_the_pivot_of_a_rotating_piece(self):
        self.rig["witnesses"].append(dict(label="perno",part="jaw",xy=[.45,.5],expect="fixed"))
        baked = self.bake()
        report = review_articulation(baked,.4)
        self.assertTrue(report["passed"], report)
        self.assertIn("perno",report["fixed_references"])

    def test_idle_motion_does_not_prove_an_authored_combat_gesture(self):
        for phase in self.rig["phases"].values():
            phase["curves"] = {}
        self.rig["phases"]["ready"]["curves"] = {"jaw.hinge":[0,40,0], "pin.dx":[0,.15,0]}
        self.rig["witnesses"][0]["phases"] = ["prepare","release","reload"]
        report = review_articulation(self.bake(),.4)
        self.assertFalse(report["passed"])
        self.assertIn("mordaza"," ".join(report["failures"]))

    def test_single_release_pose_may_move_relative_to_the_end_of_preparation(self):
        self.rig["phases"]["release"] = {"frames":1, "curves":{"jaw.hinge":[-30]}}
        self.rig["witnesses"][0]["phases"] = ["release"]
        report = review_articulation(self.bake(), .4)
        row = next(item for item in report["observations"] if item["label"] == "mordaza")
        self.assertTrue(report["passed"], report)
        self.assertEqual(row["phase"], "release")

    def test_drifting_support_is_reported(self):
        self.rig["phases"]["prepare"]["curves"]["core.dx"] = [0,.06,0]
        report = review_articulation(self.bake(),.4)
        self.assertFalse(report["passed"])
        self.assertIn("soporte"," ".join(report["failures"]))

    def test_stale_northern_reload_frame_fails_even_outside_peak_motion(self):
        baked = self.bake()
        spec = json.loads((baked/"torreta.json").read_text(encoding="utf-8"))
        Image.new("RGBA",tuple(spec["size"]),"#a500b5").save(baked/"viejo.png")
        spec["views"]["n"]["reload"][-1]["file"] = "viejo.png"
        save(baked/"torreta.json",spec)
        with self.assertRaisesRegex(ValueError, "fixture/n/reload/3"):
            review_articulation(baked,.4)

    def test_unity_uses_layout_scale_for_visible_articulation(self):
        baked = self.bake()
        self.assertTrue(review_articulation(baked,.4)["passed"])
        self.layout["art_scale"] = .0001
        with self.assertRaisesRegex(ValueError, "articulaci|pasador|mordaza"):
            self.export([baked])
        self.assertFalse((self.root/"result.unitypackage").exists())

    def test_collection_releases_previous_decoded_tower_before_loading_the_next(self):
        directories = []
        self.layout["placements"] = []
        for index in range(3):
            directory = self.root/str(index)
            directory.mkdir()
            spec = fixture(directory)
            spec["id"] += str(index)
            save(directory/"torreta.json",spec)
            directories.append(directory)
            self.layout["placements"].append(dict(turret=spec["id"],ground=[40+index*16,72]))
        live = []
        def observe(directory):
            self.assertFalse(any(ref() is not None for ref in live))
            art = load_package(directory)
            live.append(weakref.ref(art.images[art.spec["base"]]))
            return art
        with patch.object(turret_unity,"load_package",side_effect=observe):
            self.assertTrue(self.export(directories).is_file())

    def test_first_bake_from_registered_source_layers_without_inventing_eight_views(self):
        recipe = self.original/"torreta.json"
        spec = json.loads(recipe.read_text(encoding="utf-8"))
        del spec["views"]
        save(recipe,spec)
        with self.assertRaises(ValueError):
            load_package(self.original)
        published = load_package(self.bake())
        self.assertEqual(set(published.spec["views"]), {"e","se","s","sw","w","nw","n","ne"})
        self.assertEqual(published.spec["ground"],spec["ground"])

    def test_editing_the_socket_can_be_rebaked_from_outdated_poses(self):
        baked = self.bake()
        rig_file = baked/"articulacion/rig.json"
        changed = json.loads(rig_file.read_text(encoding="utf-8"))
        changed["socket"]["xy"] = [.81,.25]
        save(rig_file,changed)
        with self.assertRaisesRegex(ValueError,"socket"):
            load_package(baked)
        repaired = bake_articulation(baked,rig_file,self.root/"repaired")
        self.assertEqual(load_package(repaired).spec["id"],"fixture")

    def test_authoring_mode_still_validates_layers_which_will_be_reused(self):
        spec = json.loads((self.original/"torreta.json").read_text(encoding="utf-8"))
        spec.pop("views")
        spec["projectile"]["pivot"] = [400,2]
        save(self.original/"torreta.json",spec)
        with self.assertRaisesRegex(ValueError,"projectile.pivot"):
            self.bake()
        self.assertFalse((self.root/"baked").exists())
