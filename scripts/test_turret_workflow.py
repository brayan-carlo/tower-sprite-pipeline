import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

import turret_workflow as workflow


DIRECTIONS = "e se s sw w nw n ne".split()
PHASES = "ready prepare release reload".split()


def fixture(root):
    size = (24, 20)
    for name, color, xy in [
        ("base", "red", (12, 10)), ("back", "orange", (12, 10)),
        ("pose", "blue", (12, 10)), ("front", "green", (12, 10)),
        ("glow", "yellow", (12, 10)), ("ammo", "purple", (2, 2)),
    ]:
        image = Image.new("RGBA", (5, 5) if name == "ammo" else size)
        image.putpixel(xy, Image.new("RGBA", (1, 1), color).getpixel((0, 0)))
        image.save(root / (name + ".png"))
    views = {}
    for index, direction in enumerate(DIRECTIONS):
        views[direction] = {phase: [{"file": "pose.png", "loaded": phase == "ready",
                                     "socket": [12 + index, 10]}] for phase in PHASES}
    return {"schema": "tower_turret_v1", "id": "fixture", "size": size,
            "ground": [12, 17], "pivot": [12, 10], "base": "base.png", "front": "front.png",
            "ambient": [{"id": "fire", "plane": "back", "frame_ms": 90, "frames": ["back.png"]},
                        {"id": "glow", "plane": "front", "frame_ms": 80, "frames": ["glow.png"]}],
            "initial_direction": "ne", "timing_ms": dict(zip(PHASES, [140, 150, 80, 240])),
            "views": views, "projectile": {"file": "ammo.png", "pivot": [2, 2], "rotates": True}}


class TurretTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.spec = fixture(self.root)

    def package(self):
        (self.root / "torreta.json").write_text(json.dumps(self.spec), encoding="utf-8")
        return workflow.load_package(self.root)

    def test_skipped_frames_and_target_jump_at_release(self):
        clock = workflow.CombatClock(self.package().spec)
        path = lambda t: (100, 17) if t < 288 else (-80, 17)
        clock.advance(600, path)
        shot, = [e for e in clock.events if e["event"] == "shot"]
        self.assertGreater(shot["time_ms"], 290)
        self.assertEqual(shot["direction"], "w")
        self.assertEqual(shot["origin"], [16, 10])
        self.assertLess(shot["velocity"][0], 0)
        turns = [DIRECTIONS.index(e["direction"]) for e in clock.events if e["event"] == "turn"]
        self.assertEqual(turns[0], 0)
        self.assertTrue(all((b-a) % 8 in (1, 7) for a,b in zip([7] + turns, turns)))
        second = workflow.CombatClock(self.package().spec)
        for t in range(0, 601, 15):
            second.advance(t, path)
        self.assertEqual(second.events, clock.events)

    def test_hysteresis_at_sector_seam(self):
        clock = workflow.CombatClock(self.package().spec)
        def path(t):
            angle = math.radians(0 if t < 60 else (23 if t % 40 else 21))
            return (12 + 80 * math.cos(angle), 17 + 80 * math.sin(angle))
        clock.advance(600, path)
        self.assertEqual([e["direction"] for e in clock.events if e["event"] == "turn"], ["e"])

    def test_cancel_before_shot_keep_flight_and_reload_after_loss(self):
        clock = workflow.CombatClock(self.package().spec)
        clock.advance(200, lambda t: (98, 17) if t < 190 else None)
        self.assertEqual(clock.phase, "ready")
        self.assertFalse(clock.shots)
        path = lambda t: (98, 17) if t < 550 else None
        clock.advance(560, path)
        shot, = clock.shots
        self.assertEqual(shot.target, (98, 17))
        self.assertGreater(shot.position(650)[0], shot.position(560)[0])
        clock.advance(950, path)
        self.assertEqual(clock.phase, "ready")
        self.assertEqual(len(clock.shots), 1)
        self.assertEqual([e["event"] for e in clock.events].count("cancel"), 1)

    def test_preparing_and_reloading_track_without_restarting(self):
        clock = workflow.CombatClock(self.package().spec)
        path = lambda t: (100, 17) if t < 205 or t >= 415 else (110, 110)
        clock.advance(620, path)
        self.assertEqual([e["phase"] for e in clock.events if e["event"] == "turn"],
                         ["ready", "prepare", "reload"])
        self.assertEqual([e["time_ms"] for e in clock.events if e["event"] == "phase"],
                         [140, 290, 370, 610])

    def test_layer_order_and_depth(self):
        package = self.package()
        expected = [("yellow", None), ("green", "ambient_front"), ("purple", "front"),
                    ("blue", "loaded"), ("orange", "pose")]
        image = workflow.compose_tower(package, "e", "ready", 0, 0)
        for color, remove in expected:
            if remove == "ambient_front":
                package.spec["ambient"].pop()
            elif remove == "front":
                package.spec["front"] = None
            elif remove == "loaded":
                package.spec["views"]["e"]["ready"][0]["loaded"] = False
            elif remove == "pose":
                package.images["pose.png"] = Image.new("RGBA", (24, 20))
            image = workflow.compose_tower(package, "e", "ready", 0, 0)
            self.assertEqual(image.getpixel((12, 10)), Image.new("RGBA", (1,1), color).getpixel((0,0)))
        actor = Image.new("RGBA", (3, 11), "white")
        for feet, color in [(16, "orange"), (17, "white")]:
            scene = Image.new("RGBA", (24, 20))
            workflow.compose_actors(scene, image, (0,0), 17, actor, (12, feet))
            self.assertEqual(scene.getpixel((12, 10)), Image.new("RGBA", (1,1), color).getpixel((0,0)))

    def test_bad_packages_fail_during_load(self):
        for key, value in [("initial_direction", "ss"), ("ground", [-1, 0]),
                           ("base", "../escape.png"), ("base", "ammo.png"),
                           ("ambient", [{"id": "x", "plane": "back", "frame_ms": 0, "frames": []}]),
                           ("views", {"e": {}})]:
            previous = self.spec[key]
            with self.subTest(key=key, value=value):
                self.spec[key] = value
                with self.assertRaises(ValueError):
                    self.package()
                self.spec[key] = previous

    def test_scaled_loaded_ammo_preserves_local_pivot_before_rotation(self):
        ammo = Image.new("RGBA", (9, 3))
        for x in range(9):
            ammo.putpixel((x, 1), (255, 0, 255, 255))
        ammo.save(self.root / "ammo.png")
        self.spec["projectile"]["pivot"] = [0, 1]
        self.spec["front"] = None
        self.spec["ambient"] = []
        self.spec["views"]["e"]["ready"][0].update(ammo_scale=.5, ammo_angle=90)
        rendered = workflow.compose_tower(self.package(), "e", "ready", 0, 0)
        magenta = [(x,y) for x in range(24) for y in range(20)
                   if rendered.getpixel((x,y)) == (255,0,255,255)]
        self.assertEqual(magenta, [(12, y) for y in range(10, 14)])
        self.spec["views"]["e"]["ready"][0]["ammo_scale"] = 0
        with self.assertRaisesRegex(ValueError, "ammo_scale"):
            self.package()

    def test_optional_demo_ground_is_visible_in_the_gif(self):
        Image.new("RGB", (80,80), "#643ae4").save(self.root / "ground.png")
        self.spec["demo_ground"] = "ground.png"
        directory = self.root / "ground-demo"
        workflow.demo(self.package(), directory)
        with Image.open(directory / "combate.gif") as decoded:
            color = decoded.convert("RGB").getpixel((0,0))
            self.assertLessEqual(max(abs(a-b) for a,b in zip(color,(100,58,228))), 5)

    def test_northern_leg_clears_an_elevated_sprite_socket(self):
        self.spec["initial_direction"] = "n"
        self.spec["views"]["n"]["release"][0]["socket"] = [12, 1]
        directory = self.root / "high-demo"
        workflow.demo(self.package(), directory)
        trace = json.loads((directory / "recorrido.json").read_text(encoding="utf-8"))
        shot = next(e for e in trace["events"] if e["event"] == "shot")
        self.assertEqual(shot["direction"], "n")
        self.assertLess(shot["velocity"][1], 0)

    def test_idle_with_coprime_clocks_closes_on_an_adjacent_pose(self):
        import turret_demo
        self.spec["timing_ms"]["ready"] = 900
        self.spec["views"]["ne"]["ready"] *= 4
        for layer, n, tick in zip(self.spec["ambient"], (10, 9), (115, 94)):
            layer["frames"] *= n
            layer["frame_ms"] = tick
        self.assertTrue(hasattr(turret_demo, "idle_timing"), "falta selección de cierre de los ritmos")
        length, step, clocks = turret_demo.idle_timing(self.spec)
        self.assertGreaterEqual(length, 3450)
        self.assertLess(length, 10000)
        for channel in clocks:
            self.assertIn(channel["last_frame"], (0, channel["frames"]-1))
            self.assertGreaterEqual(channel["full_cycles"], 3)

    def test_idle_extends_when_the_mechanism_would_skip_its_final_pose(self):
        from turret_demo import idle_timing
        self.spec["views"]["ne"]["ready"] *= 8
        self.spec["ambient"] = [{"id": "bells", "frames": ["back.png"] * 24, "frame_ms": 75}]
        for period in (840, 620):
            with self.subTest(period=period):
                self.spec["timing_ms"]["ready"] = period
                _, _, clocks = idle_timing(self.spec)
                for channel in clocks:
                    self.assertIn(channel["last_frame"], (0, channel["frames"] - 1))
                    self.assertGreaterEqual(channel["full_cycles"], 3)

    def test_preview_crosses_the_visible_tower_on_both_legs(self):
        base = Image.new("RGBA", (24, 20))
        ImageDraw.Draw(base).rectangle((5,4,19,18), fill="maroon")
        base.save(self.root / "base.png")
        directory = self.root / "depth-demo"
        workflow.demo(self.package(), directory)
        trace = json.loads((directory / "recorrido.json").read_text(encoding="utf-8"))
        for leg in (0,1):
            crossed = {f["depth"] for f in trace["frames"]
                       if int(f["time_ms"] // trace["leg_ms"]) == leg and f.get("overlap_pixels", 0) >= 2}
            self.assertEqual(crossed, {"back", "front"})

    def test_later_release_cannot_show_another_loaded_projectile(self):
        self.spec["views"]["nw"]["release"].append({"file": "pose.png", "socket": [12,10], "loaded": True})
        with self.assertRaisesRegex(ValueError, r"nw.release\[1\].loaded"):
            self.package()

    def test_publication_collision_rolls_back_only_its_own_outputs(self):
        import turret_demo
        stage = self.root / "stage"
        stage.mkdir()
        names = ("reposo.gif", "combate.gif", "recorrido.json")
        for name in names:
            (stage / name).write_bytes(b"candidato")
        (self.root / "combate.gif").write_bytes(b"ya existia")
        self.assertTrue(hasattr(turret_demo, "publish"))
        with self.assertRaises(FileExistsError):
            turret_demo.publish(stage, self.root, names)
        self.assertFalse((self.root / "reposo.gif").exists())
        self.assertFalse((self.root / "recorrido.json").exists())
        self.assertEqual((self.root / "combate.gif").read_bytes(), b"ya existia")

    def test_build_cli_exposes_source_recipe_and_destination(self):
        result = subprocess.run([sys.executable, "-B", workflow.__file__, "build", "--help"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for argument in ("source", "recipe", "destination"):
            self.assertIn(argument, result.stdout)

    def test_load_rejects_observed_cloth_with_no_corresponding_track(self):
        self.spec["ambient_review"] = [
            {"id": "paño", "track": "tela-ausente", "moving": [7, 10, 11, 14],
             "anchor": [7, 6, 11, 8]}
        ]
        with self.assertRaises(ValueError):
            self.package()

    def test_frozen_detail_cannot_publish_either_clip_or_a_success_report(self):
        self.spec["ambient_review"] = [
            {"id": "llama", "track": "glow", "moving": [11, 9, 14, 12],
             "anchor": [12, 13, 14, 15]}
        ]
        destination = self.root / "demo-observada"
        with self.assertRaisesRegex(ValueError, "ambiente"):
            workflow.demo(self.package(), destination)
        self.assertFalse(any(destination.iterdir()))

    def test_small_translucent_lantern_keeps_its_amber_tones_in_the_decoded_gif(self):
        import random
        rng = random.Random(199)
        size = self.spec["size"]
        Image.new("RGBA", size, (71, 54, 44, 255)).save(self.root / "base.png")
        for direction, view in self.spec["views"].items():
            for phase, poses in view.items():
                image = Image.new("RGBA", size)
                for y in range(2, 15):
                    for x in range(10, 23):
                        shade = rng.randrange(12, 180)
                        image.putpixel((x, y), (shade+rng.randrange(0,40), shade,
                                                 shade-rng.randrange(0,12), 255))
                path = f"madera-{direction}-{phase}.png"
                image.save(self.root / path)
                poses[0]["file"] = path
        for name, color in (("ambar", (254, 154, 32, 180)), ("brasa", (223, 92, 20, 175))):
            flame = Image.new("RGBA", size)
            ImageDraw.Draw(flame).rectangle((2, 6, 5, 9), fill=color)
            flame.save(self.root / (name + ".png"))
        self.spec["ambient"] = [{"id": "luz", "plane": "front", "frame_ms": 100,
                                  "frames": ["ambar.png", "brasa.png"]}]
        self.spec["ambient_review"] = [
            {"id": "farol", "track": "luz", "moving": [2, 6, 6, 10], "anchor": [2, 3, 5, 5]}]
        package = self.package()
        destination = self.root / "luz-en-el-gif"
        workflow.demo(package, destination)
        with Image.open(destination / "reposo.gif") as gif:
            for t in (0, 100):
                gif.seek(t // 50)
                observed = gif.convert("RGB").resize(size, Image.Resampling.NEAREST).getpixel((3, 7))
                source = workflow.compose_tower(package, "ne", "ready", t, t).getpixel((3, 7))[:3]
                self.assertLessEqual(max(abs(a-b) for a,b in zip(source, observed)), 18,
                                     (t, source, observed))

    def test_review_cli_reports_missing_observations_on_an_existing_demo(self):
        destination = self.root / "demo-previa"
        workflow.demo(self.package(), destination)
        result = subprocess.run(
            [sys.executable, "-B", workflow.__file__, "review-ambient", str(self.root), str(destination)],
            capture_output=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(json.loads(result.stdout)["passed"])

    def test_elevated_release_retains_art_pose_then_reaches_frozen_point(self):
        self.spec["initial_direction"] = "n"
        self.spec["ground"] = [12, 18]
        self.spec["views"]["n"]["release"][0].update(socket=[12, 3], ammo_angle=-90, ammo_scale=.51)
        clock = workflow.CombatClock(self.package().spec)
        target = (9, 3)
        clock.advance(290, lambda t: target)
        shot, = clock.shots
        self.assertTrue(hasattr(shot, "appearance"), "el vuelo debe mantener ángulo y escala de la pose")
        self.assertEqual(shot.appearance(290), (-90, .51))
        x, y = shot.position(320)
        self.assertLess(y, 3)
        self.assertGreater(3-y, abs(x-12))
        self.assertLess(shot.appearance(320)[1], .60)
        arrival = shot.started + shot.travel_ms
        self.assertAlmostEqual(shot.position(arrival)[0], target[0])
        self.assertAlmostEqual(shot.position(arrival)[1], target[1])
        future = [shot.position(t) for t in (320,400,arrival,arrival+30)]
        clock.advance(1100, lambda t: (100,17) if t < 600 else None)
        self.assertEqual([shot.position(t) for t in (320,400,arrival,arrival+30)], future)

    def test_stone_arc_reaches_same_frozen_point_as_straight_projection(self):
        self.spec["projectile"].update(rotates=False, arc_px=7)
        clock = workflow.CombatClock(self.package().spec)
        target = (100,17)
        clock.advance(290, lambda t: target)
        shot, = clock.shots
        self.assertTrue(hasattr(shot, "travel_ms"))
        midpoint = shot.position(shot.started + shot.travel_ms/2)
        self.assertAlmostEqual(midpoint[1], (target[1] + shot.origin[1])/2 - 7)
        self.assertAlmostEqual(shot.position(shot.started + shot.travel_ms)[0], target[0])
        self.spec["projectile"]["arc_px"] = -1
        with self.assertRaisesRegex(ValueError, "arc_px"):
            self.package()

    def test_demo_outputs_and_no_overwrite(self):
        package = self.package()
        destination = self.root / "demo"
        workflow.demo(package, destination)
        trace = json.loads((destination / "recorrido.json").read_text(encoding="utf-8"))
        self.assertEqual({f["depth"] for f in trace["frames"]}, {"back", "front"})
        self.assertEqual({f["direction"] for f in trace["frames"]}, set(DIRECTIONS))
        self.assertTrue("combat_wrap" in trace)
        self.assertEqual(trace["combat_wrap"], {"direction": "ne", "phase": "ready", "phase_ms": 0})
        self.assertTrue({"prepare", "reload"} <= {e["phase"] for e in trace["events"] if e["event"] == "turn"})
        by_time = {f["time_ms"]: f for f in trace["frames"]}
        for shot in (e for e in trace["events"] if e["event"] == "shot"):
            self.assertIn(shot["time_ms"], by_time, "GIF debe incluir el instante exacto de suelta")
            release = by_time[shot["time_ms"]]
            self.assertEqual((release["phase"], release["phase_ms"]), ("release", 0))
            sprite = next(f for f in release["flight"] if f["number"] == shot["number"])
            self.assertEqual(sprite["position"], shot["origin"])
        for name in ("reposo", "combate"):
            with Image.open(destination / (name + ".gif")) as gif:
                self.assertEqual(gif.info["loop"], 0)
                gif.seek(gif.n_frames - 1)
        with Image.open(destination / "combate.gif") as gif:
            self.assertEqual(gif.n_frames, len(trace["frames"]))
            for index, frame in enumerate(trace["frames"]):
                if frame["phase"] == "release" and frame["phase_ms"] == 0:
                    gif.seek(index)
                    pos = frame["flight"][-1]["position"]
                    scale = trace["combat_display_scale"]
                    point = tuple(int((v+origin+.5) * scale)
                                  for v,origin in zip(pos, trace["tower_origin_on_canvas"]))
                    expected = (255,255,0) if pos == [12,10] else (128,0,128)
                    self.assertEqual(gif.convert("RGB").getpixel(point), expected)
        with self.assertRaises(FileExistsError):
            workflow.demo(package, destination)


if __name__ == "__main__":
    unittest.main()
