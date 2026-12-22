"""Offline regression checks for the default walk and a fitted, loaded character."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import humanoid_actions
from humanoid_3d import Body, Gait, check_clip, check_contacts, retarget
from humanoid_balance import refine_fitted, _steady_head

SAMPLES = humanoid_actions.EXAMPLES


def profile(name):
    return (json.loads((SAMPLES / (name+'.json')).read_text(encoding='utf-8')))


class BalanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = profile('ogro')
        with np.load(SAMPLES / cls.profile['walk_control'], allow_pickle=False) as data:
            cls.control = dict(data)
        cls.walk = refine_fitted(cls.control, cls.profile)
        with np.load(SAMPLES / 'paso_base.npz', allow_pickle=False) as data:
            cls.clip = dict(data)
        cls.source = Body(**json.loads(str(cls.clip['source'])))

    def test_default_ogre_profile_moves_on_both_supports(self):
        report = json.loads(self.walk['walk_review'])
        self.assertEqual(report['flags'], [])
        for side in ('L','R'):
            old, new = report['before'][side], report['after'][side]
            self.assertGreater(old['pelvisCrossFrame'], old['doubleSupportEndFrame'])
            self.assertTrue(new['heelFrame'] <= new['pelvisCrossFrame'] <= new['doubleSupportEndFrame'])
            self.assertLess(new['shoulderJerkRmsMS3'], .65*old['shoulderJerkRmsMS3'])
            self.assertGreater(new['shoulderSweepCm'], .65*old['shoulderSweepCm'])
            self.assertGreater(new['hipExcursionCm'], old['hipExcursionCm'])
        # Opposing frontal tilts at midstance on both sides, including the clothed shoulder.
        for i, sign in [(16,1), (47,-1)]:
            for bone, direction in [('arm',-sign),('thigh',sign)]:
                delta = self.walk[bone+'.L'][i,2,3]-self.walk[bone+'.R'][i,2,3]
                self.assertGreater(direction*delta, 1.)

    def test_head_damping_preserves_transfer_and_neck_chain(self):
        # Reproduce V1.1 without the final cervical pass, from the same control.
        with patch('humanoid_balance._steady_head', return_value={
                'beforeCm':0., 'afterCm':0., 'neckLengthErrorCm':0.}):
            previous = refine_fitted(self.control, self.profile)
        new = self.walk
        for k, v in previous.items():
            if k not in ('neck','head','barba','skin','walk_review'):
                np.testing.assert_array_equal(new[k],v,err_msg=k)
        a, b = (np.ptp(w['head'][:,0,3]) for w in (previous,new))
        self.assertTrue(.45*a < b < .75*a)
        report = json.loads(new['walk_review'])['headBalance']
        self.assertAlmostEqual(report['beforeCm'],a)
        self.assertAlmostEqual(report['afterCm'],b)
        self.assertLessEqual(report['maxCorrectionDeg'],10.000001)
        self.assertLess(report['maxVerticalChangeCm'],.5)
        np.testing.assert_array_equal(previous['neck'][:,:3,3],new['neck'][:,:3,3])
        local = np.linalg.inv(new['neck']) @ new['head']
        expected = np.linalg.inv(previous['neck']) @ previous['head']
        np.testing.assert_allclose(local[:,:3,3], expected[:,:3,3],atol=1e-8)
        for k in ('neck','head'):
            r = new[k][:,:3,:3]
            np.testing.assert_allclose(np.linalg.det(r),1.,atol=1e-8)
        step = np.roll(new['head'][:,0,3],-1)-new['head'][:,0,3]
        self.assertLessEqual(abs(step[-1]),np.max(abs(step[:-1])))
        self.assertLess(abs(step[-1]-step[0]),.2)

    def test_quiet_head_disabled_gain_and_phase_alignment(self):
        b = Body(**self.profile['body'])
        g = Gait(**self.profile['gait'])
        keys = ('pelvis','neck','head')
        for opt in ('quiet','disabled','no_shift'):
            w = {k:self.control[k].copy() for k in keys}
            if opt == 'quiet':
                w['head'][:,0,3] = 1.
            elif opt == 'no_shift':
                w['pelvis'][:,0,3] = 0.
            src = {k:v.copy() for k,v in w.items()}
            _steady_head(w,b,replace(g,stabilization=0.) if opt=='disabled' else g,50.)
            for key in keys:
                np.testing.assert_array_equal(w[key],src[key])
        # A periodic filter must not assume that the file starts at a reversal.
        w = {k:self.control[k].copy() for k in keys}
        shifted = {k:np.roll(v,9,axis=0) for k,v in w.items()}
        _steady_head(w,b,g,50.)
        _steady_head(shifted,b,g,50.)
        for key in keys:
            np.testing.assert_allclose(shifted[key],np.roll(w[key],9,axis=0),atol=1e-9)

    def test_rig_contacts_and_clock_are_preserved(self):
        data = self.walk
        self.assertEqual(check_clip(data)[:2], (62,50.))
        check_contacts(data, data['stride'])
        for key in ['fps','events','travel_cm','stride','bind','order','loop','support_L']:
            np.testing.assert_array_equal(data[key], self.control[key])
        for side in ('L','R'):
            for bone in ('foot','tip','heel','toes'):
                name = bone+'.'+side
                np.testing.assert_array_equal(data[name], self.control[name])
            body = Body(**self.profile['body'])
            for a,b in [('clavicle','arm'),('arm','forearm'),('forearm','hand'),
                        ('thigh','shin'),('shin','foot')]:
                lengths = np.linalg.norm((data[a+'.'+side]-data[b+'.'+side])[:,:3,3], axis=1)
                np.testing.assert_allclose(lengths, getattr(body,a), atol=1e-8)
            for joint in ('knee','elbow'):
                self.assertGreaterEqual(min(data[joint+'_'+side]), self.profile['gait'][joint+'_min'])
        np.testing.assert_allclose(data['skin'] @ data['bind'],
                                   np.stack([data[k] for k in data['order']],axis=1),atol=1e-8)

    def test_shoulder_cover_and_other_attachments_keep_local_motion(self):
        for name,parent in self.profile['attachments'].items():
            np.testing.assert_allclose(np.linalg.inv(self.control[parent]) @ self.control[name],
                                       np.linalg.inv(self.walk[parent]) @ self.walk[name],atol=1e-8)

    def test_auto_without_a_fitted_control_on_different_builds(self):
        for name in ('compacto','alto'):
            cfg = profile(name)
            g, b = Gait(**cfg['gait']), Body(**cfg['body'])
            self.assertEqual(g.coordination,'auto')
            for hz in (50,60):
                driver = dict(self.clip, fps=hz)
                w, d = retarget(driver, self.source, b, g)
                self.assertTrue(d['coordinated'])
                report = json.loads(d['walk_review'])
                self.assertEqual(report['flags'], [])
                level = report['headBalance']
                self.assertTrue(.5*level['beforeCm'] < level['afterCm'] < level['beforeCm'])
                self.assertLess(level['neckLengthErrorCm'],1.e-7)
                self.assertEqual(d['fps'], hz)
                check_contacts(w, d['stride'])
                for side in ('L','R'):
                    self.assertGreater(np.ptp(w['arm.'+side][:,1,3]), .1*b.clavicle)

    def test_approved_controls_remain_locked(self):
        for name in ('guerrero','guerrero-v31'):
            cfg = profile(name)
            g, b = Gait(**cfg['gait']), Body(**cfg['body'])
            self.assertEqual(g.coordination, 'preserve')
            old, info = retarget(self.clip,self.source,b,g)
            self.assertNotIn('coordinated', info)
            new, _ = retarget(self.clip,self.source,b,replace(g,coordination='auto'))
            np.testing.assert_array_equal(new['foot.L'],old['foot.L'])
            self.assertFalse(np.allclose(new['clavicle.L'],old['clavicle.L']))

    def test_rejects_repeated_pass_and_bad_attachments_or_events(self):
        with self.assertRaisesRegex(ValueError, 'unmodified'):
            refine_fitted(self.walk, self.profile)
        for patch_data in (dict(action='attack'),dict(loop=False),dict(events='{}'),
                           dict(support_L=np.zeros(62)),dict(travel_cm=np.zeros(62))):
            with self.assertRaises(ValueError):
                refine_fitted(dict(self.control, **patch_data),self.profile)
        with self.assertRaisesRegex(ValueError,'unmapped attachment'):
            refine_fitted(self.control,dict(self.profile,attachments={}))
        with self.assertRaises(ValueError):
            Gait(coordination='silent')

    def test_ordinary_walk_command_reproduces_fitted_movement(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'walk.npz'
            argv = ['humanoid_actions.py','walk',str(path),'--profile',str(SAMPLES/'ogro.json')]
            with patch.object(sys,'argv',argv), patch('builtins.print'):
                humanoid_actions.main()
                with self.assertRaises(FileExistsError):
                    humanoid_actions.main()
            with np.load(path,allow_pickle=False) as out:
                np.testing.assert_array_equal(out['skin'],self.walk['skin'])
                self.assertTrue(out['coordinated'])


if __name__=='__main__':
    unittest.main()
