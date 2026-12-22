"""Local entry-point tests. The normal provider bridge uses an in-memory FAL fixture."""
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
import generic_sprite_workflow as workflow
import sprite_view_guides as guides
import test_sheet_task_workflow as managed
import test_sheet_video as video
from sheet_workflow_state import WorkflowError, sha_file, read_json


SUBJECT = managed.WALK_SUBJECT | {"equipment":"Sword attached to the right hand as marked on the source."}


def observations(source, guide, orientation, support="left_contact"):
    def segment(label, y):
        endpoints = [[8, y], [18, y]]
        return {"name": label, "original": endpoints, "guide": [p.copy() for p in endpoints]}
    return dict(original_sha256=sha_file(source), guide_sha256=sha_file(guide), source_orientation="left",
                orientation=orientation, support=support, identity="Same marked head and body armor in both views.",
                angle="Observed the marked face or the asymmetric shoulder in the requested pose.",
                anchors=[segment("head width", 12), segment("torso width", 20)],
                equipment=[dict(item="sword", original_limb="right hand", guide_limb="right hand",
                                observation="Continuous grip from wrist to hilt in both views.")],
                support_observation="The anatomical left foot is loaded below the pelvis.")


class DirectionalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.host = managed.ManagedWorkflowTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.root = self.host.root
        self.original = self.host.source
        self.front = self.root / "front.png"
        with Image.open(self.original) as image:
            pose = image.convert("RGBA")
        ImageDraw.Draw(pose).rectangle((9, 10, 17, 19), fill=(70, 120, 88, 255))
        pose.save(self.front)
        self.library = self.root / "library"

    def register(self, pose, view, support="left_contact"):
        return guides.register(self.library, self.original, pose, observations(self.original, pose, view, support))

    def target(self, action, orientation, requirements):
        original = self.host.state()
        target = dict(target_id="character", source_sha256=sha_file(self.original), action=action,
                      orientation=orientation, requirements=requirements)
        task = managed.ledger.create_task(self.root / ("task-" + action), original["authorization"], [target])
        return dict(source=str(self.original), task_manifest=task["task_manifest"], target_id="character", strategy="auto",
                    workspace_root=str(self.root / "runs"), max_generation_attempts=1, max_cost_usd=1,
                    poll_seconds=0, ffmpeg_exe=str(video.FFMPEG), guide_library=str(self.library))

    def test_independent_and_chained_requests_have_only_needed_clips_and_guides(self):
        for request, action, ms in [("ataque frontal", "attack", 150), ("caminata de espaldas", "walk", 100)]:
            plan = workflow.plan_request(request, source_orientation="left")
            self.assertEqual(len(plan["clips"]), 1, plan)
            self.assertEqual((plan["clips"][0]["action"], plan["clips"][0]["frame_ms"]), (action, ms))
            self.assertEqual(plan["clips"][0]["loop"], action == "walk")
            self.assertEqual(len(plan["guide_views"]), 1)
        sequence = workflow.plan_request("camina de perfil, gira hacia mí y ataca", source_orientation="left")
        self.assertEqual([c["action"] for c in sequence["clips"]], ["walk","walk_turn","attack"])
        self.assertEqual(sequence["guide_views"], ["left","front"])
        self.assertEqual([c["frames"] for c in sequence["clips"]], [8,8,8])

    def test_explicit_timing_in_single_clip_requests(self):
        english = "walk right, 6 frames at 80 ms"
        for request, flags, expected in [
            ("camina hacia la derecha, 6 cuadros de 80 ms", {}, (6, 80)),
            ("camina hacia la derecha, 6 frames de 80 ms", {}, (6, 80)),
            (english, {}, (6, 80)),
            (english, {"frames": 4}, (4, 80)),
            (english, {"frame_ms": 120}, (6, 120)),
            ("walk right", {}, (8, 100)),
        ]:
            with self.subTest(request=request, flags=flags):
                clip, = workflow.plan_request(request, **flags)["clips"]
                self.assertEqual((clip["action"], clip["orientation"]), ("walk", "right"))
                self.assertEqual((clip["frames"], clip["frame_ms"]), expected)

    def test_attack_accepts_spanish_timing_with_frames(self):
        clip, = workflow.plan_request("ataque frontal, 8 frames de 100 ms")["clips"]
        self.assertEqual((clip["action"], clip["orientation"]), ("attack", "front"))
        self.assertEqual((clip["frames"], clip["frame_ms"]), (8, 100))

    def test_text_timing_uses_existing_limits_and_only_applies_to_its_clause(self):
        for timing in ("17 frames at 80 ms", "6 frames at 81 ms", "6 frames at 1010 ms"):
            with self.subTest(timing=timing):
                plan = workflow.plan_request("walk right, " + timing)
                self.assertEqual(plan.get("block_reason"), "INPUT_INVALID")
        sequence = workflow.plan_request("walk right, 6 frames at 80 ms and then attack")
        self.assertEqual([(c["frames"], c["frame_ms"]) for c in sequence["clips"]],
                         [(6, 80), (8, 150)])

    def test_lateral_run_request_preserves_wording_loop_and_normal_generation_profile(self):
        wording = "correr de manera salvaje hacia la derecha"
        plan = workflow.plan_request(wording)
        self.assertEqual(plan["state"], "CLIPS_PLANNED", plan)
        clip, = plan["clips"]
        self.assertEqual(clip, dict(action="run", orientation="right", requested_action=wording,
                                    frames=8, frame_ms=100, loop=True))
        options = dict(source=str(self.original), subject=SUBJECT, workspace_root=str(self.root / "runs"))
        prepared, missing = workflow._options(options | {"request_text": wording})
        structured, _ = workflow._options(options | {"action": wording, "orientation": "right"})
        self.assertFalse(missing)
        self.assertEqual(prepared["request"], structured["request"])
        self.assertIn(wording, workflow._prompt(prepared["request"], None))
        overridden, _ = workflow._options(options | {"request_text": wording, "loop": False,
                                                       "frames": 6, "frame_ms": 80})
        self.assertEqual([overridden["request"][k] for k in ("loop", "frames", "frame_ms")], [False, 6, 80])

    def test_lateral_runs_can_inherit_a_side_and_depth_runs_need_their_own_profile(self):
        sequence = workflow.plan_request("run wildly left and then attack")
        self.assertEqual(sequence["state"], "CLIPS_PLANNED", sequence)
        self.assertEqual([(c["action"], c["orientation"], c["loop"]) for c in sequence["clips"]],
                         [("run", "left", True), ("attack", "left", False)])
        self.assertEqual(workflow.plan_request("corre de perfil", "left")["clips"][0]["orientation"], "left")
        for wording in ("correr", "carrera frontal", "corre de espaldas", "corre en tres cuartos hacia la derecha",
                        "corre hacia la derecha o la izquierda"):
            with self.subTest(wording=wording):
                self.assertEqual(workflow.plan_request(wording)["state"], "NEEDS_INPUT")

    def test_exact_single_punch_and_deliberate_sequences(self):
        phrase="Ataque de ogro hacia la izquierda, un único puñetazo con ambos pies plantados"
        rates={workflow.video_models.KLING_4:"0.157",workflow.video_models.KLING_3:"0.14",
               workflow.video_models.KLING_26:"0.07",workflow.CLEANUP:"0.01"}
        for text,count in [(phrase,1),(phrase+" Solo cotizá",1),(phrase.split(",")[0],1),
                           ("Ataque hacia la izquierda y luego ataque hacia la derecha",2),
                           ("Ataque hacia la izquierda y luego otro ataque hacia la izquierda",2),
                           ("Ataque hacia la izquierda, un único puñetazo hacia la derecha",2),
                           ("Ataque hacia la izquierda, luego un único puñetazo",2)]:
            with self.subTest(text=text):
                opts=dict(frames=10,frame_ms=150)
                plan=workflow.plan_request(text,**opts)
                self.assertEqual(len(plan['clips']),count,plan)
                self.assertTrue(all(c['frame_ms']==150 and c['frames']==10 for c in plan['clips']))
                if count==1:
                    self.assertEqual(plan['clips'][0]['requested_action'],text)
                quote=workflow.quote(dict(opts,request_text=text,max_cost_usd=4),
                                     transport=lambda *_:dict(state='PRICED',rates=rates))
                self.assertEqual(len(quote['clips']),count)
                self.assertAlmostEqual(float(quote['total_estimate_usd']),.952*count)

    def test_three_quarter_run_for_continuity_only(self):
        for direction,view in [('izquierda','front_left'),('derecha','front_right')]:
            phrase="Correr en tres cuartos de frente hacia la "+direction
            opts=dict(strategy='continuity',frames=10,frame_ms=150)
            plan=workflow.plan_request(phrase,**opts)
            self.assertEqual(plan['profile'],'continuous_motion_v1')
            self.assertEqual(plan['clips'][0]['orientation'],view)
            params=dict(**opts,source=str(self.original),subject=SUBJECT)
            natural,_=workflow._options(dict(params,request_text=phrase))
            explicit,_=workflow._options(dict(params,action='run',orientation=view))
            for field in ['action','orientation','loop','frames','frame_ms','motion_profile']:
                self.assertEqual(natural['request'][field],explicit['request'][field])
            for strategy in ('auto','sheet','video'):
                self.assertEqual(workflow.plan_request(phrase,strategy=strategy)['state'],'NEEDS_INPUT')

    def test_lateral_verified_guide_reaches_video_conditioning(self):
        opts=self.target('walk','right',{'frames':8})
        opts.update(action='walk',orientation='right',subject=SUBJECT)
        opts['start_guide']=self.register(self.front,'front')
        wrong=workflow.generate(opts,transport=self.host.transport)
        self.assertEqual(wrong['block_reason'],'VIEW_GUIDE_SCOPE_MISMATCH')
        self.assertFalse(self.host.calls())
        foreign=self.root/'foreign.png'
        with Image.open(self.original) as pic:
            other=pic.convert('RGBA')
            other.putpixel((1,1),(96,96,77,255))
            other.save(foreign)
        opts['start_guide']=guides.register(self.library,foreign,self.front,observations(foreign,self.front,'right'))
        bad=workflow.generate(opts,transport=self.host.transport)
        self.assertEqual(bad['block_reason'],'VIEW_GUIDE_TAMPERED')
        self.assertFalse(self.host.calls())
        opts['start_guide']=self.register(self.front,'right')
        self.host.scene.update(pending=True)
        response=workflow.generate(opts,transport=self.host.transport)
        self.assertEqual(response['state'],'PENDING',response)
        m=self.host.read(response)
        self.assertEqual(m['request']['view_guides']['original_sha256'],sha_file(self.original))
        self.assertEqual(m['attempts'][0]['prepared']['original_sha256'],sha_file(self.front))

    def test_guide_storage_failure_retains_code_and_local_reuse(self):
        from unittest.mock import patch
        with patch.object(Path,'mkdir',side_effect=OSError(206,'long')):
            with self.assertRaisesRegex(WorkflowError,'VIEW_GUIDE_PATH_TOO_LONG'):
                self.register(self.front,'front')
        receipt=self.register(self.front,'front')
        data,inputs,missing=guides.resolve(self.original,dict(action='walk',orientation='front'),
                                           dict(start_guide=receipt))
        self.assertFalse(missing)
        self.assertEqual(inputs['start'],self.front.read_bytes())
        self.assertEqual(data['start']['sha256'],sha_file(self.front))

    def test_guide_checks_scale_grip_and_hash_before_reuse(self):
        for defect in ("scale", "equipment", "hash"):
            with self.subTest(defect=defect):
                report = observations(self.original, self.front, "front")
                if defect == "scale": report["anchors"][1]["guide"][1] = [26,20]
                if defect == "equipment": report["equipment"][0]["guide_limb"] = "left hand"
                if defect == "hash": report["guide_sha256"] = "1" * 64
                with self.assertRaises(WorkflowError):
                    guides.register(self.library, self.original, self.front, report)
        receipt = self.register(self.front, "front")
        self.assertTrue(Path(receipt).is_file())
        self.assertEqual(self.register(self.front, "front"), receipt)

    def test_registry_rejects_hidden_pixel_changes_and_edited_ownership_receipt(self):
        from sheet_workflow_state import encoded
        with Image.open(self.original) as image:
            clone = image.convert("RGBA")
        clone.putpixel((0,0), (113,72,33,0))
        hidden = self.root / "invisible-difference.png"
        clone.save(hidden)
        with self.assertRaisesRegex(WorkflowError, "ANGLE_UNCHANGED"):
            self.register(hidden, "front")
        receipt = Path(self.register(self.front, "front"))
        report = read_json(receipt)
        gear = report["equipment"][0]
        gear["original_limb"] = gear["guide_limb"] = "left hand"
        receipt.write_bytes(encoded(report))
        with self.assertRaisesRegex(WorkflowError,"VIEW_GUIDE_TAMPERED"):
            guides.resolve(self.original, {"action":"attack","orientation":"front"}, {"start_guide":str(receipt)})

    def test_character_with_named_appearance_rechecks_an_existing_guide_before_pricing(self):
        old_receipt = self.register(self.front, 'front', 'neutral')
        cues = {'features': 'Notched skull and an open jaw with irregular teeth.',
                'surface': 'Stepped highlights in the patchy charcoal hood.'}
        opts = self.target('walk', 'front', {'frames': 8})
        opts.update(request_text='camina de frente', subject=SUBJECT | {'appearance': cues})
        pending = workflow.generate(opts, transport=self.host.transport)
        self.assertEqual(pending['block_reason'], 'VIEW_GUIDE_APPEARANCE_REVIEW_REQUIRED')
        self.assertEqual(self.host.calls(), [])
        report = read_json(Path(old_receipt))
        report['appearance'] = {'features': 'Checked the visible notch and the irregular lower teeth against the source.',
                                'surface': 'The same stepped charcoal clusters occur in the hood at native size.'}
        new_receipt = guides.register(self.library, self.original, self.front, report)
        self.assertNotEqual(old_receipt, new_receipt)
        request = {'action': 'walk', 'orientation': 'front', 'motion_profile': {'subject': {'appearance': cues}}}
        records, _, missing = guides.resolve(self.original, request, {'guide_library': self.library})
        self.assertFalse(missing)
        self.assertEqual(records['start']['review'], report)
        legacy, _, _ = guides.resolve(self.original, {'action': 'walk', 'orientation': 'front'}, {'guide_library': self.library})
        self.assertNotIn('appearance', legacy['start']['review'])
        with self.assertRaisesRegex(WorkflowError, 'VIEW_GUIDE_APPEARANCE_REVIEW_REQUIRED'):
            guides.resolve(self.original, request, {'start_guide': old_receipt})
        invalid = dict(report, appearance={'features': 'Noted the eyes in the source.'})
        with self.assertRaisesRegex(WorkflowError, 'VIEW_GUIDE_APPEARANCE_INVALID'):
            guides.register(self.library, self.original, self.front, invalid)

    def test_turn_stops_before_pricing_for_missing_or_incompatible_guides(self):
        opts = self.target("walk_turn", "front", {"start_orientation":"left","frames":8})
        opts.update(request_text="gira caminando de izquierda a frente", subject=SUBJECT)
        self.assertEqual(workflow.generate(opts, transport=self.host.transport)["state"], "NEEDS_VIEW_GUIDES")
        self.register(self.original, "left")
        self.register(self.front, "front", "right_contact")
        result = workflow.generate(opts, transport=self.host.transport)
        self.assertEqual(result["block_reason"], "TURN_SUPPORT_MISMATCH", result)
        self.assertEqual(self.host.calls(), [])

    def test_later_requests_reuse_the_ready_stance_or_shared_turn_support_from_the_library(self):
        self.register(self.front, "front", "neutral")
        self.register(self.front, "front", "right_contact")
        self.register(self.original, "left", "right_contact")
        options = {"guide_library":str(self.library)}
        fixed, _, missing = guides.resolve(self.original, {"action":"attack","orientation":"front"}, options)
        self.assertEqual(missing, [])
        self.assertEqual(fixed["start"]["support"], "neutral")
        turn, _, missing = guides.resolve(self.original, {"action":"walk_turn","start_orientation":"left","orientation":"front"},options)
        self.assertEqual(missing, [])
        self.assertEqual([turn[r]["support"] for r in ("start","end")], ["right_contact"]*2)
        reverse, _, _ = guides.resolve(self.original, {"action":"walk_turn","start_orientation":"front","orientation":"left"},options)
        self.assertEqual(reverse["start"]["support"], "right_contact")

    def test_stale_subject_ownership_stops_before_pricing(self):
        opts = self.target("walk","front",{"frames":8})
        opts.update(request_text="camina de frente",subject=managed.WALK_SUBJECT)
        self.register(self.front,"front")
        result = workflow.generate(opts,transport=self.host.transport)
        self.assertEqual(result["block_reason"], "VIEW_GUIDE_EQUIPMENT_MISMATCH", result)
        self.assertEqual(self.host.calls(), [])

    def test_guides_videos_and_sheets_follow_the_original_drawing_even_without_a_named_feature(self):
        self.register(self.front, "front", "neutral")
        for action, orientation, strategy in [("view_guide", "front", "auto"), ("walk", "front", "video"),
                                              ("idle", "left", "sheet")]:
            for pixel_art in (True, False):
                with self.subTest(action=action, pixel_art=pixel_art):
                    options = dict(source=str(self.original), action=action, orientation=orientation,
                                   strategy=strategy, pixel_art=pixel_art, guide_library=str(self.library),
                                   ffmpeg_exe=str(video.FFMPEG), workspace_root=str(self.root / "runs"))
                    if action == "walk":
                        options["subject"] = SUBJECT
                    prepared, missing = workflow._options(options)
                    self.assertFalse(missing)
                    prompt = workflow._prompt(prepared["request"], None)
                    self.assertIn("original PNG at native scale", prompt)
                    self.assertIn("size and spacing of its marks", prompt)
                    self.assertNotIn("original proportions, pixel rendering", prompt)
                    self.assertNotIn("open jaw", prompt)

    def test_front_attack_defaults_and_directional_prompt(self):
        opts = self.target("attack", "front", {"frames":8})
        opts.update(request_text="ataque frontal descendente con espada",subject=SUBJECT | {"attack_method":"One downward sword attack with a recovery."})
        self.register(self.front, "front")
        prep, missing = workflow._options(opts)
        self.assertFalse(missing)
        req = prep["request"]
        self.assertEqual((req["route"], req["frames"], req["frame_ms"], req["loop"]), ("video",8,150,False))
        self.assertEqual(req["motion_profile"]["schema"], "directional_action_v1")
        prompt = workflow._prompt(req, None)
        self.assertNotIn("requested page edge", prompt)
        self.assertIn("descendente", prompt)

    def test_single_pose_guide_reopens_its_raw_image_without_another_post(self):
        opts = self.target("view_guide", "front", {"frames":1,"guide_generation":"single_pose_v1"})
        opts.update(action="view_guide", orientation="front", description="One grounded frontal pose with the sword in the right hand.")
        result = workflow.generate(opts, transport=self.host.transport)
        self.assertEqual(result["state"], "GUIDE_IMAGE_READY", result)
        self.assertTrue(Path(result["guide_candidate"]).is_file())
        for reopened in (workflow.generate(opts,transport=self.host.transport),
                         workflow.resume(result["run_manifest"],transport=self.host.transport)):
            self.assertEqual(reopened["run_manifest"], result["run_manifest"])
            self.assertEqual(reopened["guide_candidate"], result["guide_candidate"])
        self.assertEqual(len(self.host.posts()), 1)
        raw = self.host.read(result)
        cfg = read_json(Path(raw["attempts"][0]["jobs"]["primary"]["path"]) / "config.json")
        self.assertEqual(cfg["input"]["aspect_ratio"], "1:1")
        self.assertFalse(result["delivery_allowed"])

    def rejected(self, limit=2, cap=1):
        opts=self.target('view_guide','front',{'frames':1,'guide_generation':'single_pose_v1'})
        opts.update(action='view_guide',orientation='front',max_generation_attempts=limit,max_cost_usd=cap)
        self.host.scene['primary']=str(self.front)
        ready=workflow.generate(opts,transport=self.host.transport)
        self.assertEqual(ready['state'],'GUIDE_IMAGE_READY',ready)
        path=ready['run_manifest']
        self.assertEqual(workflow.reject_guide(path,ready['guide_attempt'],'0'*64,'wrong angle',
                                               guide_library=self.library)['block_reason'],'GUIDE_REJECTION_INVALID')
        rejected=workflow.reject_guide(path,ready['guide_attempt'],ready['guide_sha256'],'wrong angle',
                                        guide_library=self.library)
        self.assertEqual(rejected['state'],'GUIDE_REJECTED',rejected)
        with self.assertRaisesRegex(WorkflowError,'VIEW_GUIDE_REJECTED'):
            self.register(self.front,'front')
        self.assertEqual(workflow.resume(path,transport=self.host.transport)['state'],'GUIDE_REJECTED')
        self.assertEqual(len(self.host.posts()),1)
        return path,dict(rejected['guide_rejection'],plan='Point both feet and chest forward.'),opts

    def test_guide_rejection_and_directed_retry(self):
        path,fix,opts=self.rejected()
        before=managed.ledger.inspect_task(opts['task_manifest'])
        invalid=workflow.revise(path,'fix',correction=dict(fix,evidence='other'),transport=self.host.transport)
        self.assertEqual(invalid['block_reason'],'TASK_CORRECTION_REQUIRED')
        self.host.scene['primary']=str(self.host.primary)
        result=workflow.revise(path,'fix',correction=fix,transport=self.host.transport)
        self.assertEqual(result['state'],'GUIDE_IMAGE_READY',result)
        self.assertNotEqual('guide:'+result['guide_sha256'],fix['defect'])
        self.assertEqual(len(self.host.posts()),2)
        after=managed.ledger.inspect_task(opts['task_manifest'])
        for key,op in before['operations'].items():
            self.assertEqual(after['operations'][key],op)
        self.assertEqual(len(after['attempts']),2)
        self.assertEqual(workflow.inspect(path)['state'],'GUIDE_IMAGE_READY')

    def test_rejected_guide_exhausted_attempts(self):
        path,fix,_=self.rejected(1)
        result=workflow.revise(path,'fix',correction=fix,transport=self.host.transport)
        self.assertEqual(result['block_reason'],'ATTEMPT_LIMIT_REACHED')
        self.assertEqual(len(self.host.posts()),1)

    def test_rejected_guide_exhausted_balance(self):
        path,fix,_=self.rejected(2,.15)
        result=workflow.revise(path,'fix',correction=fix,transport=self.host.transport)
        self.assertEqual(result.get('block_reason'),'COST_CAP_EXCEEDED',result)
        self.assertEqual(len(self.host.posts()),1)

    def test_concurrent_guide_opens_only_one_chargeable_run(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import patch
        opts = self.target("view_guide", "front", {"frames":1,"guide_generation":"single_pose_v1"})
        opts.update(action="view_guide",orientation="front",max_generation_attempts=2)
        entered, release = Event(), Event()
        create = workflow._create_run
        def delayed(*args, **kwargs):
            entered.set()
            if not release.wait(10):
                raise RuntimeError("test barrier timeout")
            return create(*args, **kwargs)
        with patch.object(workflow, "_create_run", delayed), ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(workflow.generate, opts, transport=self.host.transport)
            try:
                self.assertTrue(entered.wait(5))
                second = workflow.generate(opts, transport=self.host.transport)
                self.assertEqual(second["block_reason"], "VIEW_TARGET_BUSY", second)
            finally:
                release.set()
            ready = first.result(15)
        self.assertEqual(ready["state"], "GUIDE_IMAGE_READY", ready)
        self.assertEqual(workflow.generate(opts,transport=self.host.transport)["run_manifest"],ready["run_manifest"])
        self.assertEqual(len(self.host.posts()),1)

    def test_new_continuous_turn_pins_both_reviewed_guides_to_the_selected_video_model(self):
        opts = self.target("walk_turn", "front", {"start_orientation":"left", "frames":8})
        opts.pop("strategy")
        opts.update(request_text="gira caminando de izquierda a frente", subject=SUBJECT)
        self.register(self.original, "left")
        self.register(self.front, "front")
        self.host.scene.update(pending=True, kling_rates={
            workflow.video_models.KLING_4:"0.157", workflow.video_models.KLING_3:"0.14",
            workflow.video_models.KLING_26:"0.07", workflow.CLEANUP:"0.01"})
        result = workflow.generate(opts, transport=self.host.transport)
        self.assertEqual(result["state"], "PENDING", result)
        run = self.host.read(result)
        config = read_json(Path(run["attempts"][0]["jobs"]["primary"]["path"]) / "config.json")
        self.assertEqual(config["model"], workflow.video_models.KLING_4)
        self.assertEqual(run["request"]["continuity_policy"], "adjacent_selected_v1")
        self.assertNotEqual(config["source"]["sha256"], config["end_source"]["sha256"])
        self.assertFalse(config["input"]["end_image_same_as_start"])
        self.assertEqual(workflow.generate(opts, transport=self.host.transport)["run_manifest"], result["run_manifest"])
        self.assertEqual(len(self.host.posts()), 1)

    def test_managed_turn_uses_two_snapshots_and_resumes_raw_review_without_another_post(self):
        opts = self.target("walk_turn","front",{"start_orientation":"left","frames":8})
        opts.update(request_text="gira caminando de izquierda a frente",subject=SUBJECT)
        self.register(self.original, "left")
        self.register(self.front, "front")
        fixture = video.VideoTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.host.scene["video"] = str(fixture.video())
        result = workflow.generate(opts, transport=self.host.video_transport)
        self.assertEqual(result["state"], "RAW_REVIEW_REQUIRED", result)
        raw = self.host.read(result)
        config = read_json(Path(raw["attempts"][0]["jobs"]["primary"]["path"]) / "config.json")
        self.assertNotEqual(config["source"]["sha256"], config["end_source"]["sha256"])
        self.assertFalse(config["input"]["end_image_same_as_start"])
        self.assertEqual(workflow.generate(opts, transport=self.host.video_transport)["run_manifest"], result["run_manifest"])
        self.front.unlink()
        self.assertEqual(workflow.resume(result["run_manifest"],transport=self.host.video_transport)["state"], result["state"])
        self.assertEqual(len(self.host.posts()), 1)
        (Path(result["run_manifest"]).parent / "view-end.png").write_bytes(self.original.read_bytes())
        self.assertEqual(workflow.inspect(result["run_manifest"])["block_reason"], "VIEW_GUIDE_TAMPERED")
        self.assertEqual(len(self.host.posts()), 1)
