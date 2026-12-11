"""Directional ambient art must retain scene time and stay out of other views."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from test_turret_workflow import fixture
from test_unity_turret_assets import ROOT, UNITY_YAML_MERGE, of_type, parsed, yaml
from turret_ambient_review import _Clip
from turret_demo import idle_timing
from turret_workflow import compose_tower, demo, load_package, paint_front
from unity_turret_assets import turret_assets


DIRECTIONS = "e se s sw w nw n ne".split()
COLORS = [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]
CLEAR = (0, 0, 0, 0)


AMBIENT_PROBE = """using System;
using TowerSpritePipeline;

class AmbientProbe
{
    static void Main()
    {
        var type = typeof(TurretAmbient);
        var directional = type.GetField("directional");
        var matches = type.GetMethod("MatchesDirection");
        var valid = type.GetProperty("HasValidDirection");
        if (directional == null || matches == null || valid == null) {
            Console.WriteLine("MISSING_DIRECTIONAL_COMPATIBILITY");
            return;
        }
        // These are the zero values of an old asset with no directional fields.
        var legacy = new TurretAmbient { direction = 0 };
        string visible = "";
        for (int view = 0; view < 8; view++)
            if ((bool)matches.Invoke(legacy, new object[] {view})) visible += view;
        Console.WriteLine("legacy " + valid.GetValue(legacy, null) + " " + visible);
        foreach (int heading in new int[] {-1,0,1,2,3,4,5,6,7,8}) {
            var track = new TurretAmbient { direction = heading };
            directional.SetValue(track, true);
            visible = "";
            for (int view = 0; view < 8; view++)
                if ((bool)matches.Invoke(track, new object[] {view})) visible += view;
            Console.WriteLine("directed " + heading + " " + valid.GetValue(track, null) + " " + visible);
        }
        legacy.direction = 99;
        Console.WriteLine("global-unused-value " + valid.GetValue(legacy, null));
    }
}
"""


class DirectionalAmbientTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.spec = fixture(self.root)
        self.spec["ambient"] = []
        for name in ("base", "pose", "front"):
            Image.new("RGBA", (24, 20)).save(self.root / (name + ".png"))
        for view in self.spec["views"].values():
            for poses in view.values():
                for pose in poses:
                    pose["loaded"] = False
        for plane, y in (("back", 4), ("front", 6)):
            self.track("global-" + plane, plane, (1, y))
            for index, direction in enumerate(DIRECTIONS):
                self.track(plane + "-" + direction, plane, (3 + index, y), direction)

    def track(self, name, plane, point, direction=None):
        frames = []
        for index, color in enumerate(COLORS):
            image = Image.new("RGBA", (24, 20))
            image.putpixel(point, color)
            path = f"{name}-{index}.png"
            image.save(self.root / path)
            frames.append(path)
        layer = {"id": name, "plane": plane, "frame_ms": 100, "frames": frames}
        if direction is not None:
            layer["direction"] = direction
        self.spec["ambient"].append(layer)

    def package(self):
        (self.root / "torreta.json").write_text(json.dumps(self.spec), encoding="utf-8")
        return load_package(self.root)

    def assert_view(self, image, direction, color, origin=(0, 0), planes=(4, 6)):
        x0, y0 = origin
        for y in planes:
            self.assertEqual(image.getpixel((x0 + 1, y0 + y)), color, "global track")
            for index, other in enumerate(DIRECTIONS):
                self.assertEqual(image.getpixel((x0 + 3 + index, y0 + y)),
                                 color if direction == other else CLEAR, (direction, other, y))

    def test_loading_rejects_invalid_optional_directions(self):
        for invalid in (None, "", "E", "east", "nn", -1, 8, True, [], {}):
            with self.subTest(direction=invalid):
                self.spec["ambient"][0]["direction"] = invalid
                with self.assertRaisesRegex(ValueError, "ambient.direction"):
                    self.package()

    def test_each_view_draws_only_its_front_and_back_tracks_plus_global_art(self):
        package = self.package()
        for direction in DIRECTIONS:
            with self.subTest(direction=direction):
                self.assert_view(compose_tower(package, direction, "ready", 0, 150), direction, COLORS[1])

    def test_turn_and_combat_phase_changes_keep_the_scene_clock(self):
        package = self.package()
        for direction, phase, elapsed, time_ms, color in (
                ("e", "ready", 0, 150, COLORS[1]),
                ("w", "prepare", 0, 250, COLORS[2]),
                ("ne", "release", 0, 350, COLORS[0]),
                ("e", "reload", 180, 450, COLORS[1])):
            with self.subTest(direction=direction, phase=phase):
                self.assert_view(compose_tower(package, direction, phase, elapsed, time_ms), direction, color)

    def test_separate_front_uses_the_active_view_and_legacy_default_at_an_origin(self):
        package = self.package()
        for direction in (None, "s"):
            image = Image.new("RGBA", (30, 26))
            kwargs = {} if direction is None else {"direction": direction}
            paint_front(image, package, 250, (3, 2), **kwargs)
            self.assert_view(image, direction or "ne", COLORS[2], (3, 2), (6,))
            self.assertEqual(image.getpixel((4, 6)), CLEAR, "front pass must not draw back tracks")

    def test_legacy_global_tracks_remain_visible_from_every_view(self):
        self.spec["ambient"] = [layer for layer in self.spec["ambient"] if "direction" not in layer]
        package = self.package()
        for direction in DIRECTIONS:
            image = compose_tower(package, direction, "reload", 100, 250)
            self.assertEqual(image.getpixel((1, 4)), COLORS[2])
            self.assertEqual(image.getpixel((1, 6)), COLORS[2])

    def test_idle_ignores_a_duplicate_static_ready_clock_and_closes_visible_cycles(self):
        ready = self.spec["views"]["ne"]["ready"]
        ready[0].update(ammo_angle=12, ammo_scale=.75)
        ready[:] = [copy.deepcopy(ready[0]) for _ in range(4)]
        self.spec["timing_ms"]["ready"] = 650
        self.spec["ambient"] = [
            {"id": name, "plane": "front", "frames": [f"{name}-{i}.png" for i in range(count)],
             "frame_ms": 100} for name, count in (("wind", 24), ("liquid", 30), ("fire", 8))
        ]
        before = copy.deepcopy(self.spec)
        length, _, channels = idle_timing(self.spec)
        self.assertEqual(length % 12000, 0, "all visible clocks must meet at their exact common seam")
        self.assertNotIn("ready", [channel["id"] for channel in channels])
        self.assertTrue(all(channel["wrap_offset_ms"] == 0 for channel in channels))
        self.assertEqual(self.spec, before, "choosing a visual loop must not alter the combat recipe")

    def test_idle_keeps_ready_poses_with_the_same_file_but_different_complete_content(self):
        self.spec["ambient"] = []
        self.spec["timing_ms"]["ready"] = 650
        original = self.spec["views"]["ne"]["ready"][0]
        for difference in ({"socket": [18, 9]}, {"loaded": True},
                           {"ammo_angle": 90}, {"ammo_scale": .75}):
            with self.subTest(difference=difference):
                self.spec["views"]["ne"]["ready"] = [dict(original), dict(original, **difference)]
                _, _, channels = idle_timing(self.spec)
                ready, = channels
                self.assertEqual((ready["id"], ready["frames"], ready["period_ms"]), ("ready", 2, 650))

    def test_ambient_reviewer_renders_the_current_front_view(self):
        package = self.package()
        palette = Image.new("P", (1, 1))
        palette.putpalette([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255] + [0] * 756)
        clip = _Clip(package, Image.new("RGBA", (24, 20), "black"), palette, (0, 0, 24, 20), True)
        image = clip.render({"direction": "s", "phase": "reload", "phase_ms": 0, "time_ms": 250})
        self.assertEqual(image.getpixel((5, 6)), (0, 0, 255))
        self.assertEqual(image.getpixel((10, 6)), (0, 0, 0), "initial direction must be hidden after a turn")

    def test_exported_combat_gif_uses_the_current_front_view(self):
        Image.new("RGB", (80, 80), "black").save(self.root / "ground.png")
        self.spec.update(demo_ground="ground.png", demo_enemy="ammo.png")
        destination = self.root / "demo"
        demo(self.package(), destination)
        trace = json.loads((destination / "recorrido.json").read_text(encoding="utf-8"))
        origin = trace["tower_origin_on_canvas"]
        scale = trace["combat_display_scale"]
        samples = 0
        with Image.open(destination / "combate.gif") as gif:
            for index, row in enumerate(trace["frames"]):
                if row["direction"] != "s" or row["target"][1] <= 17:
                    continue
                gif.seek(index)
                image = gif.convert("RGB")
                active = tuple(int((p + off + .5) * scale) for p, off in zip((5, 6), origin))
                inactive = tuple(int((p + off + .5) * scale) for p, off in zip((10, 6), origin))
                self.assertEqual(image.getpixel(active), COLORS[row["time_ms"] // 100 % 3][:3])
                self.assertEqual(image.getpixel(inactive), (0, 0, 0))
                samples += 1
        self.assertGreater(samples, 10, "the demo must actually visit the tested sector")

    @unittest.skipUnless(yaml, "PyYAML needed for independent Unity asset parsing")
    def test_unity_definition_and_initial_prefab_preserve_direction_and_legacy_globals(self):
        package = self.package()
        textures = {name: ROOT + "/Art/" + name for name in package.images}
        assets = turret_assets(package, ROOT, textures, 10)
        _, definition = of_type(parsed(assets[ROOT + "/Definitions/fixture.asset"]), "MonoBehaviour")[0]
        self.assertEqual([track.get("direction", -1) for track in definition["ambient"]],
                         [-1, 0, 1, 2, 3, 4, 5, 6, 7] * 2)
        self.assertEqual([track.get("directional", False) for track in definition["ambient"]],
                         [False] + [True] * 8 + [False] + [True] * 8)
        self.assertNotIn("direction", definition["ambient"][0], "retain legacy global YAML")
        self.assertNotIn("directional", definition["ambient"][0], "retain legacy global YAML")
        prefab = parsed(assets[ROOT + "/Prefabs/fixture.prefab"])
        _, actor = of_type(prefab, "MonoBehaviour")[0]
        enabled = [prefab[ref["fileID"]][1]["m_Enabled"] for ref in actor["ambientRenderers"]]
        self.assertEqual(enabled, [1, 0, 0, 0, 0, 0, 0, 0, 1] * 2)

    def test_unity_runtime_keeps_legacy_zero_defaults_global_and_validates_only_directed_tracks(self):
        reference = os.environ.get("UNITY_ENGINE_REFERENCE")
        if not reference and UNITY_YAML_MERGE:
            reference = str(Path(UNITY_YAML_MERGE).with_name("UnityEngine.dll"))
        if not reference or not Path(reference).is_file() or os.name != "nt":
            self.skipTest("Requires official UnityEngine.dll and the Windows CLR compiler")
        framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
        compiler = shutil.which("csc") or str(framework / "csc.exe")
        if not Path(compiler).is_file():
            self.skipTest("Requires csc on Windows")
        harness = self.root / "AmbientProbe.cs"
        executable = self.root / "AmbientProbe.exe"
        harness.write_text(AMBIENT_PROBE, encoding="utf-8")
        cs = Path(__file__).resolve().parents[1] / "assets/unity-turrets/Runtime"
        references = [framework / name for name in
                      ("mscorlib.dll", "System.dll", "System.Core.dll", "System.Runtime.dll", "netstandard.dll")]
        result = subprocess.run([compiler, "-nologo", "-out:" + str(executable),
                                 *["-r:" + str(path) for path in [*references, Path(reference)]],
                                 str(harness), str(cs / "TurretDefinition.cs"), str(cs / "TurretCombatClock.cs")],
                                capture_output=True, text=True, errors="replace", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        shutil.copyfile(reference, self.root / "UnityEngine.dll")
        output = subprocess.check_output([str(executable)], text=True, timeout=30)
        self.assertEqual(output.splitlines(), [
            "legacy True 01234567", "directed -1 False ",
            *[f"directed {view} True {view}" for view in range(8)],
            "directed 8 False ", "global-unused-value True",
        ])


if __name__ == "__main__":
    unittest.main()
