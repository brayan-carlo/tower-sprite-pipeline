import math
import unittest

from PIL import Image, ImageDraw

from turret_planar import register_head


class PlanarTrackingTests(unittest.TestCase):
    def test_eight_sockets_follow_screen_sectors_and_the_same_art(self):
        art = Image.new("RGBA", (84, 32))
        ImageDraw.Draw(art).ellipse((71, 12, 79, 20), fill="white")
        mount, center, socket = (86, 75), (28, 16), (75, 16)
        for angle in range(0, 360, 45):
            with self.subTest(angle=angle):
                view = register_head(center, mount, angle, 1, .54)
                for projected, fixed in zip(view.point(center), mount):
                    self.assertAlmostEqual(projected, fixed)
                x, y = view.point(socket)
                measured = math.degrees(math.atan2(y-mount[1], x-mount[0]))
                self.assertAlmostEqual(math.remainder(measured-angle, 360), 0)
                frame = view.paint(art, (180, 150), thickness=2)
                self.assertGreater(frame.getpixel((round(x),round(y)))[3], 180)

    def test_foreshortening_recoil_and_raise(self):
        for angle, expected in [(0, (122, 87)), (90, (90, 103)), (270, (90, 71))]:
            view = register_head((10, 10), (90, 90), angle, 2, .5,
                                 travel=-4, lift=3, length=.9, span=.75)
            for got, want in zip(view.point((30, 10)), expected):
                self.assertAlmostEqual(got, want)

    def test_invalid_projection(self):
        for depth in (0, -1, 1.5, math.nan):
            with self.assertRaises(ValueError):
                register_head((0,0), (4,4), 45, 1, depth)


if __name__ == "__main__":
    unittest.main()
