"""Offline raw-review controls with a marked beetle and a pennant attached to a post."""
from pathlib import Path
import unittest

from PIL import Image, ImageDraw

import action_video_review as review
from sheet_workflow_state import WorkflowError, encoded, scope_sha, sha_file
import test_sheet_video as video


POLICY = "adjacent_selected_v1"
BEND = (0, 1, 2, 1, 0, -1, -2, -1)
MARK = {"beetle": (38, 20), "pennant": (28, 21)}
ANCHORS = {"beetle": ["shell width", "gold patch width"],
           "pennant": ["post width", "pennant luff height"]}


def render_frame(kind, index, *, broken):
    frame = Image.new("RGB", (80, 48), (110, 110, 110))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((5, 5, 9, 9), fill=(42, 50, 52))
    bend = BEND[index]
    if kind == "beetle":
        for joint in (27, 37, 47):
            draw.line((joint, 22, joint - 4 + bend, 33), fill=(42, 72, 64), width=2)
            draw.line((joint + 2, 22, joint + 6 - bend, 31), fill=(43, 99, 79), width=2)
        draw.ellipse((21, 12, 55, 26), fill=(29, 103, 63))
        if not (broken and index == 4):
            draw.rectangle((35, 17, 41, 23), fill=(250, 203, 40))
    else:
        draw.rectangle((21, 11, 25, 38), fill=(58, 73, 68))
        root = 35 if broken and index == 4 else 25
        draw.polygon([(root, 15), (54, 19 + bend), (root, 27)], fill=(185, 44, 53))
    return frame


class ContinuityReviewTests(unittest.TestCase):
    def setUp(self):
        self.video = video.VideoTests()
        self.video.setUp()
        self.addCleanup(self.video.tearDown)

    def prepare(self, kind="beetle", *, loop=True, broken=False, indices=(0, 2, 4, 6),
                phase_ids=("entry", "action", "exit"), action="idle", policy=True, profile=None):
        root = self.video.root / kind
        root.mkdir()
        frames = [render_frame(kind, i, broken=broken) for i in range(len(BEND))]
        source = root / "source.png"
        frames[0].save(source)
        raw = self.video.encode_rgb(kind + ".mp4", frames[0].size, [frame.tobytes() for frame in frames])
        if profile is None:
            profile = dict(schema="continuous_motion_v1", action=action,
                           subject=dict(anatomy="other", scale_anchors=ANCHORS[kind]),
                           phases=[dict(id=k, description=k + " of the motion") for k in phase_ids],
                           checks=[dict(id="framing", description="Keep a fixed camera and visible margins.")])
        request = dict(route="video", action=action, loop=loop, frames=len(indices), frame_ms=100,
                       ffmpeg_exe=str(video.FFMPEG), cycle_start_seconds=None, cycle_duration_seconds=None,
                       motion_profile=profile)
        if policy:
            request["continuity_policy"] = POLICY
        manifest = dict(source=dict(path=str(source)), request=request,
                        authorization_scope_sha256=scope_sha(request))
        attempt = dict(index=1, jobs=dict(primary=dict(raw_path=str(raw), raw_sha256=sha_file(raw))))
        review.prepare(manifest, attempt, raw, list(indices))
        return manifest, attempt, review.context(manifest, attempt)

    def endpoint_report(self, evidence):
        indices = evidence["frame_indices"]
        phase_indices = ([indices[0], indices[-1]] if len(evidence["phases"]) == 2
                         else [indices[0], indices[1], indices[-1]])
        return dict(target_sha256=evidence["target_sha256"], decision="pass",
                    phases=dict(zip(evidence["phases"], phase_indices)),
                    checks=dict(framing=dict(status="pass", frames=[indices[0], indices[-1]],
                                             notes="The upper-left square stays aligned with the image edges.")),
                    anchors={name: "Equal size in the first and last selected poses."
                             for name in evidence["scale_anchors"]})

    def transitions(self, pairs, kind="beetle"):
        if kind == "beetle":
            identity = "Gold square stays in the center of the green shell."
            support = "All six legs meet the same shell at their original roots."
            moving_part = "Near leg tip"
        else:
            identity = "The red triangular pennant keeps its unbroken outline."
            support = "The vertical luff stays in contact with the right side of the post."
            moving_part = "Pennant tip"
        return [dict(frames=[a, b], identity=identity, support=support,
                     camera="Upper-left square stays fixed and its edge length stays constant.",
                     phase=f"{moving_part} offset in source pixels changes from {BEND[a]} to {BEND[b]}.")
                for a, b in pairs]

    def test_intermediate_defect_cannot_be_cleared_by_endpoint_observations(self):
        for kind in ("beetle", "pennant"):
            with self.subTest(kind=kind):
                manifest, attempt, evidence = self.prepare(kind, broken=True)
                folder, _ = review.candidate(manifest, attempt)
                red_values = []
                for ordinal in (2, 3):
                    with Image.open(folder / f"frame-{ordinal:02d}.png") as image:
                        x, y = MARK[kind]
                        red_values.append(image.getpixel((int((x + .5) * image.width / 80),
                                                          int((y + .5) * image.height / 48)))[0])
                self.assertGreater(red_values[0] - red_values[1], 50)
                with self.assertRaisesRegex(WorkflowError, "RAW_CONTINUITY_INCOMPLETE"):
                    review.write_receipt(manifest, attempt, self.endpoint_report(evidence))
                self.assertIsNone(review.receipt(manifest, attempt))

    def test_loop_requires_every_adjacent_pair_in_order_including_the_seam(self):
        manifest, attempt, evidence = self.prepare()
        pairs = [[0, 2], [2, 4], [4, 6], [6, 0]]
        self.assertEqual(evidence.get("continuity", {}).get("pairs"), pairs)
        self.assertEqual(evidence.get("frame_ms"), 100)
        report = self.endpoint_report(evidence)
        rows = self.transitions(pairs)
        repeated = rows[0] | dict.fromkeys(("identity", "support", "camera", "phase"), "Looks good.")
        for label, wrong in (("seam missing", rows[:-1]), ("middle missing", rows[:1] + rows[2:]),
                             ("duplicate", rows[:2] + rows[1:2] + rows[3:]),
                             ("out of order", [rows[2], *rows[:2], rows[3]]),
                             ("false index", [rows[0] | dict(frames=[False, 2]), *rows[1:]]),
                             ("one blanket note", [repeated, *rows[1:]]),
                             ("missing support", [{k: v for k, v in rows[0].items() if k != "support"}, *rows[1:]])):
            with self.subTest(label=label), self.assertRaises(WorkflowError):
                review.validate(manifest, attempt, report | dict(transitions=wrong))
        review.write_receipt(manifest, attempt, report | dict(transitions=rows))
        self.assertEqual(review.receipt(manifest, attempt, require_pass=True)[2], [])

    def test_one_shot_finishes_at_recovery_and_refuses_an_extra_seam(self):
        manifest, attempt, evidence = self.prepare("pennant", loop=False, action="attack")
        pairs = [[0, 2], [2, 4], [4, 6]]
        self.assertEqual(evidence.get("continuity", {}).get("pairs"), pairs)
        report = self.endpoint_report(evidence)
        self.assertEqual(review.validate(manifest, attempt, report | dict(transitions=self.transitions(pairs, "pennant"))), [])
        with self.assertRaises(WorkflowError):
            review.validate(manifest, attempt, report | dict(transitions=self.transitions([*pairs, [6, 0]], "pennant")))

    def test_any_failed_transition_can_close_the_review_without_claiming_a_pass(self):
        for kind, aspect, note in (("beetle", "identity", "The central gold patch disappears from its green shell."),
                                   ("pennant", "support", "A gap opens between the luff and the pin on the post.")):
            with self.subTest(kind=kind):
                manifest, attempt, evidence = self.prepare(kind, broken=True)
                row = dict(frames=[2, 4], failed=[aspect], **{aspect: note})
                report = dict(target_sha256=evidence["target_sha256"], decision="reject", transitions=[row])
                self.assertEqual(review.validate(manifest, attempt, report), ["raw_motion:continuity_" + aspect])
                with self.assertRaises(WorkflowError):
                    review.validate(manifest, attempt, report | dict(transitions=[row | dict(frames=[0, 4])]))
                pass_report = self.endpoint_report(evidence)
                rows = self.transitions([[0, 2], [2, 4], [4, 6], [6, 0]], kind)
                rows[1].update(row)
                with self.assertRaises(WorkflowError):
                    review.validate(manifest, attempt, pass_report | dict(transitions=rows))
                review.write_receipt(manifest, attempt, report)
                with self.assertRaisesRegex(WorkflowError, "RAW_APPROVAL_REQUIRED"):
                    review.receipt(manifest, attempt, require_pass=True)

    def test_reselection_invalidates_the_snapshot_and_its_old_pairs(self):
        manifest, attempt, first = self.prepare()
        report = self.endpoint_report(first) | dict(transitions=self.transitions([[0, 2], [2, 4], [4, 6], [6, 0]]))
        self.assertEqual(review.validate(manifest, attempt, report), [])
        review.prepare(manifest, attempt, attempt["jobs"]["primary"]["raw_path"], [0, 2, 3, 6])
        second = review.context(manifest, attempt)
        self.assertNotEqual(first["target_sha256"], second["target_sha256"])
        with self.assertRaisesRegex(WorkflowError, "RAW_REVIEW_STALE"):
            review.validate(manifest, attempt, report)
        with self.assertRaises(WorkflowError):
            review.validate(manifest, attempt, report | dict(target_sha256=second["target_sha256"]))
        frame_paths = [Path(path) for path in second["selected_frame_paths"]]
        frame_paths[1].write_bytes(frame_paths[2].read_bytes())
        with self.assertRaisesRegex(WorkflowError, "RAW_SELECTION_TAMPERED"):
            review.context(manifest, attempt)

    def test_two_phase_generic_turn_and_attack_review_only_the_requested_poses(self):
        for kind, action in (("beetle", "walk_turn"), ("pennant", "attack")):
            with self.subTest(action=action):
                manifest, attempt, evidence = self.prepare(kind, loop=False, indices=(0, 2),
                                                            phase_ids=("entry", "exit"), action=action)
                self.assertEqual(evidence.get("phase_descriptions"), {"entry":"entry of the motion", "exit":"exit of the motion"})
                report = self.endpoint_report(evidence) | dict(transitions=self.transitions([[0, 2]], kind))
                self.assertEqual(review.validate(manifest, attempt, report), [])

    def test_guided_front_walk_with_two_poses_tracks_the_observed_nonbiped_contacts(self):
        from sprite_action_profiles import continuous_profile

        subject = dict(anatomy="other", description="Six legs with alternating contacts under a marked shell.",
                       scale_anchors=ANCHORS["beetle"])
        profile = continuous_profile("walk", "front", subject, 2, guided=True)
        manifest, attempt, _ = self.prepare(indices=(0, 3), action="walk", profile=profile)
        review.prepare(manifest, attempt, attempt["jobs"]["primary"]["raw_path"], stride_contacts=[0, 3, 6])
        evidence = review.context(manifest, attempt)
        report = self.endpoint_report(evidence)
        report.update(transitions=self.transitions([[0, 3], [3, 0]]),
                      checks={key: dict(status="pass", frames=[0, 3],
                                        notes="Gold shell mark stays put as leg tips move below their roots.")
                              for key in evidence["checks"]})
        self.assertEqual(review.validate(manifest, attempt, report), [])
        self.assertEqual(evidence.get("source_observations"), profile["subject"])

    def test_fewer_selected_poses_than_generic_phases_reports_the_missed_event(self):
        for kind, action in (("beetle", "walk"), ("pennant", "attack")):
            with self.subTest(action=action):
                manifest, attempt, evidence = self.prepare(kind, loop=False, action=action, indices=(0, 6))
                report = self.endpoint_report(evidence)
                report.update(phases=dict(entry=0, action=3, exit=6), transitions=self.transitions([[0, 6]], kind))
                with self.assertRaisesRegex(WorkflowError, "PHASE_NOT_SAMPLED"):
                    review.validate(manifest, attempt, report)

    def test_public_workflow_records_a_detached_pennant_before_cleanup(self):
        import generic_sprite_workflow as workflow
        import test_sheet_task_workflow as managed

        host = managed.ManagedWorkflowTests()
        host.setUp()
        self.addCleanup(host.doCleanups)
        frames = [render_frame("pennant", i, broken=True) for i in range(len(BEND))]
        source = host.root / "pennant.png"
        frames[0].save(source)
        host.scene["video"] = str(self.video.encode_rgb("pennant.mp4", frames[0].size, [f.tobytes() for f in frames]))
        target = dict(target_id="pennant", source_sha256=sha_file(source), action="hit",
                      orientation="left", requirements={"frames": 4})
        task = managed.ledger.create_task(host.root / "pennant-task", host.state()["authorization"], [target])
        result = workflow.generate(host.options | dict(
            source=str(source), action="hit", strategy="continuity", frames=4, loop=False,
            ffmpeg_exe=str(video.FFMPEG), target_id="pennant", task_manifest=task["task_manifest"],
            subject=dict(anatomy="other", description="A red pennant hangs from the dark upright post.",
                         scale_anchors=ANCHORS["pennant"])), transport=host.video_transport)
        self.assertEqual(result["state"], "RAW_REVIEW_REQUIRED", result)
        path = result["run_manifest"]
        selected = workflow.select_frames(path, [0, 2, 4, 6])
        evidence = selected["raw_review"]
        self.assertEqual(evidence["continuity"]["pairs"], [[0, 2], [2, 4], [4, 6]])
        report = dict(target_sha256=evidence["target_sha256"], decision="reject",
                      transitions=[dict(frames=[2, 4], failed=["support"],
                                        support="The red luff moves ten source pixels away from the post.")])
        observation = host.root / "observed-gap.json"
        observation.write_bytes(encoded(report))
        rejected = workflow.review_raw(path, observation)
        self.assertEqual(rejected["state"], "RAW_REJECTED", rejected)
        self.assertEqual(rejected["block_reason"], "raw_motion:continuity_support")
        ledger = managed.ledger.inspect_task(task["task_manifest"])
        attempt = next(iter(ledger["attempts"].values()))
        self.assertEqual(attempt["review"]["defects"], ["raw_motion:continuity_support"])
        self.assertEqual(ledger["operations"][attempt["attempt_id"] + ":cleanup"]["status"], "released")
        self.assertEqual(workflow.resume(path, transport=host.video_transport)["state"], "RAW_REJECTED")
        self.assertEqual(len(host.posts()), 1)

    def test_historical_receipt_and_raw_rejection_without_a_candidate_remain_available(self):
        manifest, attempt, evidence = self.prepare(policy=False)
        self.assertNotIn("continuity", evidence)
        review.write_receipt(manifest, attempt, self.endpoint_report(evidence))
        self.assertEqual(review.receipt(manifest, attempt, require_pass=True)[2], [])
        manifest, attempt, _ = self.prepare("pennant")
        del attempt["raw_candidate"]
        preview = review.context(manifest, attempt)
        self.assertEqual(preview.get("continuity", {}).get("pairs"), [])
        report = dict(target_sha256=preview["target_sha256"], decision="reject",
                      checks={"framing": dict(status="fail", frames=[4], notes="Fixture example of raw framing evidence.")})
        self.assertEqual(review.validate(manifest, attempt, report), ["raw_motion:framing"])


if __name__ == "__main__":
    unittest.main()
