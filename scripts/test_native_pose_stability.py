import unittest

from PIL import Image

from native_pose_stability import check_front_patch, check_local_change, check_translated_patch


class FrontPatchTests(unittest.TestCase):
    patch = [[(0, 0), (2, 0), (0, 2)], [(2, 0), (0, 2), (2, 2)]]

    def test_translation_and_compression_preserve_both_windings(self):
        moved = [[(x-3, y/2+4) for x, y in face] for face in self.patch]
        self.assertEqual(check_front_patch(self.patch, moved), (0.5, 0.5))

    def test_one_local_fold_is_detected_even_if_the_other_face_is_intact(self):
        for tip in ((0, 0), (1, 1), (float("nan"), 0), (2, float("inf"))):
            moved = [self.patch[0], [(2, 0), (0, 2), tip]]
            with self.subTest(tip=tip), self.assertRaisesRegex(ValueError, "first index 1"):
                check_front_patch(self.patch, moved)

    def test_invalid_or_partial_geometry_is_rejected(self):
        for a, b in (([], []), (self.patch, self.patch[:1]), (self.patch[0], self.patch[0]),
                     ([[(0, 1)]*3], self.patch[:1])):
            with self.assertRaises(ValueError):
                check_front_patch(a, b)


class PoseStabilityTests(unittest.TestCase):
    def setUp(self):
        self.a = Image.new("RGBA", (10, 10))
        self.a.putpixel((2, 3), (15, 60, 80, 255))
        self.b = Image.new("RGBA", self.a.size)
        self.b.putpixel((6, 2), self.a.getpixel((2, 3)))

    def test_integer_patch_survives_translation_and_unrelated_motion(self):
        self.b.putpixel((9, 8), (55, 100, 200, 255))
        check_translated_patch(self.a, self.b, (1, 2, 4, 5), (4, -1))
        self.b.putpixel((6, 2), (15, 61, 80, 255))
        with self.assertRaisesRegex(ValueError, "Rigid patch"):
            check_translated_patch(self.a, self.b, (1, 2, 4, 5), (4, -1))

    def test_padding_cannot_hide_a_missing_or_clipped_patch(self):
        for box, offset in [((0, 0, 1, 1), (0, 0)), ((1, 2, 4, 5), (-2, 0)),
                            ((1, 2, 4, 5), (4.0, -1)), ((2, 3, 2, 4), (0, 0))]:
            with self.subTest(box=box, offset=offset), self.assertRaises(ValueError):
                check_translated_patch(self.a, self.b, box, offset)

    def test_envelope_includes_erase_and_redraw(self):
        self.assertEqual(check_local_change(self.a, self.b, (2, 2, 7, 4)), (2, 2, 7, 4))
        self.assertIsNone(check_local_change(self.a, self.a, (0, 0, 10, 10)))
        with self.assertRaisesRegex(ValueError, "outside"):
            check_local_change(self.a, self.b, (6, 2, 7, 3))

    def test_unchanged_alpha_is_not_enough(self):
        b = self.a.copy()
        b.putpixel((2, 3), (15, 60, 79, 255))
        with self.assertRaisesRegex(ValueError, "outside"):
            check_local_change(self.a, b, (5, 5, 9, 9))

    def test_mismatched_inputs_rejected(self):
        for b in (self.b.convert("RGB"), self.b.crop((0, 0, 9, 10))):
            with self.assertRaises(ValueError):
                check_local_change(self.a, b, (0, 0, 6, 6))


if __name__ == "__main__":
    unittest.main()
