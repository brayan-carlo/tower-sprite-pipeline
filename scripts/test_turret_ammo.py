"""Check which piece carries the projectile and what reaches the saved combat GIF."""
import copy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from test_turret_articulation import sample_rig
from test_turret_workflow import fixture
from turret_articulation_build import bake_articulation
from turret_combat import CombatClock
from turret_workflow import demo, load_package


def save_spec(folder, spec):
    (folder / "torreta.json").write_text(json.dumps(spec), encoding="utf-8")


class AmmoTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.spec = fixture(self.source)

    def moving_cup(self):
        save_spec(self.source, self.spec)
        Image.new("RGBA", (100, 50), "#ab8133").save(self.source / "head.png")
        rig = sample_rig()
        rig["registration"] = dict(head="head.png", width=13, pivot=[.45, .5], depth=.55)
        # The cup visibly swings between the last held pose and the first free pose.
        rig["phases"]["release"]["curves"]["pin.dx"] = [-.15, 0]
        description = self.root / "rig.json"
        description.write_text(json.dumps(rig), encoding="utf-8")
        return bake_articulation(self.source, description, self.root / "baked")

    def test_rigged_views_match_their_own_moving_cup(self):
        folder = self.moving_cup()
        original = load_package(folder).spec
        view = original["views"]["e"]
        self.assertGreater(math.dist(view["prepare"][-1]["socket"], view["release"][0]["socket"]), 2)
        for direction, phase, index, field, value in [
            ("nw", "release", 0, "socket", [1, 1]),
            ("s", "prepare", -1, "socket", [1, 1]),
            ("ne", "reload", -1, "loaded", False),
            ("e", "release", 0, "ammo_angle", 90),
            ("e", "release", 0, "ammo_angle", None),
            ("se", "ready", 0, "ammo_scale", .15),
        ]:
            with self.subTest(direction=direction, phase=phase, field=field):
                damaged = copy.deepcopy(original)
                pose = damaged["views"][direction][phase][index]
                if value is None:
                    del pose[field]
                else:
                    pose[field] = value
                save_spec(folder, damaged)
                with self.assertRaisesRegex(ValueError, field):
                    load_package(folder)

    def test_hand_drawn_views_keep_their_authored_release(self):
        view = self.spec["views"]["e"]
        view["prepare"][-1].update(socket=[20, 13], loaded=True)
        view["release"][0].update(socket=[17, 2], ammo_angle=-35)
        self.spec["initial_direction"] = "e"
        save_spec(self.source, self.spec)
        clock = CombatClock(load_package(self.source).spec).advance(290, lambda _: (100, 17))
        self.assertEqual(clock.shots[0].origin, (17, 2))
        self.assertEqual(clock.shots[0].appearance(290), (-35, 1))

    def test_feed_must_reach_the_cup_before_a_visible_handoff(self):
        folder = self.moving_cup()
        description = folder / "articulacion" / "rig.json"
        original = json.loads(description.read_text(encoding="utf-8"))
        for phase in ("prepare", "release"):
            with self.subTest(phase=phase):
                rig = copy.deepcopy(original)
                rig["feed"] = {"from": [.4, .3], phase: [0]}
                description.write_text(json.dumps(rig), encoding="utf-8")
                output = self.root / ("bad-feed-" + phase)
                with self.assertRaisesRegex(ValueError, "feed"):
                    bake_articulation(folder, description, output)
                self.assertFalse(output.exists())

    def test_invisible_projectile_is_rejected_even_with_a_valid_pivot(self):
        save_spec(self.source, self.spec)
        Image.new("RGBA", (5, 5), (120, 60, 20, 0)).save(self.source / "ammo.png")
        with self.assertRaisesRegex(ValueError, "projectile.file"):
            load_package(self.source)

    def test_gif_shows_the_loaded_sector_that_was_already_visible_before_release(self):
        self.spec["initial_direction"] = "sw"
        self.spec["timing_ms"] = dict(ready=590, prepare=480, release=190, reload=930)
        for view in self.spec["views"].values():
            view["prepare"][-1]["loaded"] = True
        save_spec(self.source, self.spec)
        destination = self.root / "demo"
        demo(load_package(self.source), destination)
        trace = json.loads((destination / "recorrido.json").read_text(encoding="utf-8"))
        events = trace["events"]
        shot = next(event for event in events if event["event"] == "shot")
        turn = next(event for event in events if event["event"] == "turn" and event["direction"] == "w")
        self.assertEqual((turn["time_ms"], shot["time_ms"], shot["direction"]), (1020, 1070, "w"))
        index = next(i for i, frame in enumerate(trace["frames"]) if frame["time_ms"] == shot["time_ms"])
        before, release = trace["frames"][index-1:index+1]
        self.assertEqual((before["direction"], before["phase"]), ("w", "prepare"))
        self.assertEqual((release["phase"], release["flight"][0]["position"]), ("release", [16, 10]))
        with Image.open(destination / "combate.gif") as gif:
            point = tuple(int((x + offset + .5) * trace["combat_display_scale"])
                          for x, offset in zip((16, 10), trace["tower_origin_on_canvas"]))
            for i in (index-1, index):
                gif.seek(i)
                self.assertEqual(gif.convert("RGB").getpixel(point), (128, 0, 128))


if __name__ == "__main__":
    unittest.main()
