"""No external calls. Exercise Manus v2 boundaries and real v3 review, alignment and export."""
import base64
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import generic_sprite_workflow as workflow
import manus_api as api
from manus_video import _interior_alpha
from manus_api import _request as api_request
from sheet_workflow_state import WorkflowError
import test_sheet_video as fixtures
import test_sheet_review as visual_tests
from test_sprite_alignment_workflow import aligned


def report_for(result):
    raw = result["raw_review"]
    frames = raw["frame_indices"]
    transitions = [dict(frames=pair, identity="Same central red block on the two frames.",
                         phase="Colored markers progress to the next stride position.",
                         support="Lower blue and amber markers track below the red block.",
                         camera="The fixed upper edge and width agree on both poses.")
                   for pair in raw["continuity"]["pairs"]]
    return dict(target_sha256=raw["target_sha256"], decision="pass",
                checks={k: dict(status="pass", frames=frames, notes="The red block and lower bars remain visible.")
                        for k in raw["checks"]},
                phases=dict(zip(raw["phases"], frames[::2])),
                anchors={k: "Fixed sides of the test rectangle." for k in raw["scale_anchors"]},
                transitions=transitions)


class InteriorAlphaTests(unittest.TestCase):
    def setUp(self):
        self.pose = Image.new("RGBA", (8, 8), (30, 30, 30, 255))
        self.pose.paste((110, 110, 110, 255), (2, 3, 4, 5))
        self.pose.putpixel((4, 5), (110, 110, 110, 255))  # Diagonal highlight
        self.pose.putpixel((0, 1), (110, 110, 110, 255))
        self.mark = dict(seed=[2, 3], bounds=[2, 3, 4, 5], pixels=4, notes="Gap inside chain.")

    def test_only_reviewed_hole_loses_alpha(self):
        result = _interior_alpha(self.pose, [self.mark])
        expected = self.pose.copy()
        expected.paste((110, 110, 110, 0), (2, 3, 4, 5))
        self.assertEqual(result.tobytes(), expected.tobytes())
        self.assertEqual(self.pose.getchannel("A").getextrema(), (255, 255))

    def test_refuses_invalid_marks_without_touching_input(self):
        for change in (dict(pixels=3), dict(pixels=5), dict(seed=[-1, 3]), dict(notes=" "),
                       dict(seed=[True, 3]), dict(bounds=[2, 3, 5, 5]), dict(seed=[6, 6]),
                       dict(seed=[0, 1], pixels=1, bounds=[0, 1, 1, 2])):
            with self.subTest(change=change), self.assertRaisesRegex(WorkflowError, "MANUS_INTERIOR_REVIEW_INVALID"):
                _interior_alpha(self.pose, [self.mark | change])
        with self.assertRaises(WorkflowError):
            _interior_alpha(self.pose, [self.mark, self.mark])
        self.assertEqual(self.pose.getchannel("A").getextrema(), (255, 255))


class ManusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "original.png"
        Image.new("RGB", (128, 128), (180, 60, 70)).save(self.source)
        self.opts = dict(source=str(self.source), workspace_root=str(self.root / "runs"),
                         subject=dict(anatomy="quadruped", equipment="No equipment on this test character.",
                                      scale_anchors=["head", "torso"],
                                      appearance=dict(features="Red block with distinct corners.",
                                                      surface="Uniform red flat pixels.")),
                         action="run", orientation="left", provider="manus", poll_seconds=0,
                         manus_profile="nicolas", manus_task="fixture", accept_variable_credits=True)
        self.calls = []
        self.status = "running"
        self.background = False
        self.create_error = False
        self.user = "account_one"
        self.fake_key = "not-a-real-credential"
        for mock in [patch.dict(os.environ, {"LOCALAPPDATA":str(self.root), "MANUS_API_KEY_NICOLAS":self.fake_key}),
                     patch.object(api, "_request", side_effect=self.network),
                     patch.object(workflow, "_transport", side_effect=AssertionError("unexpected FAL transport"))]:
            mock.start()
            self.addCleanup(mock.stop)

    def network(self, host, path, *, key=None, body=None, **kwargs):
        self.assertEqual(host, api.API_HOST)
        self.assertEqual(key, self.fake_key)
        op = path.split("?")[0].split("/")[-1]
        self.calls.append(op)
        if op == "user.me":
            data = dict(user_id=self.user)
        elif op == "task.create":
            if self.create_error:
                raise WorkflowError("MANUS_CONNECTION_FAILED")
            self.payload = json.loads(body)
            data = dict(task_id="unique_task_432")
        elif op == "task.detail":
            self.assertIn("task_id=unique_task_432", path)
            data = dict(task=dict(id="unique_task_432", status=self.status, credit_usage=103,
                                  has_running_background_jobs=self.background))
        elif op == "task.listMessages":
            item = dict(filename="video.mp4", url="https://example.test/signed?secret=ephemeral")
            if "cursor=more" in path:
                events = [dict(type="assistant_message", assistant_message=dict(attachments=[item]))]
                data = dict(task_id="unique_task_432", messages=events, has_more=False)
            else:
                events = [dict(type="user_message", user_message=dict(attachments=[item]))]
                data = dict(task_id="unique_task_432", messages=events, has_more=True, next_cursor="more")
        else:
            raise AssertionError(op)
        return json.dumps(dict(ok=True, **data)).encode()

    def start(self, **options):
        return workflow.generate(self.opts | options)

    def video(self):
        host = fixtures.VideoTests()
        host.setUp()
        self.addCleanup(host.tearDown)
        return host.video()

    def test_spanish_corrida_and_ataque_plan(self):
        plan = workflow.plan_request("Usá Manus por API con el perfil nicolas para la corrida hacia la izquierda y el ataque frontal")
        self.assertEqual(plan["state"], "CLIPS_PLANNED", plan)
        self.assertEqual([(c["action"], c["orientation"], c["frame_ms"], c["loop"]) for c in plan["clips"]],
                         [("run","left",100,True), ("attack","front",150,False)])
        self.assertFalse(self.calls)

    def test_no_network_on_policy_key_and_guide_blocks(self):
        for text, state in (("sin gastar", "GENERATION_SUPPRESSED"), ("solo cotizá", "QUOTE_PENDING"),
                            ("solo local", "LOCAL_ONLY"), ("sin Manus", "LOCAL_ONLY")):
            self.assertEqual(self.start(request_text=text)["state"], state)
        self.assertEqual(self.start(provider="fal")["block_reason"], "PROVIDER_REQUIRED")
        self.assertEqual(self.start(subject=None)["state"], "NEEDS_SOURCE_REVIEW")
        self.assertEqual(self.start(max_cost_usd=2)["block_reason"], "MANUS_HARD_CAP_UNAVAILABLE")
        self.assertEqual(self.start(accept_variable_credits=False)["block_reason"], "MANUS_CREDIT_APPROVAL_REQUIRED")
        self.assertEqual(self.start(orientation="front", action="attack",
            subject=self.opts["subject"] | dict(attack_method="One frontal bite and return to guard."))["state"],
            "NEEDS_VIEW_GUIDES")
        with patch.dict(os.environ, {"MANUS_API_KEY":"other-account", "MANUS_API_KEY_NICOLAS":""}):
            self.assertEqual(self.start()["state"], "KEY_SETUP_REQUIRED")
        self.assertFalse(self.calls)

    def test_no_duplicate_even_when_creation_response_is_lost(self):
        self.create_error = True
        first = self.start()
        self.assertEqual(first["state"], "SUBMISSION_STATUS_UNKNOWN", first)
        self.assertEqual(workflow.resume(first["run_manifest"])["state"], first["state"])
        self.assertEqual(self.start()["state"], first["state"])
        self.assertEqual(self.calls.count("task.create"), 1)
        self.assertFalse(first["retry_safe"])

    def test_known_task_wait_fail_owner_and_idempotency(self):
        result = self.start()
        self.assertEqual(result["state"], "PENDING", result)
        self.assertEqual(self.payload["share_visibility"], "private")
        parts = self.payload["message"]["content"]
        self.assertIn("MiniMax H3", parts[0]["text"])
        path = Path(result["run_manifest"])
        prepared = path.parent / "attempt-01/prepared-source.png"
        self.assertEqual(base64.b64decode(parts[1]["file_data"].split(",")[1]), prepared.read_bytes())
        self.assertEqual(self.start()["run_manifest"], str(path))
        self.assertEqual(self.start(frame_ms=120)["block_reason"], "MANUS_TARGET_CONFLICT")
        self.assertEqual(workflow.resume(path, request_text="solo precio")["state"], "QUOTE_PENDING")
        self.user = "account_two"
        self.assertEqual(workflow.resume(path)["block_reason"], "MANUS_ACCOUNT_MISMATCH")
        self.user = "account_one"
        self.status = "waiting"
        self.assertEqual(workflow.resume(path)["state"], "MANUS_WAITING")
        self.status = "stopped"
        self.background = True
        self.assertEqual(workflow.resume(path, poll_seconds=0)["state"], "PENDING")
        self.status = "error"
        self.assertEqual(workflow.resume(path)["state"], "FAILED")
        self.assertEqual(workflow.revise(path, "Retry the run")["block_reason"], "MANUS_NEW_AUTHORIZATION_REQUIRED")
        self.assertEqual(self.calls.count("task.create"), 1)
        self.assertNotIn("task.listMessages", self.calls)

    def test_mp4_import_and_raw_rejection_are_offline(self):
        result = self.start(manus_video=str(self.video()), accept_variable_credits=False)
        self.assertEqual(result["state"], "RAW_REVIEW_REQUIRED", result)
        path = result["run_manifest"]
        rejected = report_for(result)
        rejected["decision"] = "reject"
        rejected["checks"]["identity_equipment"]["status"] = "fail"
        report = self.root / "reject.json"
        report.write_text(json.dumps(rejected))
        self.assertEqual(workflow.review_raw(path, report)["state"], "RAW_REJECTED")
        self.assertEqual(workflow.resume(path)["state"], "RAW_REJECTED")
        self.assertFalse(workflow.export_artifacts(path, self.root / "delivery")["delivery_allowed"])
        self.assertFalse(self.calls)

    def test_public_video_review_alignment_export_and_integrity(self):
        self.status = "stopped"
        with patch.object(api, "download", return_value=self.video().read_bytes()):
            r = self.start()
        self.assertEqual(r["state"], "RAW_REVIEW_REQUIRED", r)
        self.assertEqual(self.calls.count("task.listMessages"), 2)
        self.assertEqual(r["credit_usage"], 103)
        self.assertFalse(r["credit_split_verified"])
        path = Path(r["run_manifest"])
        self.assertEqual(workflow.resume(path)["state"], "RAW_REVIEW_REQUIRED")
        self.assertFalse((path.parent / "attempt-01/alpha.png").exists())
        report = self.root / "review.json"
        raw = report_for(r)
        report.write_text(json.dumps(raw | dict(transitions=raw["transitions"][:-1])))
        self.assertEqual(workflow.review_raw(path, report)["block_reason"], "RAW_CONTINUITY_INCOMPLETE")
        report.write_text(json.dumps(raw))
        approved = workflow.review_raw(path, report)
        self.assertEqual(approved["state"], "RAW_APPROVED", approved)
        self.assertEqual(workflow.resume(path)["state"], "MANUS_LOCAL_ALPHA_REQUIRED")
        self.assertFalse((path.parent / "attempt-01/alpha.png").exists())
        parent = workflow.resume(path, allow_local_alpha=True)
        self.assertEqual(parent["state"], workflow.READY, parent)
        self.assertFalse(parent["delivery_allowed"])
        self.assertFalse((path.parent / "attempt-01/cleanup").exists())
        report.write_text(json.dumps(visual_tests.VisualReviewTests.report(self, parent)))
        self.assertEqual(workflow.record_visual_review(path, report)["block_reason"], "ALIGNMENT_REQUIRED")
        child = aligned(parent, self.root)
        self.assertEqual(child["state"], workflow.READY, child)
        visual = visual_tests.VisualReviewTests.report(self, child)
        result = child["run_manifest"]
        report.write_text(json.dumps(visual | dict(scale_anchors=visual["scale_anchors"][:1])))
        self.assertFalse(workflow.record_visual_review(result, report)["delivery_allowed"])
        report.write_text(json.dumps(visual))
        reviewed = workflow.record_visual_review(result, report)
        self.assertTrue(reviewed["delivery_allowed"], reviewed)
        exported = workflow.export_artifacts(result, self.root / "delivered")
        self.assertTrue(exported["delivery_allowed"], exported)
        self.assertEqual(exported["credit_usage"], 103)
        self.assertEqual(exported["task_id"], "unique_task_432")
        self.assertEqual(self.calls.count("task.create"), 1)
        for p in self.root.rglob("*.json"):
            self.assertNotIn(self.fake_key, p.read_text("utf-8"))
            self.assertNotIn("secret=ephemeral", p.read_text("utf-8"))
        (path.parent / "attempt-01/primary/raw.mp4").write_bytes(b"changed")
        self.assertFalse(workflow.inspect(result)["delivery_allowed"])

    def test_front_bite_import_requires_guide_and_keeps_one_shot_clock(self):
        import sprite_view_guides as guides
        from test_directional_workflow import observations
        front = self.root / "front.png"
        Image.new("RGB", (128, 128), (140, 60, 70)).save(front)
        review = observations(self.source, front, "front", "neutral")
        review.update(equipment=[], appearance=self.opts["subject"]["appearance"])
        library = self.root / "library"
        receipt = guides.register(library, self.source, front, review)
        subject = self.opts["subject"] | dict(scale_anchors=["head width","torso width"],
                                              attack_method="Lunge forward and bite, then recover.")
        options = dict(action="attack", orientation="front", subject=subject, guide_library=str(library),
                       start_guide=receipt, manus_video=str(self.video()), accept_variable_credits=False)
        result = self.start(**options)
        self.assertEqual(result["state"], "RAW_REVIEW_REQUIRED", result)
        raw = result["raw_review"]
        self.assertEqual(raw["frame_ms"], 150)
        self.assertEqual(len(raw["continuity"]["pairs"]), 7)
        self.assertEqual(len(raw["frame_indices"]), 8)
        self.assertFalse(self.calls)

    def test_requests_only_send_the_key_to_manus(self):
        with self.assertRaisesRegex(WorkflowError, "MANUS_ENDPOINT_INVALID"):
            api_request("example.test", "/v2/user.me", key=self.fake_key)
        with patch("manus_api.http.client.HTTPSConnection") as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 302
            with self.assertRaisesRegex(WorkflowError, "MANUS_HTTP_ERROR"):
                api_request(api.API_HOST, "/v2/user.me", key=self.fake_key)
            self.assertEqual(conn.request.call_args.kwargs["headers"]["x-manus-api-key"], self.fake_key)
            self.assertEqual(connect.call_count, 1)

    def test_download_boundary(self):
        for url in ("file:///a", "http://example.test/test.mp4", "https://user@host/file", "https://127.0.0.1/video"):
            with self.assertRaises(WorkflowError):
                api.download(url)
        with patch.object(socket, "getaddrinfo", return_value=[(2,1,6,"",("1.1.1.1",443))]), \
                patch.object(api, "_request", return_value=b"not a video") as get:
            with self.assertRaisesRegex(WorkflowError, "MANUS_MP4_INVALID"):
                api.download("https://example.test/signed")
            self.assertNotIn("key", get.call_args.kwargs)

    @unittest.skipUnless(os.name == "nt", "uses Windows DPAPI")
    def test_dpapi_per_profile(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.root)}):
            api.save_key("nicolas", self.fake_key)
            self.assertEqual(api.get_key("Nicolas"), self.fake_key)
            self.assertNotIn(self.fake_key.encode(), api._vault("nicolas").read_bytes())
            self.assertFalse(api._vault("default").exists())


if __name__ == "__main__":
    unittest.main()
