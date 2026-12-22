"""Offline Guerrero regression tests using the installed attack curves and bind transforms."""
import json
import unittest

import numpy as np

from humanoid_actions import EXAMPLES, Life, VARIANTS, attack
from humanoid_guerrero import BONES
from humanoid_transition import GuerreroTransition, exp_rotation, log_rotation


class TransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((EXAMPLES / 'guerrero-rest.json').read_text(encoding='utf8'))
        rig = {k: (parent, np.array(xyz), np.array(r), size) for k, parent, xyz, r, size in rows}
        cls.sim = GuerreroTransition(rig)
        cls.clips = {}
        # The test only needs bone motion, without a mesh or the original cape animation.
        for code in VARIANTS:
            raw = attack(code, 'resisted')
            skin = {}
            for i, (k, (parent, *_)) in enumerate(rig.items()):
                skin[k] = raw[BONES[k]] @ cls.sim.inverse[i] if k in BONES else skin[parent]
            cls.clips[code] = (np.stack(list(skin.values()), axis=1), raw['travel_cm'])
        # First 31 poses of each attack correspond to opposite halves of the walk.
        pair = np.concatenate([cls.clips[k][0][:31] for k in ('IN', 'DN')])
        cls.clips['walk'] = (np.roll(pair, 1, axis=0), np.arange(62)*140/60)

    def test_single_event_and_priority(self):
        for code, i in [('IN', 59), ('IN', 70), ('DC', 71), ('IC', 72), ('DN', 82), ('walk', 9)]:
            actor = Life(100)
            args = (*self.clips[code], code, i)
            self.assertIsNone(self.sim.on_health(actor, 1, *args))
            m, info = self.sim.on_health(actor, -5, *args)
            self.assertEqual(actor.hp, 0)
            self.assertEqual(info['cancelPendingHit'], code != 'walk' and i <= 71)
            self.assertTrue(info['terminal'])
            self.assertFalse(info['loop'])
            self.assertFalse(actor.can_play('attack') or actor.can_play('walk'))
            self.assertIsNone(self.sim.on_health(actor, 0, *args))
            self.assertIsNone(self.sim.on_health(actor, 20, *args))
            self.assertTrue(actor.dead)
            np.testing.assert_array_equal(m[0], args[0][i])
            self.assertIsNotNone(self.sim.on_health(Life(10), 0, *args))

    def test_leg_lengths_contacts_and_weapon(self):
        bone = self.sim.names.index
        for code, (a, d) in self.clips.items():
            before = a.copy()
            trials = range(62) if code == 'walk' else [0, 16, 31, 47, 59, 61, 68, 70, 71, 72, 82, 126]
            seen = set()
            for i in trials:
                with self.subTest(code=code, tick=i):
                    m, info = self.sim.interrupt(a, d, code, i)
                    np.testing.assert_array_equal(m[0], a[i])
                    seen.add(info['firstKnee'])
                    self.assertNotEqual(info['firstKnee'], info['lead'])
                    e = info['events']
                    self.assertEqual(e['knee_'+info['lead']]-e['knee_'+info['firstKnee']], 3)
                    world = m @ self.sim.bind
                    for side in ('I', 'D'):
                        hip, knee, foot = (world[:, bone(k+'.'+side), :3, 3]
                                           for k in ('Muslo', 'Pierna', 'Pie'))
                        np.testing.assert_allclose(np.linalg.norm(hip-knee, axis=1), 46, atol=.002)
                        np.testing.assert_allclose(np.linalg.norm(knee-foot, axis=1), 44, atol=.002)
                        j = e['knee_'+side]
                        self.assertAlmostEqual(knee[j, 2], 11.6, places=4)
                        self.assertLess(abs(knee[j:]-knee[j]).max(), .001)
                    for item, parent in [('Espada','Mano.D'), ('Escudo','Antebrazo.I')]:
                        np.testing.assert_allclose(m[:, bone(item)], m[:, bone(parent)], atol=.001)
                    self.assertLess(abs(m[e['settled']:]-m[-1]).max(), .001)
                    self.assertTrue(np.isfinite(m).all())
            self.assertEqual(seen, {'I','D'})
            np.testing.assert_array_equal(before, a)

    def test_invalid_input_does_not_consume_death(self):
        a, d = self.clips['walk']
        actor = Life(10)
        for args in [(a,d,'bad',1), (a,d,'walk',62), (a,d,'walk',-1), (a,d,'walk',.5),
                     (a[:60],d,'walk',1), (a,d*np.nan,'walk',1), (a,d[:-1],'walk',1)]:
            with self.assertRaises(ValueError):
                self.sim.on_health(actor, 0, *args)
            self.assertFalse(actor.dead)

    def test_rotation_at_half_turn(self):
        turns = np.vstack([np.eye(3)*np.pi, [0.,0.,0.], [.36,.8,.3]])
        r = exp_rotation(turns)
        np.testing.assert_allclose(exp_rotation(log_rotation(r)), r, atol=1.e-7)


if __name__ == '__main__':
    unittest.main()
