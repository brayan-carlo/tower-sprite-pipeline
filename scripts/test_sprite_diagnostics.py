"""Nicolás 001, 002, 005, 007, 010, 019, 021, 022, 028 and 030."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image,ImageDraw
from sprite_previews import gif_delays, transparent_gif, small_apng, compare_palettes, study_recipe
from sprite_inventory import inventory,alpha_measurements
from sprite_alignment import align_body_x, planted_pivots
from sheet_video import low_contrast_edges, low_contrast_runs
from sheet_workflow_state import sha_file
from sheet_images import _gif_bytes


def samples(count=8):
    frames=[]
    for index in range(count):
        pic=Image.new('RGBA',(64,64))
        draw=ImageDraw.Draw(pic)
        draw.rectangle((18,16,41,40),fill=(32,36,30,255))
        draw.line((20,21,58,3+index*2),fill=(224,159,73,255))
        draw.rectangle((7+index*2,29,13+index*2,41),fill=(39,41,42,255))
        frames.append(pic)
    return frames


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.root=Path(tmp.name)
        self.addCleanup(tmp.cleanup)
        self.frames=samples()

    def test_guide_inventory_with_two_cadences_and_wrong_source(self):
        from test_directional_workflow import observations
        import sprite_view_guides as guides
        source=self.root/'original.png'
        pose=self.root/'guide.png'
        self.frames[0].save(source)
        self.frames[1].save(pose)
        digest=sha_file(source)
        receipt=guides.register(self.root/'library',source,pose,observations(source,pose,'front'))
        entries=[dict(path=pose,view='front',receipt=receipt),dict(path=source,view='right',source_sha256='1'*64)]
        for n in (6,8):
            path=self.root/f'{n}.gif'
            path.write_bytes(transparent_gif(self.frames[:n],140,True)[0])
            entries.append(dict(path=path,view='left'))
        before=[sha_file(item['path']) for item in entries]
        report=inventory(digest,entries)
        rows=report['views']
        self.assertEqual(rows['front'][0]['provenance'],'matched_guide')
        self.assertEqual(rows['right'][0]['provenance'],'different_source')
        self.assertEqual([i['frames'] for i in rows['left']],[6,8])
        self.assertEqual(rows['left'][0]['delays_ms'],[140]*6)
        self.assertTrue(all(i['visual_review']=='pending' for group in rows.values() for i in group))
        self.assertFalse(report['delivery_allowed'])
        self.assertEqual(before,[sha_file(item['path']) for item in entries])

    def test_inventory_command_accepts_windows_bom_and_unicode(self):
        import subprocess
        import sys
        path=self.root/'puñetazo.png'
        self.frames[3].save(path)
        path_list=self.root/'lista.json'
        path_list.write_text(json.dumps([dict(view='front',path=str(path))],
                                        ensure_ascii=False),encoding='utf-8-sig')
        process=subprocess.run([sys.executable,'-X','utf8','-B',
                                str(Path(__file__).with_name('sprite_inventory.py')),
                                '--master-sha256',sha_file(path),'--list',str(path_list)],
                               cwd=self.root,capture_output=True,check=True)
        result=json.loads(process.stdout)
        self.assertEqual(result['views']['front'][0]['sha256'],sha_file(path))
        self.assertFalse(result['delivery_allowed'])

    def test_alpha_speck(self):
        from generic_sprite_images import normalize_source
        img=self.frames[0]
        self.assertIsNone(alpha_measurements(img)['warning'])
        img.putpixel((0,63),(255,255,255,1))
        f=self.root/'alpha.png'
        img.save(f)
        before=sha_file(f)
        r=normalize_source(f,None)[1]['alpha_review']
        self.assertEqual(r['warning'],'RESIDUAL_ALPHA_BOUNDS')
        self.assertNotEqual(r['thresholds'][0]['bbox'],r['thresholds'][3]['bbox'])
        self.assertEqual(before,sha_file(f))

    def test_area_preserves_partial_alpha_and_timeline(self):
        original=[p.tobytes() for p in self.frames]
        for method in ('area','nearest'):
            data=small_apng(self.frames,(16,16),100,True,method)
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual((im.n_frames,im.size,im.info['loop']),(8,(16,16),0))
                for i in range(8):
                    im.seek(i)
                    self.assertEqual(im.info['duration'],100)
                    a=np.array(im)[:,:,3]
                    self.assertEqual(bool(((a>0)&(a<255)).any()),method=='area')
        self.assertEqual([p.tobytes() for p in self.frames],original)

    def test_study_matches_render_no_ledger(self):
        from test_native_articulation import LayerRecipeTests
        fixture=LayerRecipeTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        rendered,base=fixture.run_recipe()
        report=study_recipe(fixture.root/'recipe.json',self.root/'preview')
        self.assertEqual(report['recipe_sha256'],base['recipe_sha256'])
        self.assertEqual(report['frame_pixel_sha256'],base['frame_pixel_sha256'])
        for j,pic in enumerate(rendered,1):
            with Image.open(self.root/'preview'/f'pose-{j:02d}.png') as local:
                self.assertEqual(pic.tobytes(),local.tobytes())
        self.assertFalse(report['delivery_allowed'])
        self.assertFalse(list(self.root.rglob('task.json')))
        path=fixture.root/'recipe.json'
        path.write_text(json.dumps(dict(fixture.data,action='attack',frame_ms=125)),encoding='utf8')
        timed=study_recipe(path,self.root/'timed',4)
        self.assertEqual(timed['event'],dict(frame=4,game_ms=375,gif_ms=370))

    def test_delays_avoid_drift_and_preserve_pixels(self):
        for ms in (100,120,125,150):
            delays=gif_delays(ms,8)
            self.assertEqual(sum(delays),ms*8)
            self.assertLessEqual(max(abs(sum(delays[:i])-ms*i) for i in range(9)),5)
            self.assertEqual(delays,[120,130]*4 if ms==125 else [ms]*8)
            data,decoded=transparent_gif(self.frames,ms,False)
            control=transparent_gif(self.frames,120,False)[1]
            for src,ref,actual in zip(self.frames,control,decoded):
                self.assertTrue(ref.tobytes()==actual.tobytes())
                a,b=np.asarray(src),np.asarray(actual)
                np.testing.assert_array_equal(a[:,:,3],b[:,:,3])
                np.testing.assert_array_equal(a[a[:,:,3]>0],b[a[:,:,3]>0])
            if ms%10==0:
                self.assertEqual(data,_gif_bytes(self.frames,ms,False,binary_alpha=True))
            with Image.open(io.BytesIO(data)) as image:
                self.assertNotIn('loop',image.info)

    def test_exact_hold_keeps_eight_individual_delays(self):
        holds=[self.frames[0]]*3+self.frames[1:5]+self.frames[:1]
        for loop in (True,False):
            data,images=transparent_gif(holds,125,loop)
            self.assertEqual(len(images),8)
            self.assertTrue(images[0].tobytes()==images[2].tobytes())

    def test_actor_binary_mask_with_closure(self):
        from background_export import isolated_actor_gif
        self.frames[0].putpixel((2,2),(80,60,30,127))
        data=isolated_actor_gif(self.frames,100)
        with Image.open(io.BytesIO(data)) as im:
            for i in list(range(8))+[0]:
                im.seek(i)
                self.assertEqual(im.info['duration'],100)
                self.assertEqual(im.info['loop'],0)
                self.assertEqual(im.disposal_method,2)
                np.testing.assert_array_equal(np.asarray(im.convert('RGBA'))[:,:,3]>0,np.asarray(self.frames[i])[:,:,3]>=128)

    def test_low_contrast_and_clearance(self):
        dark=Image.new('RGB',(128,128),(30,30,30))
        noisy=np.asarray(dark)+np.random.default_rng(4).integers(-3,4,(128,128,3))
        safe=dark.copy()
        ImageDraw.Draw(dark).rectangle((0,21,76,32),fill=(20,20,20))
        ImageDraw.Draw(safe).rectangle((4,21,76,32),fill=(20,20,20))
        self.assertEqual(low_contrast_edges(safe),[])
        self.assertEqual(low_contrast_edges(Image.fromarray(noisy.astype('u1'))),[])
        items=low_contrast_runs([[]]+[low_contrast_edges(dark)]*4+[[]])
        self.assertEqual([(r['edge'],r['first_frame_index'],r['last_frame_index']) for r in items],[('left',1,4)])

    def test_palette_local_error_and_empty_box(self):
        frames=self.frames
        y,x=np.indices((16,32))
        gradient=np.stack((y*12,x*6,x+y),axis=2).astype('u1')
        for f in frames:
            f.paste(Image.fromarray(gradient),(16,16))
            f.putpixel((19,20),(246,171,45,255))
        scores=compare_palettes(frames,100,True,(19,20,20,21))
        self.assertEqual(set(scores),{'median_cut','max_coverage'})
        for item in scores.values():
            self.assertEqual(item['region']['pixels'],8)
            self.assertGreater(item['global']['pixels'],8)
        empty=compare_palettes(frames,100,True,(0,0,1,1))
        self.assertTrue(all('region' not in item for item in empty.values()))

    def test_plant_signed_expansion(self):
        aligned,report=align_body_x(self.frames[:2],[(18,20),(48,27)],canvas_width=72)
        paths=[self.root/f'pose{i}.png' for i in range(2)]
        for path,picture in zip(paths,aligned):
            picture.save(path)
        hashes=[sha_file(p) for p in paths]
        steps=report['transforms']
        self.assertLess(steps[1]['dx'],0)
        self.assertGreater(steps[0]['dx'],0)
        pivots=planted_pivots(report,(23,41))
        for item,step in zip(pivots,steps):
            x,y=item['pivot']
            self.assertAlmostEqual(x*report['output_canvas']['width']-step['dx'],23)
            self.assertAlmostEqual((1-y)*64,41)
            # Follow the same ground pixel through the copied image and normalized pivot.
            index=item['frame_index']
            foot_x=26+index
            self.assertEqual(self.frames[index].getpixel((foot_x,40)),
                             aligned[index].getpixel((foot_x+step['dx'],40)))
            self.assertAlmostEqual(foot_x+step['dx']-x*aligned[index].width,foot_x-23,delta=.5)
        self.assertEqual([sha_file(p) for p in paths],hashes)


if __name__=='__main__':
    unittest.main()
