"""Offline regression fixtures, independent of the user's exported model."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import numpy as np
from PIL import Image
from humanoid_model import add_part, digest, project
from humanoid_face import ellipse, sculpt_face, validate_face, landmark_check, facial_solids
from humanoid_face_material import face_atlas
from humanoid_face_v21 import protected_body, verified
from humanoid_face_review import focus, profile_issues, preserve, id_mesh
from humanoid_model_check import check_atlas
from humanoid_material_check import check_geometry_frame


def fixture():
    examples=Path(__file__).resolve().parents[1]/'assets/examples/humanoid-3d'
    spec=json.loads((examples/'ogro-rostro-v21.json').read_text(encoding='utf8'))
    cam=json.loads((examples/'ogro-modelo-v2.json').read_text(encoding='utf8'))['camera']
    data={k:np.empty((0,n)) for k,n in [('v',3),('vn',3),('tex',2),('weights',3),('aux',4)]}
    data.update(shade=np.empty(0),group=np.empty(0,dtype=int),
                labels=np.array([],dtype='U1'),tri=np.empty((0,3),dtype=int))
    names=['Body']+[v for k,v in spec['mapping'].items() if k!='locks']+spec['mapping']['locks']
    for name in names:
        p=ellipse((10,20),[0,-45,216],[16.,15.,23.])
        add_part(data,name,p,np.broadcast_to([0,0,0.],p.shape))
    data['corner_uv']=np.ones((*data['tri'].shape,2))
    return spec,cam,data


class FaceTests(unittest.TestCase):
    def setUp(self):
        self.spec,self.cam,self.old=fixture()
        self.order=['head','barba']

    def build(self):
        return sculpt_face(self.old,self.spec,self.order,self.cam)

    def test_bilateral_landmarks_and_deviation(self):
        new,styles=self.build()
        a=landmark_check(new,self.spec,self.cam)
        self.assertTrue(all(p['within'] for p in a.values()))
        self.spec['landmarks_px']['eye_R'][0]+=6
        self.assertFalse(landmark_check(new,self.spec,self.cam)['eye_R']['within'])
        self.assertEqual(sum(v[1]=='iris' for v in styles.values()),2)
        self.assertEqual(sum(v[1]=='ivory' for v in styles.values()),8)
        tags=id_mesh(new,styles)
        self.assertEqual(set(np.rint(tags['aux'][:,2]*255).astype(int)),{0,32,80,110,140,170,200,230})

    def test_closed_and_reversed(self):
        new,styles=self.build()
        self.assertEqual(len(facial_solids(new,styles)),len(styles))
        new['tri']=new['tri'][:,::-1]
        with self.assertRaises(ValueError):
            facial_solids(new,styles)

    def test_avoid_unknown_mesh_or_bone(self):
        with self.assertRaises(ValueError):
            validate_face(self.spec,self.old,['head'])
        self.spec['mapping']['nose']='Body missing'
        with self.assertRaises(ValueError):
            self.build()

    def test_avoid_invalid_proportions(self):
        self.spec['shape']['eye_spacing']=.001
        with self.assertRaises(ValueError):
            self.build()

    def test_reject_ambiguous_angles(self):
        self.spec['profiles_deg']=[90,90]
        with self.assertRaises(ValueError):
            self.build()

    def test_invalid_outline(self):
        self.spec['outline_bands_px'].reverse()
        with self.assertRaises(ValueError):
            self.build()

    def test_profiles_require_near_eye_socket_and_mouth(self):
        parts=dict(eye_L=4,eye_R=0,socket_L=50,socket_R=0,mouth=8,enamel=4)
        self.assertFalse(profile_issues(parts,90,3))
        self.assertTrue(profile_issues(parts,270,3))
        for name in ('eye_L','enamel','mouth','socket_L'):
            self.assertTrue(profile_issues({**parts,name:0},90,3))
        self.assertTrue(profile_issues(dict(parts,eye_R=1),90,3))

    def test_protect_existing_atlas_and_binding(self):
        new,styles=self.build()
        base=Image.new('RGB',(2048,8),(42,21,19))
        image=Image.new('RGBA',(242,399),(54,50,49,255))
        depth=np.full((1296,960),90.)
        atlas,boxes=face_atlas(new,styles,base,image,self.cam,depth,self.spec['avoid_shoulder_px'])
        boxes['Body']={'rect':[0,0,8,8]}
        self.assertGreater(check_atlas(new,boxes,atlas),0)
        np.testing.assert_array_equal(np.asarray(atlas)[:8],np.asarray(base))
        self.assertEqual(protected_body(self.old,new,styles),200)
        new['weights'][0,1]=1
        with self.assertRaises(ValueError):
            protected_body(self.old,new,styles)

    def test_camera_moves_with_head(self):
        pose=np.eye(4)[None]
        center=np.array([0.,-46.,214.])
        pose[0,0,3]=22.
        for direction in (0,90,270):
            a,e,d,p=focus(pose,0,center,direction)
            cam=dict(azimuth=a,elevation=e,density=d,origin=p)
            np.testing.assert_allclose(project(center+[22,0,0],cam),[192,192])

    def test_immutable_control_and_masks(self):
        im=Image.new('RGBA',(9,9),(10,20,30,255))
        raw=im.copy()
        raw.putpixel((0,0),(11,20,30,255))
        raw.putpixel((4,5),(0,0,0,0))
        a=np.zeros((9,9),dtype=bool)
        b=a.copy()
        a[4,4]=True
        b[5,4]=True
        output,kept=preserve(im,raw,a,b)
        self.assertEqual(kept,1)
        self.assertEqual(check_geometry_frame(im,output,a,b,outline=True)['alpha_changed'],1)
        raw.putpixel((0,0),(0,0,0,0))
        with self.assertRaises(ValueError):
            preserve(im,raw,a,b)

    def test_expression_is_baked_only_on_named_features(self):
        from humanoid_expression import profile_sculpt
        model,styles=self.build()
        old={key:value.copy() for key,value in model.items()}
        profile_sculpt(model,styles,self.cam,380)
        for k in ('tri','weights','corner_uv','group'):
            np.testing.assert_array_equal(old[k],model[k])
        mask=np.isin(model['labels'][model['group']],list(styles))
        np.testing.assert_array_equal(old['v'][~mask],model['v'][~mask])
        for key in ('eye_R','eye_L'):
            name=next(label for label,(group,_) in styles.items() if group==key)
            part=model['labels'][model['group']]==name
            self.assertGreater(np.ptp(model['v'][part,1]),np.ptp(old['v'][part,1]))
        with self.assertRaises(ValueError):
            profile_sculpt(model,styles,self.cam,380,2.)

    def test_crown_moves_only_visible_face_rows_and_rejects_incomplete_guide(self):
        from humanoid_expression import match_crown
        model,styles=self.build()
        source=Image.new('RGBA',(242,399))
        source.paste((51,52,55,255),(127,13,171,30))
        control=Image.new('RGBA',self.cam['size'])
        x,y=np.subtract(self.cam['pivot'],self.cam['origin'])
        control.paste((51,52,55,255),(x+126,y+13,x+175,y+30))
        original={k:v.copy() for k,v in model.items()}
        report=match_crown(model,styles,self.cam,source,control)
        np.testing.assert_allclose(report['left'],1.)
        np.testing.assert_allclose(report['right'],-1.8)
        rows=project(original['v'],self.cam)[:,1]
        changed=np.any(original['v']!=model['v'],axis=1)
        self.assertTrue(changed.any())
        self.assertTrue(((rows[changed]>12)&(rows[changed]<30)).all())
        self.assertTrue(np.isin(model['labels'][model['group'][changed]],list(styles)).all())
        for k in ('weights','tri','group','corner_uv'):
            np.testing.assert_array_equal(original[k],model[k])
        source.paste((0,0,0,0),(0,20,242,21))
        with self.assertRaisesRegex(ValueError,'Crown not visible'):
            match_crown(model,styles,self.cam,source,control)

    def test_tangent_material_keeps_geometry_and_the_rest_of_the_model(self):
        from humanoid_expression import oblique_texture
        model,styles=self.build()
        # The unpainted fixture starts at 100% secondary coverage. Exercise mixed UVs.
        model['aux'][:,2]=.23
        old={k:v.copy() for k,v in model.items()}
        oblique_texture(model,styles,self.cam)
        for k in old.keys()-{'aux'}:
            np.testing.assert_array_equal(model[k],old[k])
        for axis in (0,1,3):
            np.testing.assert_array_equal(model['aux'][:,axis],old['aux'][:,axis])
        changes=model['aux'][:,2]>old['aux'][:,2]
        self.assertTrue(changes.any())
        self.assertTrue(np.all(model['aux'][changes,2]<=1))
        self.assertTrue(np.isin(model['labels'][model['group'][changes]],list(styles)).all())
        with self.assertRaises(ValueError):
            oblique_texture(model,styles,self.cam,-.1)

    def test_local_uv_correction_cannot_leak_into_equipment(self):
        from types import SimpleNamespace
        from humanoid_expression import atlas_samples,adapt_atlas
        raw=np.zeros((6,6,4),dtype='u1')
        raw[0,0]=[1,0,1,255]
        raw[4,4]=[2,0,1,255]
        raw[1,1]=[2,0,0,255]
        stage=SimpleNamespace(w=2,h=2,high=SimpleNamespace(size=(6,6)),draw=lambda *a,**k:raw)
        cam=dict(self.cam,pivot=[0,0],origin=[0,0])
        source=Image.new('RGBA',(2,2),'white')
        atlas=Image.new('RGB',(256,257),(49,49,46))
        samples=atlas_samples(stage,None,cam,source,atlas,{'skin':None},
                               {'skin':dict(rect=[1,256,2,1])})
        self.assertEqual(samples[0].tolist(),[65537,65538])
        original=np.asarray(atlas).reshape(-1,3).astype(float)
        colors=original.copy()
        diff=np.zeros((2,2,3))
        diff[:]=[255,-150,0]
        active=np.array([[True,True],[True,False]])
        adapt_atlas(samples,original,colors,diff,active)
        self.assertEqual(np.flatnonzero(np.any(colors!=original,axis=1)).tolist(),[65537])
        self.assertLessEqual(colors[65537,0]-colors[65537,2],12.)
        raw[0,0,2]=2
        with self.assertRaisesRegex(ValueError,'invalid coordinates'):
            atlas_samples(stage,None,cam,source,atlas,{},{})

    def test_jaw_albedo_is_separate_from_leather(self):
        from humanoid_face_fit import albedo
        source=np.zeros((120,196,4),dtype='u1')
        source[:]=[149,83,22,255]
        original=source.copy()
        paint=np.asarray(albedo(source,source.astype(float)))
        np.testing.assert_array_equal(paint[80,182,:],original[80,182,:])
        self.assertLess(int(paint[200,182,0]),45)
        self.assertEqual(paint[200,182,3],255)
        np.testing.assert_array_equal(original,source)

    def test_wrong_reference_bytes_fail(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            path=root/'entry'
            path.write_bytes(b'Old')
            hashes={'entry':digest(path)}
            self.assertEqual(verified(root,hashes,'entry'),path.resolve())
            path.write_bytes(b'New')
            with self.assertRaises(ValueError):
                verified(root,hashes,'entry')


if __name__=='__main__':
    unittest.main()
