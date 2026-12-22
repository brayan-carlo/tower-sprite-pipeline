"""Offline regression tests for motion, equipment, events, and sprite timing."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from humanoid_actions import Body, EXAMPLES, Life, VARIANTS, attack, choose_attack, kneel
from humanoid_sheets import export_sheet, key_ticks
from humanoid_weapon import Weapon, measure
from sprite_action_profiles import resolve_action


class ActionTests(unittest.TestCase):
    def test_death_is_edge_triggered_and_terminal(self):
        for last in (0, -15):
            actor = Life(30)
            self.assertTrue(actor.can_play('attack'))
            self.assertEqual([actor.update(x) for x in (15, 22, last, 0, last, 7)],
                             [None, None, 'death', None, None, None])
            self.assertTrue(actor.dead)
            for action in ('walk', 'attack'):
                self.assertFalse(actor.can_play(action))
            self.assertEqual(Life(5).update(0), 'death')
        with self.assertRaises(ValueError):
            Life(0)
        with self.assertRaises(ValueError):
            Life(4).update(float('nan'))

    def test_recognition_is_specific(self):
        for text in ('Caer de rodilla al morir', 'Que caiga de rodillas cuando su salud llegue a 0',
                     'Cae de rodillas si la vida baja a cero', 'Falls to his knees when HP reaches zero'):
            self.assertEqual(resolve_action(text), 'death')
        for text in ('Arrodillarse para rezar', 'No caer de rodillas cuando su salud llegue a 0',
                     'Cae de rodillas si la vida baja a 0,5', 'rodilla herida'):
            self.assertNotEqual(resolve_action(text), 'death')

    def test_walk_selection_range(self):
        seen = set()
        for f in range(1, 63):
            for d in range(180, 211):
                code, start = choose_attack(f,d)
                self.assertTrue(0 <= start <= 30)
                self.assertEqual((start+(1 if code[0]=='I' else 32))%62, f-1)
                self.assertEqual(code[1], 'C' if d < 199 else 'N')
                seen.add(code)
        self.assertEqual(seen, set(VARIANTS))
        for f, d in [(0,200),(65,210),(7,179),(15,211),(1,float('nan'))]:
            with self.assertRaises(ValueError):
                choose_attack(f,d)

    def test_contact_branch_and_surface(self):
        profile = Weapon.from_json(EXAMPLES/'equipo-guerrero.json', 'Espada')
        for code in VARIANTS:
            hit, miss = attack(code,'resisted'), attack(code,'air')
            self.assertFalse(hit['loop'])
            self.assertEqual(json.loads(hit['events'])['contact'],71)
            self.assertNotIn('contact', json.loads(miss['events']))
            for k in ('pelvis','chest','sword','shield','travel_cm'):
                np.testing.assert_allclose(hit[k][:72], miss[k][:72], atol=.0001)
                np.testing.assert_allclose(hit[k][116:], miss[k][116:], atol=.0001)
            tilt = hit['target_tilt_deg']
            self.assertLess(np.max(abs(tilt[:72])), .001)
            self.assertGreater(tilt.max(), 14)
            self.assertAlmostEqual(tilt[-1], 0.)
            speeds = []
            for clip in [hit,miss]:
                for parent,prop in [('forearm.L','shield'),('hand.R','sword')]:
                    bind = np.linalg.inv(clip[parent]) @ clip[prop]
                    self.assertLess(np.max(abs(bind-bind[0])), .0001)
                sword = clip['sword'].copy()
                sword[:,1,3] -= clip['travel_cm']
                evidence = measure(sword, profile, clip['fps'])
                self.assertLess(max(abs(evidence['signedError'][67:71])), 2.)
                self.assertGreater(min(evidence['alongActiveCmS'][67:71]), 0.)
                speeds.append(evidence['speedCmS'][72])
            self.assertLess(speeds[0], speeds[1]*.45)

    def test_two_knee_contacts_and_final_hold(self):
        for p in ('compacto','alto','guerrero-v31'):
            b = Body(**json.loads((EXAMPLES/(p+'.json')).read_text(encoding='utf8'))['body'])
            for first in ('L','R'):
                clip = kneel(b,first)
                events = json.loads(clip['events'])
                self.assertFalse(clip['loop'])
                self.assertTrue(clip['terminal'])
                self.assertEqual(events['knee_'+first],32)
                self.assertEqual(sorted([events['knee_R'],events['knee_L']]),[32,35])
                self.assertLess(clip['head'][-1,2,3], clip['head'][0,2,3]*.65)
                for s in ('L','R'):
                    k = events['knee_'+s]
                    height = clip['shin.'+s][:,2,3]-clip['knee_radius_cm']
                    self.assertGreater(height[:k].min(), 0)
                    np.testing.assert_allclose(height[k:], 0, atol=.0001)
                    for marker in ('toes.', 'tip.'):
                        pt = clip[marker+s][:,:3,3]
                        self.assertLess(abs(pt-pt[0]).max(), .00001)
                        self.assertLess(abs(pt[:,2]).max(), .00001)
                    self.assertGreaterEqual(clip['heel.'+s][:,2,3].min(), -.00001)
                    for u,v,d in [('thigh','shin',b.thigh),('shin','foot',b.shin),
                                  ('arm','forearm',b.arm),('forearm','hand',b.forearm)]:
                        pos=clip[u+'.'+s][:,:3,3]-clip[v+'.'+s][:,:3,3]
                        np.testing.assert_allclose(np.linalg.norm(pos,axis=1), d, atol=.0001)
                for m in clip.values():
                    if np.shape(m)==(97,4,4):
                        self.assertLess(abs(m[90:]-m[-1]).max(),.000001)
        with self.assertRaises(ValueError):
            kneel(Body(),knee_radius=-3)

    def test_readback_and_events(self):
        def cell(tick, a, e, n, scale, pivot):
            image = Image.new('RGBA',(n,n))
            image.putpixel((5,5),(tick,a%256,int(e),255))
            return image
        with tempfile.TemporaryDirectory() as tmp:
            for data, count in [(kneel(Body()),32), (attack('DN','resisted'),48)]:
                result = export_sheet(data,cell,tmp,'SO',size=16)
                m = result['meta']
                j = json.loads((Path(tmp)/m['image']).with_suffix('.json').read_text())
                self.assertEqual(result,j)
                self.assertEqual(len(result['frames']),count)
                self.assertEqual(sum(f['durationTicks'] for f in j['frames']), len(data['pelvis']))
                with Image.open(Path(tmp)/m['image']) as sheet:
                    for key,event in m['events'].items():
                        pos = result['frames'][event['index']]['frame']
                        self.assertEqual(sheet.getpixel((pos['x']+5,pos['y']+5))[0],event['tick'])
                with self.assertRaises(FileExistsError):
                    export_sheet(data,cell,tmp,'SO',size=16)
                with self.assertRaises(ValueError):
                    export_sheet(data,cell,tmp,'O',size=16,ticks=[0])
            self.assertEqual(len(key_ticks('walk',62)),16)
            self.assertIn(31, key_ticks('walk',62))
            with self.assertRaises(ValueError):
                export_sheet(kneel(Body()), lambda *args: Image.new('RGBA',(16,16)),tmp,'S',size=16)


if __name__ == '__main__':
    unittest.main()
