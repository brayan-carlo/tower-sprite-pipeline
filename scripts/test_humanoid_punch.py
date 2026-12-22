"""Offline checks for the fitted ogre's unarmed one-shot action."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import humanoid_actions as actions
from humanoid_balance import refine_fitted
from humanoid_punch import EVENTS, HIT, SHEET_TICKS, bag_swing, solve


class PunchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = json.loads((actions.EXAMPLES/'ogro.json').read_text(encoding='utf8'))
        with np.load(actions.EXAMPLES/cls.profile['walk_control'], allow_pickle=False) as raw:
            cls.walk = refine_fitted(dict(raw), cls.profile)
        cls.clip = solve(cls.walk, cls.profile)

    def world(self, bone):
        p = self.clip[bone][:, :3, 3].copy()
        p[:, 1] -= self.clip['travel_cm']
        return p

    def test_entry_and_sheet_clock(self):
        c = self.clip
        self.assertFalse(c['loop'])
        self.assertEqual((len(c['skin']), c['fps'], HIT), (94, 50, 43))
        np.testing.assert_array_equal(c['skin'][:4], self.walk['skin'][31:35])
        self.assertEqual(c['entry_walk_tick'], 31)
        self.assertEqual(len(set(SHEET_TICKS)), 32)
        self.assertTrue(set(EVENTS.values()).issubset(SHEET_TICKS))
        self.assertEqual(SHEET_TICKS[16:19], (43, 44, 45))
        self.assertEqual(sorted(SHEET_TICKS), list(SHEET_TICKS))

    def test_weight_and_feet_in_world_space(self):
        for name, start in [('heel.L',31), ('foot.L',38), ('toes.R',32)]:
            self.assertLess(np.ptp(self.world(name)[start:], axis=0).max(), .002)
        self.assertGreater(self.world('heel.R')[HIT, 2], 15)
        self.assertLess(abs(self.world('heel.R')[-1, 2]), .002)
        self.assertGreater(self.world('pelvis')[HIT, 0]-self.world('pelvis')[25, 0], 18)
        self.assertTrue((np.diff(self.clip['travel_cm']) >= 0).all())
        self.assertEqual(np.ptp(self.clip['travel_cm'][47:]), 0)

    def test_bones_recoil_and_twist(self):
        c = self.clip
        for s in ('.R', '.L'):
            for a,b in [('arm', 'forearm'), ('forearm', 'hand')]:
                delta = self.world(a+s) - self.world(b+s)
                np.testing.assert_allclose(np.linalg.norm(delta, axis=1), self.profile['body'][a], atol=.001)
        self.assertTrue(24 < c['elbow_R'][HIT] < 29)
        self.assertTrue(np.all(np.diff(c['elbow_R'][HIT:HIT+6]) > 0))
        reach = -self.world('hand.R')[:, 1]
        self.assertIn(int(reach.argmax()), range(HIT+1, HIT+5))
        self.assertGreater(reach[HIT]-reach[EVENTS['guard']], 85)
        rot = c['skin'][:, :, :3, :3]
        trace = np.einsum('tbjk,tbjk->tb', rot[:-1], rot[1:])
        self.assertGreater(np.min((trace-1)/2), np.cos(np.radians(15)))

    def test_impact_and_recovery(self):
        c = self.clip
        reach = -self.world('hand.R')[:, 1]
        speed = np.diff(reach)*c['fps']/100
        # The big slowdown happens on the bag. The shoulder follows as the
        # elbow yields, then the lead knee takes the load without a foot slide.
        self.assertGreater(speed[HIT-1], .70*max(speed[HIT-5:HIT]))
        self.assertLess(speed[HIT], .5*speed[HIT-1])
        self.assertLess(speed[HIT+3], 0)
        self.assertGreater(c['elbow_R'][HIT+2]-c['elbow_R'][HIT], 6.)
        self.assertGreater(c['knee_L'][51]-c['knee_L'][HIT], 20.)
        self.assertGreater(self.world('pelvis')[HIT,2]-self.world('pelvis')[51,2], 9.)
        self.assertLess(np.max(c['elbow_R']), 112.)
        self.assertGreater(np.linalg.norm(self.world('hand.R')-self.world('arm.R'),axis=1).min(), 47.)
        self.assertGreater(self.world('pelvis')[78,2], self.world('pelvis')[51,2]+9.)

    def test_suspended_target(self):
        arc = bag_swing(8.44)
        self.assertTrue(np.all(arc[:HIT+1] == 0))
        self.assertGreater(arc[HIT+2]-arc[HIT+1], arc[HIT+1])
        self.assertGreater(arc[HIT+3], arc[HIT+2])
        self.assertTrue(19 < np.degrees(arc.max()) < 23)
        self.assertGreater(arc.max(), bag_swing(6.).max())
        self.assertLess(arc[-1], arc.max())
        for speed in (0., -2., np.nan):
            with self.assertRaises(ValueError):
                bag_swing(speed)

    def test_reject_uncalibrated_motion(self):
        for field, value in [('fps',60), ('loop',False), ('action','attack'), ('events','{}')]:
            with self.assertRaises(ValueError):
                solve({**self.walk, field:value}, self.profile)

    def test_cli_and_output_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'punch.npz'
            with patch.object(sys, 'argv', ['humanoid_actions.py','punch',str(out)]):
                actions.main()
                with self.assertRaises(FileExistsError):
                    actions.main()
            with np.load(out, allow_pickle=False) as check:
                self.assertEqual(str(check['action']), 'attack')
                self.assertEqual(str(check['variant']), 'right_cross')
                np.testing.assert_array_equal(check['skin'], self.clip['skin'])
                self.assertEqual(json.loads(str(check['events'])), EVENTS)
