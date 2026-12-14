"""Pixel-reader compatibility without modifying the installed Pillow classes."""
import unittest

from PIL import Image


class PixelReaderTests(unittest.TestCase):
    def test_rgba_and_single_channel_pixels_preserve_order_and_hidden_color(self):
        from pillow_compat import image_pixels
        values = [(17, 30, 55, 0), (0, 4, 2, 128), (1, 3, 5, 255), (9, 8, 7, 1)]
        image = Image.new("RGBA", (2, 2))
        image.putdata(values)
        before = image.tobytes()
        self.assertEqual(list(image_pixels(image)), values)
        self.assertEqual(bytes(image_pixels(image.getchannel("A"))), bytes([0, 128, 255, 1]))
        self.assertEqual(image.tobytes(), before)

    def test_older_reader_is_used_only_when_new_method_is_absent(self):
        from pillow_compat import image_pixels
        class Older:
            def getdata(self):
                return (17, 29)

        class Newer(Older):
            def get_flattened_data(self):
                return (3, 4)

        self.assertEqual(tuple(image_pixels(Older())), (17, 29))
        self.assertEqual(tuple(image_pixels(Newer())), (3, 4))
