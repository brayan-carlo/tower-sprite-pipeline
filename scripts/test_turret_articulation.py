import math
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
import numpy as np

from turret_articulation import ArticulatedHead


def sample_rig():
    phases={phase:{"frames":3, "curves":{}} for phase in ("ready","prepare","release","reload")}
    phases["prepare"]["curves"]={"jaw.hinge":[0,35],"pin.dx":[0,.15]}
    phases["release"]["curves"]={"jaw.hinge":[35,0],"pin.dx":[.15,0]}
    return {"description":"Bisagra y pasador", "parts":[
        {"id":"jaw","pivot":[.45,.5],"axis":[1,0,0],"poly":[[.4,0],[.76,0],[.76,.5],[.4,.5]]},
        {"id":"pin","parent":"jaw","pivot":[.6,.21],"poly":[[.76,0],[.99,0],[.99,.49],[.76,.49]]}],
        "draw":["jaw","pin","core"], "socket":{"part":"pin","xy":[.9,.25]}, "phases":phases,
        "witnesses":[{"part":"jaw","xy":[.56,.15],"label":"mordaza"},
                     {"part":"pin","xy":[.9,.25],"label":"pasador"}]}


class ArticulationTests(unittest.TestCase):
    def create(self, folder, data=None):
        art=Image.new("RGBA",(100,50))
        draw=ImageDraw.Draw(art)
        draw.rectangle((6,26,84,40),fill="green")
        draw.rectangle((41,5,76,24),fill="gold")
        draw.rectangle((78,9,96,16),fill="white")
        return ArticulatedHead(art, data or sample_rig(), Path(folder),100,[.45,.5],(90,65),(200,150),.6,1)

    def test_rotated_children_retain_lengths_and_share_socket_transform(self):
        with TemporaryDirectory() as folder:
            rig=self.create(folder)
            before=rig.state("prepare",0)
            after=rig.state("prepare",2)
            np.testing.assert_allclose(before.world("core",[.3,.6]),after.world("core",[.3,.6]))
            np.testing.assert_allclose(before.world("jaw",[.45,.5]),after.world("jaw",[.45,.5]))
            for a,b in (([.78,.24],[.96,.24]),([.45,.12],[.45,.47])):
                part="pin" if a[0]>.7 else "jaw"
                self.assertAlmostEqual(math.dist(before.world(part,a),before.world(part,b)),
                                       math.dist(after.world(part,a),after.world(part,b)),places=6)
            self.assertGreater(after.world("pin",[.9,.25])[0]-before.world("pin",[.9,.25])[0],10)
            for angle in range(0,360,45):
                image, pose=rig.render(after,angle)
                x,y=pose["socket"]
                self.assertGreater(image.getpixel((round(x),round(y)))[3],100)
                self.assertEqual(pose["socket"],rig.render(rig.state("release",0),angle)[1]["socket"])

    def test_unsupported_scaling_and_attachment_cycles_are_reported(self):
        with TemporaryDirectory() as folder:
            rig=sample_rig()
            rig["phases"]["ready"]["curves"]["core.scale"]=[1,.5]
            with self.assertRaises(ValueError):
                self.create(folder,rig)
            rig=sample_rig()
            rig["parts"][0]["parent"]="pin"
            with self.assertRaises(ValueError):
                self.create(folder,rig)

    def test_normal_build_preserves_articulation_inputs_for_rebaking(self):
        from test_turret_workflow import fixture
        from turret_articulation_build import bake_articulation
        from turret_build import build_package
        from turret_workflow import load_package
        with TemporaryDirectory() as d:
            root=Path(d)
            package=root/"source"
            package.mkdir()
            spec=fixture(package)
            (package/"torreta.json").write_text(json.dumps(spec),encoding="utf-8")
            master=Image.new("RGBA",(100,50),"#a98143")
            master.save(package/"master.png")
            rig=sample_rig()
            rig["registration"]=dict(head="master.png",width=13,pivot=[.45,.5],depth=.55,thickness=1)
            desc=root/"mechanism.json"
            desc.write_text(json.dumps(rig),encoding="utf-8")
            baked=bake_articulation(package,desc,root/"baked")
            published=build_package(package/"master.png",baked/"torreta.json",root/"published")
            revised=bake_articulation(published,published/"articulacion/rig.json",root/"rebaked")
            self.assertEqual(load_package(baked).spec["views"],load_package(revised).spec["views"])
            self.assertEqual((package/"master.png").read_bytes(),(published/"master.png").read_bytes())

    def test_turning_the_whole_head_is_not_an_articulated_action(self):
        from test_turret_workflow import fixture
        from turret_articulation_build import bake_articulation
        from turret_articulation_review import review_articulation
        with TemporaryDirectory() as d:
            root = Path(d)
            package = root / "original"
            package.mkdir()
            (package / "torreta.json").write_text(json.dumps(fixture(package)), encoding="utf-8")
            Image.new("RGBA", (100, 50), "gold").save(package / "master.png")
            rig = sample_rig()
            rig["registration"] = dict(head="master.png", width=13, pivot=[.45,.5], depth=.55)
            for phase in rig["phases"].values():
                phase["curves"] = {"core.yaw": [0,15]}
            rig["witnesses"].append({"label":"extremo del conjunto","part":"core","xy":[.15,.68]})
            description = root / "rig.json"
            description.write_text(json.dumps(rig), encoding="utf-8")
            baked = bake_articulation(package, description, root / "baked")
            review = review_articulation(baked, .4)
            self.assertFalse(review["passed"])
            self.assertEqual(review["visible_articulated_parts"], [])

    def test_anchor_fill_stays_under_an_opaque_nearer_surface(self):
        with TemporaryDirectory() as folder:
            rig=sample_rig()
            custom=Image.new("RGBA",(100,50))
            ImageDraw.Draw(custom).rectangle((45,25,69,39),fill="red")
            custom.save(Path(folder)/"overlay.png")
            rig["parts"].append({"id":"plate","texture":"overlay.png","pivot":[.5,.5]})
            rig["draw"].insert(0,"plate")
            rig["phases"]["prepare"]["curves"]["plate.lift"]=[0,.04]
            head=self.create(folder,rig)
            state=head.state("prepare",2)
            pic,_=head.render(state,0)
            x,y=head.screen_point(state,"plate",[.55,.70],0)
            r,g,b,a=pic.getpixel((round(x),round(y)))
            self.assertGreater(a,200)
            self.assertGreater(r,g+90)


if __name__=="__main__":
    unittest.main()
