"""Offline checks for static installations, maps, turret art and game handoff."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image, ImageDraw
from compare_installation import classify
from map_footprint import footprint
from sheet_workflow_state import sha_file
from turret_detail_review import check_support,inspect_poses,review_details
from turret_planar import register_head
from turret_combat import CombatClock
from test_turret_workflow import fixture


class ReviewControls(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_classify(self):
        self.assertEqual(classify(b'hi\n',b'hi\r\n'),'line_endings')
        self.assertEqual(classify(b'hi\n',b'hi \n'),'changed')
        self.assertEqual(classify(b'\x89PNG\r\n',b'\x89PNG\n'),'changed')

    def test_mask_and_axis(self):
        road=Image.new('L',(64,64))
        ImageDraw.Draw(road).rectangle((20,0,26,63),255)
        building=Image.new('RGBA',(10,8),'red')
        building.putpixel((9,1),(0,0,0,128))
        hit=footprint(road,building,(18,30),(5,4))
        self.assertEqual(hit['overlap'],23)
        self.assertFalse(hit['passed'])
        clear=footprint(road,building,(15,30),(5,4),path=[[23,0],[23,30],[23,63]],radius=10)
        self.assertTrue(clear['passed'])
        self.assertAlmostEqual(clear['axis_distance'],8)
        self.assertAlmostEqual(clear['covered_length'],12)

    def test_real_rebuild_from_portable_zip(self):
        from background_scene import build
        source,recipe=self.root/'base.png',self.root/'recipe.json'
        image=Image.new('RGB',(96,64),'#887466')
        ImageDraw.Draw(image).rectangle((22,12,64,34),fill='#7a2420')
        image.save(source)
        recipe.write_text(json.dumps(dict(layers=[dict(kind='wind',id='flag',mask=[[23,12],[64,13],[64,34],[23,34]],
            anchor=[23,24],bend_from=[63,22],sway_px=3,clean_offset=[0,24],feather_px=0)])))
        expected=build(source,recipe,self.root/'expected',frames=6,approved=True)
        scripts=Path(__file__).resolve().parent
        archive=self.root/'package.zip'
        nested=Path('herramientas/tower-sprite-pipeline/scripts')
        with ZipFile(archive,'w',compression=ZIP_DEFLATED) as out:
            for path in scripts.glob('*.py'):
                if not path.name.startswith('test_'):
                    out.write(path,nested/path.name)
            for path in (source,recipe):
                out.write(path,path.name)
        package=self.root/'extract'
        with ZipFile(archive) as z:
            z.extractall(package)
        env=dict(os.environ)
        env.pop('PYTHONPATH',None)
        proc=subprocess.run([sys.executable,'-B',str(nested/'background_scene.py'),source.name,recipe.name,
                             'rebuilt','--frames','6','--approved'],cwd=package,env=env,capture_output=True,timeout=45)
        self.assertEqual(proc.returncode,0,proc.stderr[-550:])
        def files(folder):
            return {p.relative_to(folder):sha_file(p) for p in folder.rglob('*') if p.is_file()}
        self.assertTrue(files(expected))
        self.assertEqual(files(expected),files(package/'rebuilt'))
        command=proc.args.copy()
        blocked=nested/'blocked'
        command[5]=str(blocked)
        refused=subprocess.run(command,cwd=package,env=env,capture_output=True,timeout=45)
        self.assertNotEqual(refused.returncode,0)
        self.assertIn(b'outside the installed skill',refused.stderr)
        self.assertFalse((package/blocked).exists())

    def test_two_supports_and_correct_occlusion(self):
        boot=dict(visible_on_floor=True)
        hidden=dict(behind_wall=True,front_above_leg=True,contour='parapet')
        for pair,valid in [([boot,boot],True),([hidden,hidden],True),([boot,{}],False),([{},{}],False)]:
            self.assertEqual(check_support(pair,(10,20),(16,27),(6,7),.4)['passed'],valid)
        self.assertFalse(check_support([boot,boot],(10,20),(16,27),(0,7),.4)['passed'])

    def test_crank_error_is_local_and_hidden_tip_is_not_scored(self):
        master=Image.new('RGBA',(64,64))
        draw=ImageDraw.Draw(master)
        draw.line((10,32,54,32),fill='#aa7033',width=7)
        draw.line((32,10,32,54),fill='#aa7033',width=7)
        view=register_head((32,32),(32,32),9,1,1)
        live=view.paint(master,master.size)
        wrong=live.copy()
        vis=Image.new('L',live.size,255)
        x,y=view.point((32,54))
        ImageDraw.Draw(wrong).ellipse((x-5,y-5,x+5,y+5),fill='blue')
        x,y=view.point((32,10))
        ImageDraw.Draw(vis).rectangle((x-6,y-6,x+6,y+6),0)
        points={'grip1':[22,32,3],'grip2':[42,32,3],'top':[32,10,3],'right':[54,32,3],
                'left':[10,32,3],'bottom':[32,54,3]}
        cfg=dict(master='master',matrix=list(vars(view).values()),points=points,tolerance=1,visible='mask')
        images={'master':master,'ok':live,'bad':wrong,'mask':vis}
        result=inspect_poses([dict(pose=12,layer='ok',rigid=cfg),dict(pose=13,layer='bad',rigid=cfg)],images.get)
        self.assertEqual(result['failures'],['13 / bottom'])
        self.assertEqual(result['observations'][0]['rigid'][2]['status'],'occluded')

    def test_overlap_and_unloaded_fiber(self):
        clamp=Image.new('RGBA',(18,18))
        art=ImageDraw.Draw(clamp)
        art.rectangle((3,2,8,15),'gray')
        arm=Image.new('RGBA',(18,18))
        ImageDraw.Draw(arm).rectangle((9,3,15,14),'gray')
        arm.putpixel((9,7),(0,0,0,0))
        arm.putpixel((11,5),(200,81,38,255))
        arm.putpixel((12,5),(150,81,233,255))
        for name,layer in [('clamp',clamp),('arm',arm)]:
            layer.save(self.root/(name+'.png'))
        item=dict(layer='arm.png',overlap=dict(box=[8,4,11,11],layers=['clamp.png'],min_alpha=250),
                  glove=dict(box=[10,3,14,11],r_gt=145,r_minus_b_gt=49,a_gt=128))
        path=self.root/'review.json'
        path.write_text(json.dumps(dict(poses=[dict(item,pose=4,loaded=True),dict(item,pose=12,loaded=False)])))
        r=review_details(path,self.root/'zooms')
        self.assertEqual((r['first_gap'],r['warnings']),(4,['12 / glove']))
        self.assertEqual(r['observations'][1]['fiber_samples'],1)
        self.assertTrue(Path(r['observations'][1]['crop']).is_file())
        arm.putpixel((9,7),(110,110,110,255))
        arm.putpixel((11,5),(110,110,110,255))
        arm.save(self.root/'arm.png')
        clean=review_details(path)
        self.assertTrue(clean['passed'])
        self.assertFalse(clean['warnings'])

    def test_turn_during_prepare_pause_and_single_release(self):
        spec=fixture(self.root)
        spec['initial_direction']='e'
        for moving in (True,False):
            clock=CombatClock(spec)
            def target(t):
                return (100,17) if not moving or t<200 else (80,-51)
            clock.advance(190,target)
            self.assertEqual(clock.phase,'prepare')
            clock.advance(240,target)
            self.assertEqual((clock.elapsed,clock.direction),(100,'ne' if moving else 'e'))
            for i in range(5):
                clock.advance(240,target)
            self.assertFalse(clock.shots)
            clock.advance(320,target)
            event,=[e for e in clock.events if e['event']=='shot']
            self.assertEqual((event['time_ms'],event['direction'],event['origin']),
                             (290,'ne' if moving else 'e',[19 if moving else 12,10]))


if __name__=='__main__':
    unittest.main()
