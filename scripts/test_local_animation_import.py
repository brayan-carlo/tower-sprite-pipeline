import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from local_animation_import import AnimationImportError, ingest_gif, main, prepare, render
from sheet_workflow_state import sha_file


class LocalAnimationImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw = self.root / "input.gif"
        self.frames = []
        for x, y in ((8, 9), (11, 7), (9, 10)):
            frame = Image.new("RGBA", (40, 40), (110, 110, 110, 255))
            ImageDraw.Draw(frame).rectangle((x, y, x + 13, y + 16), fill=(60, 35, 19, 255))
            self.frames.append(frame)

    def save(self, durations=(70, 120, 110)):
        self.frames[0].save(self.raw, save_all=True, append_images=self.frames[1:],
                            duration=list(durations), loop=0, disposal=2)

    def test_ingest_preserves_bytes_and_native_delays(self):
        self.save()
        report = ingest_gif(self.raw, self.root / "intake")
        self.assertEqual(report["durations_ms"], [70, 120, 110])
        self.assertEqual(report["gif_loop"], 0)
        self.assertEqual(Path(report["raw_path"]).read_bytes(), self.raw.read_bytes())
        self.assertEqual(len(set(report["visible_frame_sha256"])), 3)
        self.assertEqual(ingest_gif(self.raw, self.root / "intake"), report)

    def test_refuses_static_and_png_disguised_as_gif(self):
        for kind in ("GIF", "PNG"):
            self.frames[0].save(self.raw, format=kind)
            with self.assertRaises(AnimationImportError):
                ingest_gif(self.raw, self.root / "intake")
            self.assertFalse((self.root / "intake").exists())

    def test_incomplete_blocks_after_two_frames_do_not_shorten_the_timeline(self):
        self.save()
        raw = self.raw.read_bytes()
        gce = raw.rindex(b"\x21\xf9\x04")
        descriptor = gce + 8
        self.assertEqual(raw[descriptor], 0x2C)
        self.assertTrue(raw[descriptor + 9] & 128)
        damaged = {
            "extension": raw[:gce+3], "pending": raw[:descriptor],
            "premature-trailer": raw[:descriptor] + b";",
            "descriptor": raw[:descriptor+4], "palette": raw[:descriptor+12],
            "pixels": raw[:-12], "terminator": raw[:-2]+b";", "trailer": raw[:-1],
            "comment": raw[:gce] + b"\x21\xfe\x07cut;",
            "control-length": raw[:gce+2] + b"\x03" + raw[gce+3:],
        }
        for label, payload in damaged.items():
            with self.subTest(label=label):
                self.raw.write_bytes(payload)
                with self.assertRaisesRegex(AnimationImportError, "GIF_DECODE_FAILED"):
                    ingest_gif(self.raw, self.root/label)
                self.assertFalse((self.root/label).exists())
        # A comment, including a semicolon and an image separator in its data,
        # may occur between a control block and the corresponding image.
        self.raw.write_bytes(raw[:descriptor] + b"\x21\xfe\x03a;,\x01b\x00" + raw[descriptor:])
        result = ingest_gif(self.raw, self.root/"intact")
        self.assertEqual(result["durations_ms"], [70, 120, 110])

    def _prepare_cli(self, intake, output):
        args = ["local_animation_import.py", "prepare", str(intake), str(output), "--frames", "3"]
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()) as stdout:
            main()
            return json.loads(stdout.getvalue())

    def test_preparation_compares_every_gif_timing_field_and_frame_to_original(self):
        self.save()
        raw = ingest_gif(self.raw, self.root/"intake")
        for index, change in enumerate((
                {"durations_ms": [200, 200, 200]}, {"durations_ms": [120, 70, 110]},
                {"duration_ms": 600}, {"gif_loop": None}, {"gif_loop": False},
                {"canvas": [40, 41]}, {"raw_sha256": "0"*64},
                {"visible_frame_sha256": raw["visible_frame_sha256"][::-1]},
                {"frame_paths": raw["frame_paths"][::-1], "frame_sha256": raw["frame_sha256"][::-1]})):
            with self.subTest(change=list(change)):
                altered = self.root/f"edited-{index}.json"
                altered.write_text(json.dumps({**raw, **change}))
                output = self.root/f"stage-{index}"
                with contextlib.redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit):
                    self._prepare_cli(altered, output)
                self.assertIn("EVIDENCE_CHANGED", stderr.getvalue())
                self.assertFalse(output.exists())
        with self.assertRaisesRegex(AnimationImportError, "EVIDENCE_CHANGED"):
            prepare(raw["frame_paths"], self.root/"direct", count=3, durations=[200]*3)
        Path(raw["frame_paths"][2]).write_bytes(b"changed even though it would not be sampled")
        with self.assertRaisesRegex(AnimationImportError, "EVIDENCE_CHANGED"):
            prepare(raw["frame_paths"], self.root/"subset", count=2, durations=raw["durations_ms"])

    def test_video_without_delays_retains_existing_preparation(self):
        self.save()
        raw = ingest_gif(self.raw, self.root/"intake")
        selection = self.root/"video-poses.json"
        selection.write_text(json.dumps({"frame_paths": raw["frame_paths"],
                                         "selection": {"frame_sha256": raw["frame_sha256"]}}))
        result = self._prepare_cli(selection, self.root/"video-stage")
        self.assertIsNone(result["native_gif_duration_ms"])
        self.assertEqual(result["schema"], "local_comparison_prepared_v1")

    def test_render_rechecks_bound_intake_and_archived_gif_even_with_new_settings_hash(self):
        self.save()
        raw = ingest_gif(self.raw, self.root/"intake")
        intake = self.root/"intake/intake.json"
        stage = self.root/"stage"
        report = self._prepare_cli(intake, stage)
        prepared = stage/"prepared.json"
        source = self.root/"original.png"
        self.frames[0].save(source)
        settings = dict(source_sha256=sha_file(source), prepared_sha256=sha_file(prepared),
                        canvas=[64,64], frame_ms=200, loop=True, pixel_art=True,
                        anchor_name="block center", scale_anchor_name="block top",
                        source_scale_points=[[8,9],[21,9]], frame_scale_points=[[8,9],[21,9]],
                        body_anchors=[[14,15],[17,13],[15,16]])
        with self.assertRaisesRegex(AnimationImportError, "WOULD_SLOW_NATIVE_GIF"):
            render(source, prepared, settings, self.root/"slow")
        altered = dict(report, native_gif_duration_ms=600)
        for file, payload in ((prepared, json.dumps(altered).encode()),
                              (intake, json.dumps(dict(raw, durations_ms=[120,70,110])).encode()),
                              (Path(raw["raw_path"]), self.raw.read_bytes()[:-1])):
            with self.subTest(file=file.name):
                before = file.read_bytes()
                try:
                    file.write_bytes(payload)
                    settings.update(prepared_sha256=sha_file(prepared))
                    with self.assertRaisesRegex(AnimationImportError, "EVIDENCE_CHANGED"):
                        render(source, prepared, settings, self.root/"changed")
                    self.assertFalse((self.root/"changed").exists())
                finally:
                    file.write_bytes(before)
        settings.update(prepared_sha256=sha_file(prepared), frame_ms=100)
        result = render(source, prepared, settings, self.root/"ok")
        self.assertEqual(result["gif_evidence"]["raw_sha256"], raw["raw_sha256"])
        self.assertEqual(result["gif_evidence"]["intake_sha256"], sha_file(intake))
        self.assertEqual(result["gif_evidence"]["durations_ms"], [70, 120, 110])
        legacy = {key:value for key,value in report.items() if key != "gif_evidence"}
        legacy["schema"] = "local_comparison_prepared_v1"
        prepared.write_text(json.dumps(legacy))
        settings.update(prepared_sha256=sha_file(prepared))
        with self.assertRaisesRegex(AnimationImportError, "GIF_INTAKE_REQUIRED"):
            render(source, prepared, settings, self.root/"missing")
        settings.update(intake_path=str(intake))
        self.assertEqual(render(source, prepared, settings, self.root/"legacy")["game_duration_ms"], 300)

    def test_shared_processing_preserves_y_and_never_synthesizes_poses(self):
        self.save()
        raw = ingest_gif(self.raw, self.root / "intake")
        stage = self.root / "stage"
        with self.assertRaisesRegex(AnimationImportError, "INSUFFICIENT_DISTINCT_POSES"):
            prepare(raw["frame_paths"], stage, count=4, durations=raw["durations_ms"])
        report = prepare(raw["frame_paths"], stage, count=3, durations=raw["durations_ms"])
        self.assertEqual(report["ordinals"], [1, 2, 3])
        self.assertEqual(report["background"], ["flat_gray"] * 3)
        source = self.root / "source.png"
        self.frames[0].save(source)
        settings = {
            "source_sha256": sha_file(source), "prepared_sha256": sha_file(stage / "prepared.json"),
            "canvas": [64, 64], "frame_ms": 100, "loop": True, "pixel_art": True,
            "anchor_name": "test block center", "scale_anchor_name": "test block top edge",
            "source_scale_points": [[8, 9], [21, 9]],
            "frame_scale_points": [[8, 9], [21, 9]],
            "body_anchors": [[14, 15], [17, 13], [15, 16]],
        }
        result = render(source, stage / "prepared.json", settings, self.root / "processed")
        self.assertFalse(result["delivery_allowed"])
        self.assertEqual(result["preview"]["durations_ms"], [100] * 3)
        anchors = result["alignment"]["anchors_after"]
        self.assertEqual(len({point[0] for point in anchors}), 1)
        self.assertEqual([p[1] - anchors[0][1] for p in anchors], [0, -2, 1])
        settings["frame_ms"] = 110
        with self.assertRaisesRegex(AnimationImportError, "WOULD_SLOW_NATIVE_GIF"):
            render(source, stage / "prepared.json", settings, self.root / "too-slow")
        Path(report["frame_paths"][0]).write_bytes(b"changed")
        settings["frame_ms"] = 100
        with self.assertRaisesRegex(AnimationImportError, "EVIDENCE_CHANGED"):
            render(source, stage / "prepared.json", settings, self.root / "changed")
