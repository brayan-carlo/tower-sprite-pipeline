"""Unit tests with synthetic sections and measured directions."""
import json, unittest, tempfile
from pathlib import Path
import numpy as np
from dataclasses import replace
from humanoid_weapon import Weapon,verify_mesh,measure

class WeaponTests(unittest.TestCase):
    def setUp(self):
        self.sword=Weapon('blade','sword','palm','edge',(0,0,-1),(1,0,0),40,55,6,2)
        self.mesh=np.array([[3,0,-40],[-3,0,-40],[0,-1,-40],[0,1,-40],[0,0,-55]])
        self.r=np.tile(np.eye(4),(7,1,1))
    def sweep(self,v):
        a=self.r.copy()
        a[:,:3,3]=np.arange(len(a))[:,None]*v
        return a
    def test_edge_broadside_reversed_and_draw(self):
        for delta,degrees in [([1,0,0],0),([1,0,3],0),([0,1,0],90),([-1,0,0],180)]:
            vals=measure(self.sweep(delta),self.sword,60)
            np.testing.assert_allclose(abs(vals['signedError']),degrees)
        self.assertTrue(np.isnan(measure(self.r,self.sword,60)['signedError']).all())
    def test_world_rotation(self):
        z=np.array([[0,-1,0,0],[1,0,0,0],[0,0,1,0],[0,0,0,1]])
        track=z@self.sweep([1,0,2])
        np.testing.assert_allclose(measure(track,self.sword,30)['signedError'],0)
    def test_cross_section(self):
        self.assertEqual(verify_mesh(self.mesh,self.sword)['widthCm'],6)
        with self.assertRaises(ValueError):verify_mesh(self.mesh,replace(self.sword,active=(0,1,0)))
        with self.assertRaises(ValueError):verify_mesh(self.mesh*.01,self.sword)
    def test_no_guess(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'props.json'
            path.write_text(json.dumps({'unit':'cm','items':[vars(self.sword)]}))
            with self.assertRaises(ValueError):Weapon.from_json(path,'other')
            self.assertEqual(Weapon.from_json(path,'blade').parent,'palm')
    def test_guard_and_nonrigid(self):
        with self.assertRaises(ValueError):measure(self.r,Weapon('buckler','shield','arm','guard'),60)
        self.r[:,2,2]=1.1
        with self.assertRaises(ValueError):measure(self.r,self.sword,60)
    def test_thrust_and_face(self):
        for gear,v in [(Weapon('lance','spear','palm','tip',(0,0,-1),(0,0,-1),70,70),[0,0,-1]),
                       (Weapon('head','mallet','arm','face',(0,0,-1),(0,1,0),35,40),[0,1,0])]:
            np.testing.assert_allclose(measure(self.sweep(v),gear,60)['signedError'],0)
if __name__=='__main__':unittest.main()
