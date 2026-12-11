"""Tests use the production ledger and Node transport with offline network responses."""
import json
from pathlib import Path
import unittest

import background_provider as provider
from sheet_workflow_state import scope_sha
import test_sheet_task_workflow as managed
import test_sheet_video as video


class BackgroundProviderTests(unittest.TestCase):
    def setUp(self):
        self.host = managed.ManagedWorkflowTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.map = self.host.root / 'map.png'
        self.map.write_bytes(self.host.source.read_bytes())
        layer = provider.layer_scope(self.map, 'crow')
        self.task = managed.ledger.create_task(
            self.host.root / 'background-tasks', self.host.state()['authorization'],
            [dict(target_id='crow', source_sha256=managed.sha_file(self.host.source),
                  action='fly', orientation='right',
                  requirements=dict(background_layer_scope=layer, frames=8, loop=True))],
        )
        self.options = dict(source=str(self.host.source), map_path=str(self.map), layer_id='crow', strategy='video',
                            orientation='right', description='Dark painted wings, short pointed beak.',
                            task_manifest=self.task['task_manifest'], target_id='crow',
                            workspace_root=self.host.root / 'background-runs', ffmpeg_exe=str(video.FFMPEG))

    def prepare(self):
        result = provider.prepare(self.options)
        self.assertEqual(result['state'], 'INITIALIZED', result)
        return result['run_manifest']

    def snapshot(self):
        return managed.ledger.inspect_task(self.task['task_manifest'])

    def test_prepare_reuses_exact_run_and_quote_cannot_reserve_or_start_attempt(self):
        run = self.prepare()
        self.assertEqual(self.prepare(), run)
        before = self.snapshot()
        result = provider.quote(run, transport=self.host.transport)
        self.assertEqual(result['state'], 'PRICED', result)
        self.assertEqual(result['estimated_total_usd'], '0.62')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.host.posts(), [])

    def test_one_shot_layer_keeps_its_final_pose_and_reopens_a_historical_loop(self):
        previous = self.prepare()
        old = provider._load(previous)[1]['request']
        self.assertEqual(provider.prepare(self.options | dict(loop=True))['run_manifest'], previous)
        self.assertEqual(scope_sha([old['motion_profile'], provider.prompt(old)]),
                         'a75905d512653e70595914e83cde0b58072d8517311d0b422e872712fd261278')
        scope = provider.layer_scope(self.map, 'arm')
        target = dict(target_id='arm', source_sha256=managed.sha_file(self.host.source),
                      action='hit', orientation='left', requirements=dict(background_layer_scope=scope))
        task = managed.ledger.create_task(self.host.root / 'arm-task', self.host.state()['authorization'], [target])
        motion = dict(subject='an arm mounted to a fixed pin', anchors=['pin width', 'arm length'],
                      phases=['Hold the arm at rest.', 'Advance to one impact.', 'Settle in the lowered pose.'])
        options = self.options | dict(task_manifest=task['task_manifest'], target_id='arm', layer_id='arm',
                                      action='hit', orientation='left', loop=False, strategy='continuity',
                                      description='The fixed pin holds the arm through its strike.', motion=motion)
        result = provider.prepare(options, transport=self.host.transport)
        self.assertEqual(result['state'], 'INITIALIZED', result)
        path = result['run_manifest']
        request = provider._load(path)[1]['request']
        self.assertIs(request['loop'], False)
        profile = request['motion_profile']
        self.assertEqual([(p['id'], p['description']) for p in profile['phases']],
                         list(zip(('start', 'accent', 'finish'), motion['phases'])))
        self.assertIn('finish', {check['id'] for check in profile['checks']})
        self.assertNotIn('loop', {check['id'] for check in profile['checks']})
        self.host.scene['pending'] = True
        self.assertEqual(provider.start(path, transport=self.host.transport, poll_seconds=0)['state'], 'PENDING')
        submitted = json.loads((Path(path).parent / 'attempt-01/primary/config.json').read_text())['input']
        self.assertIs(submitted['end_image_same_as_start'], False)
        self.assertIn(motion['phases'][-1], submitted['prompt'])
        self.assertNotIn('Return to the start pose', submitted['prompt'])
        self.assertEqual(provider.prepare(options, transport=self.host.transport)['run_manifest'], path)
        self.assertEqual(len(self.host.posts()), 1)
        bird = old | dict(loop=False)
        self.assertEqual(provider._profile(bird)['phases'][-1]['id'], 'finish')
        self.assertIn('final wing position', provider.prompt(bird))

    def test_changed_map_blocks_run_before_provider_traffic(self):
        run = self.prepare()
        self.map.write_bytes(b'changed map')
        result = provider.start(run, transport=self.host.transport, poll_seconds=0)
        self.assertEqual(result['block_reason'], 'BACKGROUND_LAYER_SCOPE_MISMATCH', result)
        self.assertEqual(self.host.calls(), [])

    def test_moved_map_cannot_start_an_unsubmitted_run(self):
        run = self.prepare()
        self.map.rename(self.map.with_name('moved.png'))
        result = provider.start(run, transport=self.host.transport, poll_seconds=0)
        self.assertEqual(result['block_reason'], 'BACKGROUND_LAYER_SCOPE_MISMATCH', result)
        self.assertEqual(self.host.calls(), [])

    def test_moved_map_reuses_known_id_and_verified_snapshot(self):
        run = self.prepare()
        fixture = video.VideoTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.host.scene.update(pending=True, video=str(fixture.video()))
        pending = provider.start(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(pending['state'], 'PENDING', pending)
        self.map.rename(self.map.with_name('moved.png'))
        snapshot = Path(run).parent / provider.MAP_SNAPSHOT
        verified_bytes = snapshot.read_bytes()
        snapshot.write_bytes(b'altered snapshot')
        before = len(self.host.calls())
        blocked = provider.resume(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(blocked['block_reason'], 'BACKGROUND_LAYER_SCOPE_MISMATCH', blocked)
        self.assertEqual(len(self.host.calls()), before)
        snapshot.write_bytes(verified_bytes)
        self.host.scene['pending'] = False
        before = len(self.host.calls())
        review = provider.resume(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(review['state'], 'RAW_REVIEW_REQUIRED', review)
        recovered_calls = self.host.calls()[before:]
        self.assertTrue(any('/status?' in call['url'] for call in recovered_calls))
        self.assertTrue(all(call['method'] == 'GET' and call['command'] == 'execute'
                            for call in recovered_calls))
        self.assertEqual(len(self.host.posts()), 1)
        self.assertEqual(self.snapshot()['reserved_total_usd'], '0.62')
        self.map.write_bytes(b'replacement in original location')
        self.assertEqual(provider.resume(run, transport=self.host.video_transport, poll_seconds=0)['state'],
                         'RAW_REVIEW_REQUIRED')
        self.assertEqual(len(self.host.posts()), 1)

    def test_pending_request_resumes_without_resubmission_and_stops_for_raw_review(self):
        run = self.prepare()
        fixture = video.VideoTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.host.scene.update(pending=True, video=str(fixture.video()))
        pending = provider.start(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(pending['state'], 'PENDING', pending)
        self.assertEqual(self.snapshot()['reserved_total_usd'], '0.62')
        self.host.scene['pending'] = False
        review = provider.resume(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(review['state'], 'RAW_REVIEW_REQUIRED', review)
        self.assertEqual(provider.resume(run, transport=self.host.video_transport,
                                         poll_seconds=0)['state'], 'RAW_REVIEW_REQUIRED')
        self.assertEqual(len(self.host.posts()), 1)
        self.assertTrue(Path(review['raw_review']['raw_path']).is_file())

        raw = review['raw_review']
        indices = raw['frame_indices']
        report = dict(target_sha256=raw['target_sha256'], decision='pass',
                      phases=dict(zip(raw['phases'], [indices[0], indices[3], indices[-1]])),
                      anchors={name: 'Compared this visible test anchor at phase endpoints.'
                               for name in raw['scale_anchors']},
                      checks={name: dict(status='pass', frames=indices,
                                         notes='Inspected all chosen fixture frames for this check.')
                              for name in raw['checks']})
        path = self.host.root / 'raw-observations.json'
        path.write_bytes(managed.encoded(report))
        approved = provider.review_raw(run, path)
        self.assertEqual(approved['state'], 'RAW_APPROVED', approved)
        self.assertEqual(len(self.host.posts()), 1)
        finished = provider.resume(run, transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(finished['state'], 'READY_FOR_VISUAL_REVIEW', finished)
        self.assertEqual(len(finished['artifact_paths']['frames']), 8)
        self.assertEqual(len(self.host.posts()), 2)
        self.assertEqual(self.snapshot()['reserved_total_usd'], '0.62')

    def test_unknown_result_preserves_single_submission(self):
        run = self.prepare()
        self.host.scene['submit_failure'] = True
        for call in (provider.start, provider.resume):
            result = call(run, transport=self.host.video_transport, poll_seconds=0)
            self.assertEqual(result['state'], 'SUBMISSION_STATUS_UNKNOWN', result)
            self.assertEqual(self.snapshot()['reserved_total_usd'], '0.62')
        self.assertEqual(len(self.host.posts()), 1)

    def test_requested_flag_action_is_kept_in_the_target_and_submitted_prompt(self):
        scope = provider.layer_scope(self.map, 'flag')
        task = managed.ledger.create_task(
            self.host.root / 'flag-task', self.host.state()['authorization'],
            [dict(target_id='flag', source_sha256=managed.sha_file(self.host.source),
                  action='sway', orientation='front', requirements=dict(background_layer_scope=scope))],
        )
        prepared = provider.prepare(self.options | dict(
            task_manifest=task['task_manifest'], target_id='flag', layer_id='flag',
            action='sway', orientation='front', description='Dark canvas with a hand-painted brass emblem.',
            motion=dict(subject='a pennant tied to a fixed pole', anchors=['mounting rings', 'brass emblem'],
                        phases=['Begin at rest.', 'Let fabric bow right in the gust.', 'Let it return to rest.']),
        ))
        self.assertEqual(prepared['state'], 'INITIALIZED', prepared)
        self.host.scene['pending'] = True
        started = provider.start(prepared['run_manifest'], transport=self.host.video_transport, poll_seconds=0)
        self.assertEqual(started['state'], 'PENDING', started)
        run_path = Path(prepared['run_manifest'])
        request = json.loads(run_path.read_text())['request']
        self.assertEqual(request['action'], 'sway')
        self.assertEqual(scope_sha([request['motion_profile'], provider.prompt(request)]),
                         '007ff36547ad15bbeaf0353ffe5da229efa97bffa7da0c1b0b3b8ca64a1648d3')
        submitted = json.loads((run_path.parent / 'attempt-01/primary/config.json').read_text())
        self.assertIn('pennant tied to a fixed pole', submitted['input']['prompt'])
        self.assertIn('Let fabric bow right in the gust.', submitted['input']['prompt'])
        self.assertNotIn('wingbeat', submitted['input']['prompt'])


if __name__ == '__main__':
    unittest.main()
