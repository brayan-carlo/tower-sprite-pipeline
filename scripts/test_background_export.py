"""Tests of local scene recomposition and the decoded GIF deliverables."""

import json
from itertools import repeat
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageSequence

import background_export
from sheet_video import resolve_ffmpeg, VideoError


class BackgroundExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ffmpeg = resolve_ffmpeg()
        except VideoError as exc:
            raise unittest.SkipTest(f"FFmpeg unavailable: {exc}") from exc

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.scene = {"width": 13, "height": 7, "frames": 3, "frame_ms": 120, "layers": []}
        self.save_image("fondo.png", Image.new("RGB", (13, 7), (30, 40, 50)))

    def save_image(self, name, image):
        destination = self.root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination)

    def export(self):
        (self.root / "escena.json").write_text(json.dumps(self.scene), encoding="utf-8")
        return background_export.export_gifs(self.root, ffmpeg_exe=self.ffmpeg)

    def decode(self, path):
        with Image.open(path) as image:
            self.assertEqual(image.info.get("loop"), 0)
            self.assertEqual(image.size, (13, 7))
            frames = [(frame.convert("RGB"), frame.info["duration"]) for frame in ImageSequence.Iterator(image)]
        self.assertEqual([duration for _, duration in frames], [120, 120, 120])
        return [frame for frame, _ in frames]

    def test_layer_order_alpha_and_invisible_frames_survive_gif_encoding(self):
        self.scene["fauna_variant"] = "cuervos"
        rain = Image.new("RGBA", (2, 1), (10, 0, 200, 255))
        bird = Image.new("RGBA", (2, 1), (200, 180, 20, 128))
        bird.putpixel((1, 0), (200, 180, 20, 0))
        self.save_image("layers/rain.png", rain)
        self.save_image("layers/bird.png", bird)
        self.scene["layers"] = [
            {"id": "bird", "kind": "fauna", "order": 20, "frames": [
                {"file": "layers/bird.png", "x": 2, "y": 1}, None,
                {"file": "layers/bird.png", "x": -1, "y": -1},
            ]},
            {"id": "rain", "kind": "rain", "order": 10, "frames": [
                {"file": "layers/rain.png", "x": 2, "y": 1},
                {"file": "layers/rain.png", "x": 3, "y": 1}, None,
            ]},
        ]
        paths = self.export()
        self.assertEqual(set(paths), {"ambiente", "ambiente_con_fauna"})
        self.assertEqual(paths["ambiente_con_fauna"].name, "ambiente-con-cuervos.gif")
        plain, with_birds = [self.decode(path) for path in paths.values()]
        self.assertEqual(plain[0].getpixel((2, 1)), (10, 0, 200))
        self.assertEqual(with_birds[0].getpixel((2, 1)), (105, 90, 110))
        self.assertEqual(with_birds[0].getpixel((3, 1)), (10, 0, 200))
        self.assertEqual(plain[1].tobytes(), with_birds[1].tobytes())
        self.assertEqual(plain[2].tobytes(), with_birds[2].tobytes())

    def test_shared_global_palette_keeps_quantized_pixels_identical(self):
        # Give the palette generator over 256 colors between the two streams.
        for index in range(6):
            pixels = [(j * 17 % 256, (j + index * 91) % 256, (13 * j + index * 37) % 256)
                      for j in range(65)]
            patch = Image.new("RGB", (13, 5))
            patch.putdata(pixels)
            self.save_image(f"{index}.png", patch.convert("RGBA"))
        self.scene["layers"] = [
            {"id": "weather", "kind": "weather", "order": 0, "frames": [
                {"file": f"{index}.png", "x": 0, "y": 0} for index in range(3)
            ]},
            {"id": "crow", "kind": "fauna", "order": 1, "frames": [
                {"file": f"{index}.png", "x": 1, "y": 1} for index in range(3, 6)
            ]},
        ]
        paths = self.export()
        self.assertEqual(paths["ambiente_con_fauna"].name, "ambiente-con-fauna.gif")
        payloads = [path.read_bytes() for path in paths.values()]
        for payload in payloads:
            self.assertTrue(payload[10] & 0x80)
        self.assertEqual(payloads[0][13:781], payloads[1][13:781])
        plain, with_birds = [self.decode(path) for path in paths.values()]
        for environment, fauna in zip(plain, with_birds):
            self.assertEqual(environment.crop((0, 0, 13, 1)).tobytes(), fauna.crop((0, 0, 13, 1)).tobytes())
            self.assertEqual(environment.crop((0, 1, 1, 7)).tobytes(), fauna.crop((0, 1, 1, 7)).tobytes())
            self.assertEqual(environment.crop((0, 6, 13, 7)).tobytes(), fauna.crop((0, 6, 13, 7)).tobytes())
        self.assertEqual(payloads, [path.read_bytes() for path in self.export().values()])

    def test_static_scene_exports_only_ambient_gif_with_full_timing(self):
        self.assertEqual(list(self.export()), ["ambiente"])
        frames = self.decode(self.root / "ambiente.gif")
        self.assertTrue(all(frame.getpixel((0, 0)) == (30, 40, 50) for frame in frames))
        self.assertFalse((self.root / "ambiente-con-cuervos.gif").exists())

    def test_safe_fauna_slug_can_name_any_species(self):
        self.scene["layers"] = [{"id": "birds", "kind": "fauna", "order": 0, "frames": [None] * 3}]
        self.scene["fauna_variant"] = "aves-nocturnas_2"
        self.assertEqual(self.export()["ambiente_con_fauna"].name, "ambiente-con-aves-nocturnas_2.gif")
        self.scene["fauna_variant"] = "../fuera"
        with self.assertRaisesRegex(ValueError, "Invalid fauna variant"):
            self.export()

    def test_transparent_source_uses_black_gif_matte_and_preserves_original(self):
        master = Image.new("RGBA", (13, 7), (200, 100, 50, 128))
        master.putpixel((2, 0), (199, 202, 46, 0))
        self.save_image("fondo.png", master)
        source = self.root / "fondo.png"
        original = source.read_bytes()
        self.scene.update(frames=1, frame_ms=170)
        paths = self.export()
        self.assertEqual(source.read_bytes(), original)
        with Image.open(paths["ambiente"]) as result:
            self.assertEqual(result.n_frames, 1)
            self.assertEqual(result.info["duration"], 170)
            rgba = result.convert("RGBA")
            self.assertEqual(rgba.getpixel((1, 0)), (100, 50, 25, 255))
            self.assertEqual(rgba.getpixel((2, 0)), (0, 0, 0, 255))

    def test_source_atop_layers_preserve_destination_alpha_at_clipped_positions(self):
        master = Image.new("RGBA", (13, 7), (0, 0, 0, 0))
        master.putpixel((0, 0), (200, 100, 50, 128))
        self.save_image("fondo.png", master)
        self.save_image("wind.png", Image.new("RGBA", (3, 1), (100, 200, 50, 128)))
        self.scene["frames"] = 1
        self.scene["layers"] = [
            {"id": "top", "kind": "wind", "order": 0, "blend": "source-atop", "frames": [
                {"file": "wind.png", "x": -1, "y": 0}
            ]},
            {"id": "over", "kind": "wind", "order": 1, "frames": [
                {"file": "wind.png", "x": 2, "y": 0}
            ]},
        ]
        with Image.open(self.export()["ambiente"]) as result:
            frame = result.convert("RGB")
        self.assertEqual(frame.getpixel((0, 0)), (75, 75, 25))
        self.assertEqual(frame.getpixel((1, 0)), (0, 0, 0))
        self.assertEqual(frame.getpixel((2, 0)), (50, 100, 25))

    def test_decoded_ambient_temporal_drift_blocks_publication(self):
        real_stream = background_export._stream_ffmpeg

        def corrupt_one_frame(executable, input_options, output_options, frames):
            real_stream(executable, input_options, output_options, frames)
            target = Path(output_options[-1])
            if target.name == "ambiente.gif":
                with Image.open(target) as result:
                    decoded = [frame.convert("RGB") for frame in ImageSequence.Iterator(result)]
                decoded[1].putpixel((4, 3), (175, 240, 50))
                decoded[0].save(target, save_all=True, append_images=decoded[1:], duration=120, loop=0)

        with patch.object(background_export, "_stream_ffmpeg", side_effect=corrupt_one_frame):
            with self.assertRaisesRegex(RuntimeError, "outside the visible source changes"):
                self.export()
        self.assertFalse((self.root / "ambiente.gif").exists())
        self.assertFalse(list(self.root.glob(".gif-*")))

    def test_static_encoded_gif_cannot_replace_moving_ambient_frames(self):
        self.save_image("wind.png", Image.new("RGBA", (2, 1), (150, 215, 100, 255)))
        self.scene["layers"] = [{"id": "wind", "kind": "wind", "order": 0, "frames": [
            {"file": "wind.png", "x": x, "y": 1} for x in (1, 3, 5)
        ]}]
        real_stream = background_export._stream_ffmpeg

        def freeze_ambient(executable, input_options, output_options, frames):
            if Path(output_options[-1]).name == "ambiente.gif":
                frames = repeat(next(frames), self.scene["frames"])
            real_stream(executable, input_options, output_options, frames)

        with patch.object(background_export, "_stream_ffmpeg", side_effect=freeze_ambient):
            with self.assertRaisesRegex(RuntimeError, "lost source motion"):
                self.export()
        self.assertFalse((self.root / "ambiente.gif").exists())

    def test_animated_fauna_gif_must_show_its_visible_fauna(self):
        self.save_image("wind.png", Image.new("RGBA", (2, 1), (150, 215, 100, 255)))
        self.save_image("crow.png", Image.new("RGBA", (2, 1), (180, 20, 10, 255)))
        self.scene["layers"] = [
            {"id": "wind", "kind": "wind", "order": 0, "frames": [
                {"file": "wind.png", "x": x, "y": 1} for x in (1, 3, 5)
            ]},
            {"id": "bird", "kind": "fauna", "order": 1, "frames": [
                {"file": "crow.png", "x": x, "y": 4} for x in (8, 7, 6)
            ]},
        ]
        real_stream = background_export._stream_ffmpeg
        ambient_frames = []

        def substitute_ambient(executable, input_options, output_options, frames):
            target = Path(output_options[-1]).name
            if target == "ambiente.gif":
                ambient_frames.extend(frames)
                frames = iter(ambient_frames)
            elif target == "ambiente-con-fauna.gif":
                frames = iter(ambient_frames)
            real_stream(executable, input_options, output_options, frames)

        with patch.object(background_export, "_stream_ffmpeg", side_effect=substitute_ambient):
            with self.assertRaisesRegex(RuntimeError, "lost visible fauna"):
                self.export()
        self.assertFalse((self.root / "ambiente.gif").exists())
        self.assertFalse((self.root / "ambiente-con-fauna.gif").exists())


if __name__ == "__main__":
    unittest.main()
