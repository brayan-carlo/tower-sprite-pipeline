"""Regression tests for the local anatomical walk and the portable sample driver."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from humanoid_3d import Body, Gait, check_contacts, main, response, retarget, skinning

EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples/humanoid-3d"


class WalkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with np.load(EXAMPLES / "paso_base.npz", allow_pickle=False) as a:
            cls.clip = dict(a)
        cls.source = Body(**json.loads(str(cls.clip["source"])))

    def profile(self, name):
        cfg = json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8"))
        return Body(**cfg["body"]), Gait(**cfg["gait"])

    def test_retarget_and_rigid_lengths(self):
        for name in ("compacto", "alto", "guerrero"):
            with self.subTest(name=name):
                body, gait = self.profile(name)
                world, info = retarget(self.clip, self.source, body, gait)
                self.assertEqual(len(world), 33)
                self.assertAlmostEqual(info["stride"], 140 * 62 / 60 * body.leg / self.source.leg)
                for t in world.values():
                    r = t[:, :3, :3]
                    np.testing.assert_allclose(np.linalg.det(r), 1, atol=1e-6)
                for s in ("L", "R"):
                    for a, b, dist in (("thigh", "shin", body.thigh), ("shin", "foot", body.shin),
                                       ("clavicle", "arm", body.clavicle), ("arm", "forearm", body.arm),
                                       ("forearm", "hand", body.forearm), ("toes", "tip", body.toe)):
                        delta = (world[a+"."+s] - world[b+"."+s])[:, :3, 3]
                        np.testing.assert_allclose(np.linalg.norm(delta, axis=1), dist, atol=1e-6)
                    np.testing.assert_allclose(world["thigh."+s][:, :3, 0], world["shin."+s][:, :3, 0])
                    self.assertGreaterEqual(info["knee_"+s].min(), gait.knee_min)
                    self.assertLessEqual(info["knee_"+s].max(), gait.knee_max)
                self.assertEqual((info["support_L"][12], info["support_L"][43]), (1., 0.))

    def test_alternating_ground_and_trailing_foot(self):
        body, gait = self.profile("guerrero")
        first, info = retarget(self.clip, self.source, body, gait)
        other, _ = retarget(self.clip, self.source, body, replace(gait, recovery=0.))
        for s, offset in (("L", 0), ("R", 31)):
            phase = (np.arange(62) + offset) % 62 / 62
            rear = first["heel."+s][:, :3, 3]
            reference = other["heel."+s][:, :3, 3]
            np.testing.assert_allclose(rear[phase <= .596], reference[phase <= .596])
            self.assertGreater(rear[:, 2].max(), reference[:, 2].max()+2.)
            for key, a, b in (("heel", 0, .108), ("toes", .108, .532), ("tip", .532, .596)):
                pos = first[key+"."+s][:, :3, 3].copy()
                pos[:, 1] -= info["stride"]*phase
                support = pos[(phase >= a) & (phase < b)]
                self.assertLess(np.ptp(support, axis=0).max(), .002)
                self.assertLess(np.abs(support[:, 2]).max(), .002)

    def test_load_is_directional_and_feet_stay_locked(self):
        left, _ = retarget(self.clip, gait=Gait(left_load=1.))
        right, _ = retarget(self.clip, gait=Gait(right_load=1.))
        self.assertLess(left["pelvis"][:, 0, 3].mean(), right["pelvis"][:, 0, 3].mean())
        self.assertFalse(np.allclose(left["hand.L"], right["hand.L"]))
        np.testing.assert_array_equal(left["heel.L"], right["heel.L"])
        np.testing.assert_array_equal(left["tip.R"], right["tip.R"])

    def test_head_stabilization(self):
        base, _ = retarget(self.clip, gait=Gait(stabilization=0.))
        damped, _ = retarget(self.clip, gait=Gait(stabilization=.4))
        self.assertLess(np.ptp(damped["head"][:, 0, 3]), np.ptp(base["head"][:, 0, 3]))
        np.testing.assert_array_equal(base["pelvis"], damped["pelvis"])

    def test_response_is_cyclic(self):
        signal = np.zeros(62)
        signal[0] = 1
        y = response(signal, 60, 4.6)
        self.assertGreater(y.argmax(), 0)
        self.assertAlmostEqual(y.sum(), 1.)
        np.testing.assert_allclose(response(np.roll(signal, -3), 60, 4.6), np.roll(y, -3), atol=1e-12)

    def test_skinning_with_renamed_bind(self):
        world, _ = retarget(self.clip)
        rest = {"Skull": world["head"][8]}
        m = skinning(world, rest, {"head": "Skull"})
        np.testing.assert_allclose(m["Skull"] @ rest["Skull"], world["head"], atol=1e-9)
        with self.assertRaises(ValueError):
            skinning(world, rest, {"head": "Skull", "neck": "Skull"})

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            Body(thigh=0.)
        with self.assertRaises(ValueError):
            Gait(knee_min=130.)
        with self.assertRaises(ValueError):
            retarget(self.clip, gait=Gait(knee_max=25.))
        with self.assertRaises(ValueError):
            retarget(dict(self.clip, stride=0.))
        with self.assertRaises(ValueError):
            retarget(dict(self.clip, chest=self.clip["chest"] * 2))
        bad = self.clip["foot.L"].copy()
        bad[4, 1, 3] += 1
        with self.assertRaisesRegex(ValueError, "unstable ground contact"):
            retarget(dict(self.clip, **{"foot.L": bad}))

    def test_front_reach_is_opt_in_and_preserves_root_and_contacts(self):
        for name in ("compacto", "guerrero", "alto"):
            body, control = self.profile(name)
            self.assertEqual(control.front_reach, 0.)
            base, prev = retarget(self.clip, self.source, body, control)
            for gain in (.5, 1., 1.25):
                target, info = retarget(self.clip, self.source, body, replace(control, front_reach=gain))
                self.assertEqual(info["stride"], prev["stride"])
                self.assertEqual(info["fps"], prev["fps"])
                for side, start in (("L", 0), ("R", 31)):
                    a = base["heel."+side]
                    b = target["heel."+side]
                    self.assertAlmostEqual(a[start, 1, 3]-b[start, 1, 3], .068*body.leg*gain)
                    self.assertAlmostEqual(a[start, 2, 3], b[start, 2, 3])
                    self.assertAlmostEqual(a[:, 2, 3].max(), b[:, 2, 3].max())
                    for pair, length in ((("thigh", "shin"), body.thigh), (("shin", "foot"), body.shin)):
                        p, q = [target[k+"."+side][:, :3, 3] for k in pair]
                        np.testing.assert_allclose(np.linalg.norm(p-q, axis=1), length, atol=1e-6)

    def test_terminal_swing_brakes_into_both_contacts(self):
        body, gait = self.profile("guerrero-v31")
        world, info = retarget(self.clip, self.source, body, gait)
        for side, start in (("L", 0), ("R", 31)):
            heel = world["heel."+side][:, :3, 3]
            ix = start + np.arange(-6, 2)
            sample = heel[ix % len(heel)].copy()
            sample[:, 1] -= ix*info["stride"]/len(heel)
            speed = np.linalg.norm(np.diff(sample[:, :2], axis=0), axis=1)
            self.assertTrue((np.diff(speed) < 0).all())
            self.assertLess(speed[-1], .001)
            self.assertLess(info["knee_"+side][start], 20.)
            knee = world["shin."+side][:, :3, 3]
            accel = np.roll(knee, 1, 0) + np.roll(knee, -1, 0) - 2*knee
            self.assertLess(np.max(np.linalg.norm(accel, axis=1)), 1.)
        for bad in (-.1, 1.26, float("nan")):
            with self.assertRaises(ValueError):
                Gait(front_reach=bad)

    def test_ogre_walk_control(self):
        with np.load(EXAMPLES/"ogro-marcha-v1.npz", allow_pickle=False) as archive:
            data = dict(archive)
        body = Body(**json.loads(str(data["target"])))
        n = len(data["pelvis"])
        self.assertEqual((n, float(data["fps"])), (62, 50.))
        self.assertEqual(json.loads(str(data["events"])), {"heel_L": 0, "heel_R": 31})
        check_contacts(data, float(data["stride"]))
        np.testing.assert_allclose(data["travel_cm"], np.arange(n)*data["stride"]/n)
        np.testing.assert_allclose(data["skin"] @ data["bind"],
                                   np.stack([data[k] for k in data["order"]], axis=1), atol=1.e-8)
        for side in ("L", "R"):
            for start, end, length in (("arm","forearm",body.arm), ("forearm","hand",body.forearm),
                                       ("thigh","shin",body.thigh), ("shin","foot",body.shin)):
                delta = (data[start+"."+side] - data[end+"."+side])[:, :3, 3]
                np.testing.assert_allclose(np.linalg.norm(delta, axis=1), length, atol=1.e-6)

    def test_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "motion.npz"
            args = ["walk", str(EXAMPLES/"paso_base.npz"), str(EXAMPLES/"guerrero.json"), str(dest)]
            with patch.object(sys, "argv", args):
                main()
                with self.assertRaises(FileExistsError):
                    main()
            with np.load(dest, allow_pickle=False) as output:
                self.assertEqual(output["pelvis"].shape, (62, 4, 4))
                self.assertEqual(float(output["fps"]), 60.)


if __name__ == "__main__":
    unittest.main()
