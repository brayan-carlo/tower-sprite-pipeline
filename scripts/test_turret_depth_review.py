import unittest

from PIL import Image, ImageDraw

from turret_combat import DIRECTIONS, PHASES
from turret_workflow import Package
from turret_depth_review import review_occlusion


def fixture(plane="back",moving=True):
    size=(24,28)
    def blank():
        return Image.new("RGBA",size)
    images={"base":blank(),"front":blank(),"head":blank(),"ammo":blank()}
    ImageDraw.Draw(images["front"]).rectangle((10,5,13,24),fill="#347773")
    frames=[]
    for i,x in enumerate((6,9,13) if moving else (3,3,3)):
        key=str(i)
        frames.append(key)
        images[key]=blank()
        ImageDraw.Draw(images[key]).rectangle((x,10,x+5,17),fill="#c99338")
    spec=dict(size=list(size),base="base",front="front",initial_direction="e",id="campana",
              timing_ms={k:80 for k in PHASES},projectile={"file":"ammo","pivot":[0,0],"rotates":False},
              views={d:{k:[{"file":"head","loaded":False,"socket":[10,10]}] for k in PHASES} for d in DIRECTIONS},
              ambient=[dict(id="campana",plane=plane,frame_ms=40,frames=frames)],
              occlusion_review=[dict(id="montante",track="campana",box=[10,8,14,20])])
    return Package(spec,images)


class DepthTests(unittest.TestCase):
    def test_material_crosses_behind_and_emerges_in_the_window(self):
        result=review_occlusion(fixture())
        self.assertTrue(result["passed"],result)
        observation=result["observations"][0]
        self.assertGreater(observation["crossed_pixels"],0)
        self.assertEqual(observation["painted_over"],0)
        self.assertGreater(observation["visible_in_opening"],0)

    def test_front_order_and_non_crossing_cannot_pass(self):
        wrong=review_occlusion(fixture("front"))
        self.assertFalse(wrong["passed"])
        self.assertGreater(wrong["observations"][0]["painted_over"],0)
        self.assertFalse(review_occlusion(fixture(moving=False))["passed"])

    def test_exterior_head_covers_the_post_that_hides_the_interior_bell(self):
        package = fixture()
        spec = package.spec
        post = dict(id="arco", plane="back", frame_ms=40, frames=[spec.pop("front")])
        spec["ambient"].append(post)
        spec["occlusion_review"][0]["occluder_track"] = "arco"
        package.images["south"] = Image.new("RGBA", tuple(spec["size"]))
        ImageDraw.Draw(package.images["south"]).rectangle((9,8,14,15), fill="#f090b5")
        spec["views"]["s"]["reload"][0]["file"] = "south"
        spec["occlusion_review"].append(dict(
            id="equipo-sobre-arco", track="arco", occluder="mechanism", box=[9,8,15,16],
            poses=[{"direction":"s","phase":"reload","frame":1},{"direction":"e","phase":"ready","frame":1}]))
        self.assertTrue(review_occlusion(package)["passed"])
        post["plane"] = "front"
        rows = review_occlusion(package)["observations"]
        self.assertTrue(rows[0]["passed"])
        self.assertFalse(rows[1]["passed"])
        self.assertGreater(rows[1]["painted_over"], 0)
