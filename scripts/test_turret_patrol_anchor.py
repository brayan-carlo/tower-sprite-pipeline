"""Exercise the shipped patrol on the CLR with a controlled Unity API boundary."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


PROBE = """using System;
using System.Globalization;
using System.Reflection;
using TowerSpritePipeline;
using UnityEngine;

namespace UnityEngine
{
    public class DefaultExecutionOrderAttribute : Attribute
    {
        public DefaultExecutionOrderAttribute(int order) { }
    }

    public class MinAttribute : Attribute
    {
        public MinAttribute(float min) { }
    }

    public struct Vector2
    {
        public float x, y;
        public Vector2(float x, float y) { this.x = x; this.y = y; }

        public static float Distance(Vector2 a, Vector2 b)
        {
            return (float)Math.Sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
        }

        public static Vector2 Lerp(Vector2 a, Vector2 b, float t)
        {
            return new Vector2(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t);
        }
    }

    public struct Vector3
    {
        public float x, y, z;
        public Vector3(float x, float y, float z) { this.x = x; this.y = y; this.z = z; }
    }

    public class Transform
    {
        public Vector3 position { get; set; }
        public Vector3 localPosition { get; set; }
    }

    public class MonoBehaviour { public readonly Transform transform = new Transform(); }
    public class SpriteRenderer
    {
        public readonly Transform transform = new Transform();
        public bool flipX;
        public int sortingOrder;
    }
    public static class Time { public static double timeAsDouble; }
    public static class Mathf { public static float Abs(float x) { return Math.Abs(x); } }
}

namespace TowerSpritePipeline
{
    public interface ITurretTargetPath { Vector3 PositionAt(double unityTimeSeconds); }
    public static class TurretActor
    {
        public static int SortAt(float worldY) { return (int)Math.Round(-worldY * 100); }
    }
}

static class PatrolProbe
{
    static void Tick(TurretPatrol patrol, string name, double time, string callback = "Update")
    {
        Time.timeAsDouble = time;
        typeof(TurretPatrol).GetMethod(callback, BindingFlags.Instance | BindingFlags.NonPublic)
            .Invoke(patrol, null);
        Vector3 root = patrol.transform.position;
        Vector3 target = ((ITurretTargetPath)patrol).PositionAt(time);
        Console.Write("{0} {1} {2} {3} {4} {5} {6}", name, root.x, root.y, root.z,
                      target.x, target.y, target.z);
        if (patrol.body != null)
        {
            Vector3 local = patrol.body.transform.localPosition;
            Console.Write(" {0} {1} {2} {3} {4}", local.x, local.y, local.z,
                          patrol.body.flipX ? 1 : 0, patrol.body.sortingOrder);
        }
        Console.WriteLine();
    }

    static TurretPatrol Patrol(float offset, bool flipped, bool hasBody = true)
    {
        var patrol = new TurretPatrol();
        patrol.transform.position = new Vector3(1, 2, 7);
        patrol.waypoints = new Vector2[] {
            new Vector2(1, 2), new Vector2(3, 2), new Vector2(3, 4), new Vector2(1, 4)
        };
        if (hasBody)
        {
            patrol.body = new SpriteRenderer { flipX = flipped };
            patrol.body.transform.localPosition = new Vector3(offset, .3f, .06f);
        }
        return patrol;
    }

    static void Main()
    {
        System.Threading.Thread.CurrentThread.CurrentCulture = CultureInfo.InvariantCulture;
        var offCenter = Patrol(.15f, false);
        Tick(offCenter, "east_start", 10, "Start");
        Tick(offCenter, "east", 12);
        Tick(offCenter, "vertical_east", 14);
        offCenter.body.transform.localPosition = new Vector3(.15f, .45f, .07f);
        Tick(offCenter, "west", 15);
        Tick(offCenter, "west_edge", 16);
        Tick(offCenter, "vertical_west", 17);
        Tick(offCenter, "east_again", 19);
        Tick(offCenter, "prepare_next_turn", 22);
        Tick(offCenter, "west_again", 23);

        var initiallyFlipped = Patrol(.15f, true);
        Tick(initiallyFlipped, "initially_flipped", 10, "Start");
        Tick(initiallyFlipped, "initially_flipped_still", 10);
        Tick(initiallyFlipped, "initially_flipped_east", 11);

        var centered = Patrol(0, true);
        Tick(centered, "centered_start", 10, "Start");
        Tick(centered, "centered_east", 12);
        Tick(centered, "centered_vertical", 14);
        Tick(centered, "centered_west", 15);

        var noBody = Patrol(0, false, false);
        Tick(noBody, "no_body_start", 10, "Start");
        Tick(noBody, "no_body_move", 11.5);

        foreach (int ppu in new int[] {50, 100, 256})
        foreach (bool flip in new bool[] {false, true})
        {
            var patrol = Patrol(.15f, flip);
            patrol.towerWorldY = new float[] {0};
            patrol.speed = 1f / ppu;
            patrol.waypoints = new Vector2[] {new Vector2(1, 1f / ppu), new Vector2(1, -1f / ppu)};
            string key = ppu + (flip ? "_left_" : "_right_");
            Tick(patrol, key + "44", 10, "Start");
            Tick(patrol, key + "45", 11);
            Tick(patrol, key + "46", 12);
            Console.WriteLine("{0}tower {1}", key, patrol.OrderAt(0, false));
        }
        var fractional = Patrol(0, false);
        fractional.towerWorldY = new float[] {.5f, .25f, -.5f};
        foreach (float y in new float[] {.6f, .5f, .49f, .25f, .249f, -.5f, -.51f})
            Console.WriteLine("level_{0} {1}", y, fractional.OrderAt(y, true));
        foreach (float y in fractional.towerWorldY)
            Console.WriteLine("tower_{0} {1}", y, fractional.OrderAt(y, false));
        fractional.transform.position = new Vector3(0, .4f, 0);
        Console.WriteLine("flight {0} {1} {2} {3}", fractional.FlightOrderAt(.6f),
                          fractional.FlightOrderAt(.45f), fractional.FlightOrderAt(.35f), fractional.FlightOrderAt(.1f));
        fractional.towerWorldY = new float[0];
        Console.WriteLine("legacy {0} {1}", fractional.OrderAt(1, true), fractional.OrderAt(1, false));
        Console.WriteLine("legacy_flight {0}", fractional.FlightOrderAt(1));
    }
}
"""


class PatrolAnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name == "nt":
            compiler = shutil.which("csc") or str(
                Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            )
            launcher = []
        else:
            compiler, mono = shutil.which("mcs"), shutil.which("mono")
            launcher = [mono] if mono else []
        if not compiler or not Path(compiler).is_file() or (os.name != "nt" and not launcher):
            raise unittest.SkipTest("La prueba de patrulla necesita csc en Windows, o mcs y mono")

        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp) / "PatrolProbe.exe"
            harness = Path(temp) / "PatrolProbe.cs"
            harness.write_text(PROBE, encoding="utf-8")
            runtime = Path(__file__).resolve().parents[1] / "assets/unity-turrets/Runtime/TurretPatrol.cs"
            result = subprocess.run([compiler, "-nologo", "-out:" + str(run), str(harness), str(runtime)],
                                    capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            output = subprocess.check_output([*launcher, str(run)], text=True)
        cls.rows = {name: tuple(map(float, values)) for name, *values in map(str.split, output.splitlines())}

    def assert_sample(self, name, feet, body=None):
        actual = self.rows[name]
        self.assertEqual(actual[:3], feet)
        self.assertEqual(actual[3:6], feet)
        self.assertEqual(actual[6:], body or ())

    def test_foot_stays_on_target_when_facing_changes(self):
        for name, feet, local, facing, sorting in (
            ("east_start", (1, 2, 7), (.15, .3, .06), 0, -199),
            ("east", (3, 2, 7), (.15, .3, .06), 0, -199),
            ("vertical_east", (3, 4, 7), (.15, .3, .06), 0, -399),
            ("west", (2, 4, 7), (-.15, .45, .07), 1, -399),
            ("vertical_west", (1, 3, 7), (-.15, .45, .07), 1, -299),
            ("east_again", (2, 2, 7), (.15, .45, .07), 0, -199),
            ("west_again", (2, 4, 7), (-.15, .45, .07), 1, -399),
        ):
            with self.subTest(sample=name):
                # 12px sprite, foot x=3, art_scale=.5, map PPU=10.
                foot_from_center = (3 - 12 / 2) * .5 / 10
                root_x = self.rows[name][0]
                body_x = self.rows[name][6]
                sprite_x = root_x + body_x + (-foot_from_center if facing else foot_from_center)
                self.assertAlmostEqual(sprite_x, root_x)
                self.assert_sample(name, feet, (*local, facing, sorting))

    def test_start_uses_serialized_offset_as_unflipped_base(self):
        self.assert_sample("initially_flipped", (1, 2, 7), (-.15, .3, .06, 1, -199))
        self.assert_sample("initially_flipped_still", (1, 2, 7), (-.15, .3, .06, 1, -199))
        self.assert_sample("initially_flipped_east", (2, 2, 7), (.15, .3, .06, 0, -199))

    def test_centered_body_keeps_its_offset(self):
        self.assert_sample("centered_start", (1, 2, 7), (0, .3, .06, 1, -199))
        self.assert_sample("centered_west", (2, 4, 7), (0, .3, .06, 1, -399))

    def test_path_runs_without_a_body(self):
        self.assert_sample("no_body_start", (1, 2, 7))
        self.assert_sample("no_body_move", (2.5, 2, 7))

    def test_map_depth_is_strict_across_ppus_and_facing_directions(self):
        for ppu in (50, 100, 256):
            for flip in (False, True):
                prefix = f"{ppu}_{'left' if flip else 'right'}_"
                tower, = self.rows[prefix + "tower"]
                for y in (44, 45, 46):
                    with self.subTest(ppu=ppu, flip=flip, y=y):
                        row = self.rows[prefix + str(y)]
                        self.assertEqual(row[:3], row[3:6])
                        self.assertAlmostEqual(row[1], (45 - y) / ppu)
                        self.assertEqual(row[6:10], (-.15 if flip else .15, .3, .06, int(flip)))
                        self.assertNotEqual(row[-1], tower)
                        self.assertEqual(row[-1] > tower, y >= 45)

    def test_world_height_comparisons_use_all_fractional_levels_and_legacy_defaults(self):
        self.assertEqual(self.rows["legacy"], (-99, -100))
        self.assertEqual([self.rows["tower_" + y][0] for y in ("0.5", "0.25", "-0.5")], [-4, 0, 4])
        samples = ("0.6", "0.5", "0.49", "0.25", "0.249", "-0.5", "-0.51")
        self.assertEqual([self.rows["level_" + y][0] for y in samples], [-6, -2, -2, 2, 2, 6, 6])

    def test_flight_slots_stay_between_supports_and_clear_the_patrol(self):
        self.assertEqual(self.rows["flight"], (-7, -3, -1, 3))
        self.assertEqual(self.rows["legacy_flight"], (-100,))
