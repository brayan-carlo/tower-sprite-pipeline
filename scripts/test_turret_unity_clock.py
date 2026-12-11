"""Cross-check the C# shipped to Unity against the existing Python reference on an actual CLR."""
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_turret_workflow import fixture
from turret_combat import CombatClock, DIRECTIONS, PHASES


PROBE = """using System;
using System.Globalization;
using TowerSpritePipeline;

class ClockProbe
{
    static TurretPoint? Target(long t)
    {
        if ((t >= 175 && t < 280) || (t >= 845 && t < 1050)) return null;
        if (t < 510) return new TurretPoint(94, 17);
        if (t < 900) return new TurretPoint(-78, 17);
        double bearing = (t - 900) * .31 * Math.PI / 180;
        return new TurretPoint(12 + 95 * Math.Cos(bearing), 17 + 73 * Math.Sin(bearing));
    }

    static void Main(string[] args)
    {
        System.Threading.Thread.CurrentThread.CurrentCulture = CultureInfo.InvariantCulture;
        var clock = new TurretCombatClock(7, new int[] {143,157,79,243}, new TurretPoint(12,17));
        Action<long,int,TurretPoint> emit = delegate(long t, int d, TurretPoint target) {
            Console.WriteLine("shot {0} {1}", t, d);
            var flight = new TurretFlight(new TurretPoint(12 + d,10), target,d,24,true,true,-42,.72,7);
            foreach (double age in new double[] {0,111,flight.TravelMs,flight.LifetimeMs}) {
                TurretPoint pos = flight.Position(age);
                Console.WriteLine("flight {0:R} {1:R} {2:R} {3:R}", pos.X,pos.Y,flight.Angle(age),flight.Scale(age));
            }
        };
        if (args.Length > 0) {
            clock.Advance(2600,Target,emit);
            return;
        }
        for (int t=0; t<=2600; t+=20) {
            clock.Advance(t,Target,emit);
            Console.WriteLine("step {0} {1} {2} {3} {4}",t,clock.DirectionIndex,clock.CurrentPhase,
                              clock.ElapsedMs,clock.ShotsFired);
        }
    }
}
"""


class RuntimeParity(unittest.TestCase):
    def test_csharp_target_loss_turns_release_flight_and_long_frames(self):
        if os.name == "nt":
            compiler = shutil.which("csc") or str(Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe")
            launcher = []
        else:
            compiler, mono = shutil.which("mcs"), shutil.which("mono")
            launcher = [mono] if mono else []
        if not compiler or not Path(compiler).is_file() or (os.name!="nt" and not launcher):
            self.skipTest("La comparación de runtimes necesita csc en Windows, o mcs y mono")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            spec = fixture(root)
            spec["timing_ms"] = dict(zip(PHASES,[143,157,79,243]))
            spec["projectile"]["arc_px"] = 7
            for view in spec["views"].values():
                view["release"][0].update(ammo_angle=-42,ammo_scale=.72)
            run = root/"ClockProbe.exe"
            harness = root/"ClockProbe.cs"
            harness.write_text(PROBE,encoding="utf8")
            cs = Path(__file__).resolve().parents[1]/"assets/unity-turrets/Runtime"
            subprocess.run([compiler,"-nologo","-out:"+str(run),str(harness),str(cs/"TurretCombatClock.cs"),
                            str(cs/"TurretFlight.cs")],capture_output=True,check=True)
            def target(t):
                if 175<=t<280 or 845<=t<1050:
                    return None
                if t<510:
                    return (94,17)
                if t<900:
                    return (-78,17)
                angle = math.radians((t-900)*.31)
                return 12+95*math.cos(angle),17+73*math.sin(angle)
            clock = CombatClock(spec)
            expected = []
            for t in range(0,2601,20):
                previous = len(clock.shots)
                clock.advance(t,target)
                for shot in clock.shots[previous:]:
                    event = next(e for e in reversed(clock.events) if e["event"]=="shot" and e["time_ms"]==shot.started)
                    expected.append(["shot",str(shot.started),str(DIRECTIONS.index(event["direction"]))])
                    for age in (0,111,shot.travel_ms,shot.lifetime):
                        at = shot.started+age
                        expected.append(["flight",*shot.position(at),*shot.appearance(at)])
                expected.append(["step",str(t),str(DIRECTIONS.index(clock.direction)),clock.phase,
                                 str(clock.elapsed),str(len(clock.shots))])
            self.assertTrue(clock.shots)
            for big_step in (False, True):
                output = subprocess.check_output([*launcher,str(run),*(["long"] if big_step else [])],text=True)
                rows = [row for row in expected if not big_step or row[0]!="step"]
                actual = [line.split() for line in output.splitlines()]
                self.assertEqual(len(actual),len(rows))
                for seen, wanted in zip(actual,rows):
                    if wanted[0]=="flight":
                        self.assertEqual(seen[0],"flight")
                        for a,b in zip(seen[1:],wanted[1:]):
                            self.assertAlmostEqual(float(a),b,places=7)
                    else:
                        self.assertEqual(seen,wanted)
