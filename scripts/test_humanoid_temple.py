"""Offline material tests for the ogre's localized oblique texture correction."""
import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from humanoid_face import sculpt_face
from humanoid_face_material import face_atlas
from humanoid_face_film import temple_sequence
from humanoid_face_review import (directional_detail, summarize_detail, temple_flags,
                                   temple_pair, summarize_temple, focus)
from humanoid_model_render import Scene
from humanoid_temple import bake, verify_material, region, selected_parts
from test_humanoid_face import fixture


class TempleMaterialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec,cam,raw=fixture()
        cls.cam=cam
        cls.spec=spec
        model,styles=sculpt_face(raw,spec,['head','barba'],cam)
        image=Image.new('RGBA',(242,399),(54,50,49,255))
        atlas,boxes=face_atlas(model,styles,Image.new('RGB',(2048,8),(42,21,19)),image,cam,
                                np.full((1296,960),90.),spec['avoid_shoulder_px'])
        # Part of the surface uses the calibrated drawing, part already has local pigment.
        model['aux'][:,2]=.14
        cls.old,cls.styles,cls.boxes,cls.atlas,cls.source=model,styles,boxes,atlas,image
        cls.new,cls.rects=bake(model,styles,boxes,cam,atlas)

    def test_both_sides_taper_and_neck_is_excluded(self):
        pos=np.array([[12,-48,232],[-12,-48,232],[0,-48,232],[11,-42,212],[9,-19,231]])
        np.testing.assert_allclose(region(pos),[1.,1.,0.,0.,0.])
        names=self.old['labels'][self.old['group']]
        self.assertEqual(len(self.rects),4)
        support=self.new['temple'][:,2]>0.
        self.assertTrue(np.all(np.isin(names[support],selected_parts(self.styles))))
        self.assertTrue((self.old['v'][support,0]>0).any())
        self.assertTrue((self.old['v'][support,0]<0).any())

    def test_repeatable_grain_and_wrapped_u(self):
        again,boxes=bake(self.old,self.styles,self.boxes,self.cam,self.atlas)
        np.testing.assert_array_equal(again['temple_map'],self.new['temple_map'])
        self.assertEqual(boxes,self.rects)
        for x,y,w,h in self.rects.values():
            image=again['temple_map'][y:y+h]
            np.testing.assert_array_equal(image[:,x-2:x],image[:,x+w-2:x+w])
            np.testing.assert_array_equal(image[:,x+w:x+w+2],image[:,x:x+2])
        for k in self.old:
            np.testing.assert_array_equal(self.old[k],again[k])
        with self.assertRaisesRegex(ValueError,'already present'):
            bake(again,self.styles,self.boxes,self.cam,self.atlas)

    def test_refuses_damaged_uv_unauthorized_edits_or_missing_profiles(self):
        for key in ('v','weights','corner_uv','temple'):
            corrupted=dict(self.new)
            corrupted[key]=corrupted[key].copy()
            corrupted[key][0,-1]=.5
            with self.assertRaises(ValueError):
                verify_material(self.old,corrupted,self.rects,self.styles)
        with self.assertRaises(ValueError):
            bake(self.old,{},self.boxes,self.cam,self.atlas)

    def test_paired_renderer_keeps_reference_and_changes_both_sides(self):
        pose=np.repeat(np.eye(4)[None],2,axis=0)
        stage=Scene(self.new,self.source,192,192,3,atlas=self.atlas)
        for angle in (self.cam['azimuth'],45,247.5):
            args=(pose,*focus(pose,0,self.spec['center_cm'],angle,192,2.2,self.cam['elevation']))
            before,after,stats=temple_pair(stage,args,measure_texture=True)
            self.assertEqual(stats['outside'],0)
            self.assertEqual(before.getchannel('A').tobytes(),after.getchannel('A').tobytes())
            if angle==self.cam['azimuth']:
                self.assertEqual(before.tobytes(),after.tobytes())
            else:
                self.assertGreater(stats['changed'],0)
                self.assertLess(stats['remaining_area'],stats['source_area'])
        with self.assertRaises(ValueError):
            Scene(self.old,self.source,192,192,3,context=stage.ctx,atlas=self.atlas).draw(*args,paired=True)

    def test_sensor_detects_a_leak_even_if_the_material_pass_is_quiet(self):
        original=Image.new('RGBA',(3,3),(10,20,30,255))
        changed=original.copy()
        changed.putpixel((2,2),(11,20,30,255))
        hits=np.zeros((9,9,4),dtype='u1')
        hits[0:2,0:2,0]=255
        stage=SimpleNamespace(h=3,w=3,draw=lambda **k:(original,changed,hits))
        with self.assertRaisesRegex(ValueError,'outside'):
            temple_pair(stage,())
        self.assertIsNone(directional_detail(original,changed,np.zeros((3,3),bool)))

    def test_anisotropy_check_does_not_reward_blur(self):
        y,x=np.indices((40,40))
        band=np.where((x//3)%2,150,40).astype('u1')
        grain=np.random.default_rng(55).integers(25,168,band.shape,dtype='u1')
        image=lambda p: Image.fromarray(p).convert('RGB')
        mask=np.ones(band.shape,dtype=bool)
        row=directional_detail(image(band),image(grain),mask)
        self.assertGreater(row['before']['alignment'],row['after']['alignment'])
        flat=directional_detail(image(band),image(np.full_like(band,60)),mask)
        _,issues=summarize_detail({'shot-02':{'texture':flat},'shot-11':{'texture':flat}})
        self.assertIn('inspect texture contrast left',issues)
        self.assertIn('inspect texture contrast right',issues)

    def test_uncovered_or_one_sided_stretch_cannot_pass(self):
        data={f'reposo_-{i:02d}':dict(changed=10,source_area=5.,remaining_area=1.)
              for i in range(16)}
        data['png']=dict(changed=0)
        self.assertFalse(temple_flags(data))
        data['reposo_-02']['remaining_area']=4.
        data['reposo_-11']['changed']=0
        data['png']['changed']=1
        self.assertEqual(len(temple_flags(data)),3)
        with self.assertRaises(ValueError):
            summarize_temple({})

    def test_full_native_motion_and_loop(self):
        clips={'walk':{'skin':np.arange(62),'fps':50},'punch':{'skin':np.arange(94),'fps':50}}
        fps,seq=temple_sequence(None,clips,-34.)
        self.assertEqual(fps,50)
        self.assertAlmostEqual(seq[0][1]%360,seq[-1][1]%360)
        for label,count in [('Marcha',62),('Puñetazo',94)]:
            chosen=[(p,d) for p,d,title in seq if title.startswith(label)]
            self.assertEqual([int(p) for p,_ in chosen],list(range(count))*2)
            self.assertEqual(len(set(d for _,d in chosen)),2)
        clips['punch']['fps']=25
        with self.assertRaises(ValueError):
            temple_sequence(None,clips,0.)


if __name__=='__main__':
    unittest.main()
