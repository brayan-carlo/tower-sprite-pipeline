"""Exercise model selection and the normal managed provider boundary without network access."""
from pathlib import Path
import unittest

import background_provider as background
import generic_sprite_workflow as workflow
import test_sheet_task_workflow as managed
import test_sheet_video as videos


K4 = 'kling/v4/image-to-video'
K3 = 'fal-ai/kling-video/v3/pro/image-to-video'
K26 = 'fal-ai/kling-video/v2.6/pro/image-to-video'
RATES = {K4: '0.157', K3: '0.14', K26: '0.07', workflow.CLEANUP: '0.01'}
SUBJECT = dict(anatomy='other', description='A moth with two pale antennae and four marked wings.',
               scale_anchors=['head width', 'distance between wing roots'])


class ContinuityRoutingTests(unittest.TestCase):
    def setUp(self):
        self.host = managed.ManagedWorkflowTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.options = {k: v for k, v in self.host.options.items()
                        if k not in ('strategy', 'max_cost_usd', 'task_manifest')}
        self.options.update(action='fly', subject=SUBJECT, ffmpeg_exe=str(videos.FFMPEG))
        self.host.scene.update(kling_rates=RATES, cleanup_price='0.01', pending=True)

    def task(self, cap):
        original = self.host.state()
        auth = dict(original['authorization'], cap_usd=cap)
        target = next(iter(original['targets'].values())) | dict(action='fly')
        return managed.ledger.create_task(self.host.root / 'moth-tasks', auth, [target])['task_manifest']

    def test_default_selects_an_affordable_clip_with_continuity_and_resumes_its_model(self):
        for cap, expected in [('2', K4), ('0.85', K3), ('0.43', K26)]:
            with self.subTest(cap=cap):
                options = self.options | dict(task_manifest=self.task(cap))
                result = workflow.generate(options, transport=self.host.transport)
                self.assertEqual(result['state'], 'PENDING', result)
                manifest = self.host.read(result)
                self.assertEqual(manifest['request']['video_model'], expected)
                self.assertEqual(manifest['request']['continuity_policy'], 'adjacent_selected_v1')
                self.assertEqual(manifest['request']['motion_profile']['schema'], 'continuous_motion_v1')
                before = len(self.host.posts())
                prior_calls = self.host.calls()
                reopened = workflow.generate(options, transport=self.host.transport)
                self.assertEqual(reopened['run_manifest'], result['run_manifest'], reopened)
                self.assertEqual(self.host.calls(), prior_calls)
                resumed = workflow.resume(result['run_manifest'], transport=self.host.transport, poll_seconds=0)
                self.assertEqual(resumed['state'], 'PENDING', resumed)
                self.assertEqual(len(self.host.posts()), before)

    def test_insufficient_shared_budget_stops_before_an_attempt(self):
        task = self.task('0.42')
        result = workflow.generate(self.options | dict(task_manifest=task), transport=self.host.transport)
        self.assertEqual(result['block_reason'], 'TASK_BUDGET_EXCEEDED', result)
        self.assertEqual(self.host.posts(), [])
        self.assertFalse(managed.ledger.inspect_task(task)['attempts'])

    def test_implicit_reopen_preserves_older_unprofiled_request_without_a_second_submission(self):
        for prior_strategy in ('auto', 'video'):
            with self.subTest(strategy=prior_strategy):
                old_subject = dict(anatomy='other', description='A moth with four marked wings.')
                options = self.options | dict(subject=old_subject, task_manifest=self.task('2'))
                first = workflow.generate(options | dict(strategy=prior_strategy), transport=self.host.transport)
                self.assertEqual(first['state'], 'PENDING', first)
                calls = len(self.host.posts())
                reopened = workflow.generate(options, transport=self.host.transport)
                self.assertEqual(reopened['state'], 'PENDING', reopened)
                self.assertEqual(reopened['run_manifest'], first['run_manifest'])
                self.assertEqual(len(self.host.posts()), calls)

    def test_creature_clip_reaches_assembly_only_after_reviewing_the_sampled_transitions(self):
        source = videos.VideoTests()
        source.setUp()
        self.addCleanup(source.tearDown)
        self.host.scene.update(pending=False, video=str(source.video()))
        options = self.options | dict(task_manifest=self.task('2'))
        pending = workflow.generate(options, transport=self.host.video_transport)
        self.assertEqual(pending['state'], 'RAW_REVIEW_REQUIRED', pending)
        raw = pending['raw_review']
        indices = raw['frame_indices']
        self.assertEqual(len(raw['continuity']['pairs']), len(indices))
        report = dict(target_sha256=raw['target_sha256'], decision='pass',
                      phases=dict(zip(raw['phases'], (indices[0], indices[len(indices)//2], indices[-1]))),
                      checks={key:dict(status='pass', frames=indices, notes='Compared each marked synthetic pose.')
                              for key in raw['checks']},
                      anchors={key:'Compared both ends of the same fixture segment.' for key in raw['scale_anchors']})
        path = self.host.root / 'review.json'
        path.write_bytes(managed.encoded(report))
        self.assertEqual(workflow.review_raw(pending['run_manifest'], path)['block_reason'], 'RAW_CONTINUITY_INCOMPLETE')
        self.assertEqual(len(self.host.posts()), 1)
        report['transitions'] = [dict(frames=pair, identity='The pale stripe keeps the same contour.',
                                      support='The base stays aligned with the fixture body.',
                                      camera='The fixed gray field stays in place.',
                                      phase='The patch advances in the selected cycle.')
                                 for pair in raw['continuity']['pairs']]
        path.write_bytes(managed.encoded(report))
        self.assertEqual(workflow.review_raw(pending['run_manifest'], path)['state'], 'RAW_APPROVED')
        ready = workflow.resume(pending['run_manifest'], transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(ready['state'], workflow.READY, ready)
        self.assertEqual(len(self.host.posts()), 2)
        self.assertTrue(all(Path(file).is_file() for file in ready['artifact_paths'].values()
                            if isinstance(file, str)))

    def test_map_layer_quotes_selected_model_and_reopens_without_an_extra_purchase(self):
        scope = background.layer_scope(self.host.source, 'pennant')
        target = dict(target_id='pennant', action='sway', orientation='left',
                      source_sha256=managed.sha_file(self.host.source),
                      requirements=dict(background_layer_scope=scope, frames=8))
        auth = self.host.state()['authorization'] | dict(cap_usd='2')
        task = managed.ledger.create_task(self.host.root / 'map-task', auth, [target])['task_manifest']
        opts = dict(source=str(self.host.source), action='sway', orientation='left', frames=8,
                    workspace_root=str(self.host.root / 'layers'), map_path=str(self.host.source),
                    layer_id='pennant', target_id='pennant', task_manifest=task,
                    description='The pale pennant is attached to the top of the pole.',
                    motion=dict(subject='pale pennant',anchors=['pole top','sewn edge'],
                                phases=['fabric hangs','edge moves outward','fabric returns']))
        prepared = background.prepare(opts, transport=self.host.transport)
        self.assertEqual(prepared['state'], 'INITIALIZED', prepared)
        path = prepared['run_manifest']
        self.assertEqual(self.host.read(prepared)['request']['video_model'], K4)
        self.assertEqual(background.quote(path, transport=self.host.transport)['estimated_total_usd'], '0.952')
        self.assertEqual(self.host.posts(), [])
        pending = background.start(path, transport=self.host.transport, poll_seconds=0)
        self.assertEqual(pending['state'], 'PENDING', pending)
        self.assertEqual(background.prepare(opts, transport=self.host.transport)['run_manifest'], path)
        self.assertEqual(len(self.host.posts()), 1)

    def test_explicit_sheet_and_still_guides_keep_their_format(self):
        base = self.options | dict(subject=None)
        sheet, _ = workflow._options(base | dict(strategy='sheet'))
        self.assertEqual(sheet['request']['route'], 'sheet')
        guide, _ = workflow._options(base | dict(action='view_guide'))
        self.assertEqual(guide['request']['guide_generation'], 'single_pose_v1')
        self.assertNotIn('continuity_policy', guide['request'])


if __name__ == '__main__':
    unittest.main()
