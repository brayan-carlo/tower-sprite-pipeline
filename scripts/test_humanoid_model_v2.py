"""Offline V2 tests. Small synthetic mesh, no user files or provider."""
from pathlib import Path
import json
import unittest
from tempfile import TemporaryDirectory
import numpy as np
from PIL import Image
from humanoid_model import (add_part, axes, digest, material_name, project, resolve_asset,
                            rings, skin_batches, validate_mesh)
from humanoid_model_check import (angular_checks, check_atlas, check_sculpt, compare_png,
                                  compare_region_controls, inspect_frame, preflight,
                                  prove_rigid, recommend_pivot)
from humanoid_surfaces import bake_atlas


def example():
    data={k:np.empty((0,n)) for k,n in [('v',3),('vn',3),('tex',2),('weights',3),('aux',4)]}
    data.update(shade=np.empty(0),group=np.empty(0,dtype=int),
                labels=np.array([],dtype='U1'),tri=np.empty((0,3),dtype=int))
    for i in range(2):
        q=np.linspace(0,2*np.pi,12,endpoint=False)[None,:]
        z=np.linspace(0,8,6)[:,None]
        p=np.stack(np.broadcast_arrays(np.sin(q)*2+i*6,np.cos(q)*2,z),axis=-1)
        add_part(data,'Solid'+str(i),p,np.broadcast_to([i,i,0.],p.shape))
    return data


class FittedTests(unittest.TestCase):
    def setUp(self):
        self.m=example()
        self.p={'parts':{'skin':['Solid']},'rigid':['Solid0'],
                'game':{'size':36,'pivot':[18,24],'border':2,'density':1.,'elevation':26}}
        self.c={'skin':np.broadcast_to(np.eye(4),(2,2,4,4)).copy(),'fps':50.}

    def test_sensor_axes_and_angles(self):
        for angle in np.arange(16)*22.5:
            a=axes(angle,26)
            np.testing.assert_allclose(a@a.T,np.eye(3),atol=1.e-12)
            self.assertAlmostEqual(np.linalg.det(a),1.)
        np.testing.assert_allclose(project(np.array([[0.,0.,2.]]),
            dict(azimuth=0,elevation=0,density=3,origin=[1,14])),[[1,8]])

    def test_ring_contract_and_binding(self):
        validate_mesh(self.m,2)
        self.assertEqual(len(list(rings(self.m))),2)
        self.m['weights'][0,2]=1.1
        with self.assertRaises(ValueError):
            validate_mesh(self.m,2)

    def test_one_material_per_piece(self):
        self.assertEqual(material_name(self.p,'Solid0'),'skin')
        self.p['parts']['boot']=['Solid0']
        for key in ['Solid0','Missing']:
            with self.assertRaises(ValueError):
                material_name(self.p,key)

    def test_disallow_external_or_changed_sources(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            outer=base/'outer'
            outer.write_text('test')
            inner=base/'inner'
            inner.mkdir()
            with self.assertRaises(ValueError):
                resolve_asset(inner,('../outer',digest(outer)))
            with self.assertRaises(ValueError):
                resolve_asset(base,('outer','0'*64))

    def test_seams_contained_and_deterministic(self):
        atlas,boxes=bake_atlas(self.m,self.p,width=128)
        self.assertGreater(check_atlas(self.m,boxes,atlas),0)
        self.assertEqual(atlas.tobytes(),bake_atlas(example(),self.p,width=128)[0].tobytes())
        self.m['corner_uv'][0,0]=[-1,-1]
        with self.assertRaises(ValueError):
            check_atlas(self.m,boxes,atlas)

    def test_reversed_triangle_and_shifted_contact(self):
        for idx,change in [(0,[0,0,.3]),(20,[18,22,24])]:
            b=example()
            b['v'][idx]+=change
            with self.assertRaises(ValueError):
                check_sculpt(self.m,b)

    def test_rigid_parts_and_contact(self):
        prove_rigid(self.m,self.c,self.p['rigid'])
        self.c['skin'][1,0,0,0]=2
        with self.assertRaises(ValueError):
            prove_rigid(self.m,self.c,self.p['rigid'])

    def test_skin_weights_and_input_unchanged(self):
        self.c['skin'][1,1,0,3]=6.
        self.m['weights'][0]=[0.,1.,.5]
        before=self.m['v'].copy()
        a,b=list(skin_batches(self.m,self.c['skin']))
        np.testing.assert_allclose(b[0]-a[0],[3,0,0])
        np.testing.assert_array_equal(before,self.m['v'])

    def test_fit_uses_all_clips(self):
        other=dict(skin=self.c['skin'].copy(),fps=50.)
        other['skin'][1,:,0,3]=21
        r=preflight(self.m,{'walk':self.c,'punch':other},self.p)
        self.assertEqual(len(r['directions']),16)
        self.assertLess(r['directions']['0.0']['original_margin'],0.)
        self.assertGreaterEqual(r['directions']['0.0']['margin'],2.)

    def test_pivot_and_oversize(self):
        self.assertEqual(recommend_pivot([-65,-140,112.75,28],192,[96,154],2),[72,154])
        self.assertEqual(recommend_pivot([-30,-148,75,22],192,[96,154],2),[96,154])
        self.assertIsNone(recommend_pivot([-99,-140,112,28],192,[96,154],2))

    def test_alpha_detachment_and_empty_frame(self):
        a=Image.new('RGBA',(16,16))
        with self.assertRaises(ValueError):
            inspect_frame(a)
        a.paste((1,1,1,255),(2,2,8,8))
        a.paste((1,1,1,255),(11,10,13,12))
        self.assertEqual(inspect_frame(a)['islands'],[4])

    def test_wrap_and_missing_views(self):
        item=dict(area=100,margin=3,contrast=20,luminance=30,islands=[])
        rows=[dict(angle=i*22.5,actual=item.copy(),v2=item.copy()) for i in range(16)]
        self.assertFalse(angular_checks(rows))
        rows[-1]['v2']['area']=55
        self.assertEqual(angular_checks(rows)[0]['angle'],0.)
        with self.assertRaises(ValueError):
            angular_checks(rows[:-1])

    def test_appearance_regression_inside_region(self):
        p=dict(camera=dict(origin=[0,0],pivot=[1,1]),regions={'eye':[0,0,2,2]})
        source=Image.new('RGBA',(6,6),(170,84,44,255))
        a=Image.new('RGBA',(8,8))
        a.paste(source,(1,1))
        b=a.copy()
        b.putpixel((1,1),(10,10,10,255))
        scores={k:compare_png(source,i,p) for k,i in [('actual',a),('v2',b)]}
        self.assertEqual(scores['v2']['eye']['iou'],1.)
        self.assertIn('color/eye',compare_region_controls(scores,p))

    def test_tint_is_configurable_per_character(self):
        old,_=bake_atlas(self.m,self.p,width=128)
        self.p['material_tint']={'skin':[.75,1.,1.]}
        new,_=bake_atlas(self.m,self.p,width=128)
        a,b=map(np.asarray,[old,new])
        self.assertGreater(np.count_nonzero(a[:,:,0]!=b[:,:,0]),0)
        np.testing.assert_array_equal(a[:,:,1:],b[:,:,1:])
        self.p['material_tint']['skin']=[1.,float('nan'),1.]
        with self.assertRaises(ValueError):
            bake_atlas(self.m,self.p,width=128)

    def test_example_is_portable(self):
        path=Path(__file__).resolve().parents[1]/'assets/examples/humanoid-3d/ogro-modelo-v2.json'
        p=json.loads(path.read_text(encoding='utf8'))
        self.assertEqual(p['version'],2)
        for name,fingerprint in p['inputs'].values():
            self.assertFalse(Path(name).is_absolute())
            self.assertEqual(len(fingerprint),64)


if __name__=='__main__':
    unittest.main()
