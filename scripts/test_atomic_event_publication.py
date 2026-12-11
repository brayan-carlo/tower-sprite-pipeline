"""Offline checks for interruption and concurrent publication on the real filesystem."""
from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sheet_workflow_state as workflow
import sprite_task_ledger as ledger


class InterruptedWriter:
    def __init__(self, file, interrupt):
        self.file = file
        self.interrupt = interrupt

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.file.close()

    def write(self, payload):
        self.file.write(payload[:13])
        self.file.flush()
        os.fsync(self.file.fileno())
        self.interrupt()


def intercept_event_write(manifest, interrupt):
    event = manifest.parent / 'events' / '00000001.json'
    real_open = Path.open

    def interrupted_open(path, mode='r', *args, **kwargs):
        file = real_open(path, mode, *args, **kwargs)
        if mode == 'xb' and (path == event or (
                path.parent == manifest.parent and path.name.startswith('.publish-'))):
            return InterruptedWriter(file, interrupt)
        return file

    return patch.object(Path, 'open', interrupted_open)


def child_interrupt(manifest, payload, phase):
    if phase == 'before_event':
        with intercept_event_write(manifest, lambda: os._exit(45)):
            ledger.bind_run(manifest, payload)
    elif phase == 'after_event':
        with patch.object(ledger, 'atomic_json', lambda *_: os._exit(46)):
            ledger.reserve_plan(manifest, 'r1', 'a1', payload['strategy'], [payload['operation']])
    elif phase == 'after_link':
        link = os.link

        def publish_then_exit(source, target):
            link(source, target)
            os._exit(47)

        with patch.object(os, 'link', publish_then_exit):
            ledger.bind_run(manifest, payload)


class AtomicPublicationTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='sprite-atomic-publication-')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        authorization = dict(task_id='fixture', cap_usd='2', budget_basis='fal_operational_reservations',
                             allowed_operations=['provider_animation'], evidence_ref='fixture')
        targets = [dict(target_id='sprite', source_sha256='a' * 64, action='walk', orientation='left', requirements={})]
        self.manifest = Path(ledger.create_task(self.root, authorization, targets)['task_manifest'])
        self.events = self.manifest.parent / 'events'
        self.run_payload = dict(run_id='r1', target_id='sprite', scope_sha256='b' * 64,
                                manifest_path=str(self.root / 'run.json'))

    def _interrupt_child(self, phase, payload, expected_exit):
        completed = subprocess.run(
            [sys.executable, '-B', '-c',
             'import json, sys; from pathlib import Path; from test_atomic_event_publication import child_interrupt; '
             'child_interrupt(Path(sys.argv[1]), json.loads(sys.argv[2]), sys.argv[3])',
             str(self.manifest), json.dumps(payload), phase],
            cwd=Path(__file__).resolve().parent, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(completed.returncode, expected_exit, completed.stdout + completed.stderr)

    def test_interrupted_write_never_exposes_incomplete_event(self):
        def fail_write():
            raise OSError('injected short event write')

        with intercept_event_write(self.manifest, fail_write):
            with self.assertRaisesRegex(OSError, 'short event write'):
                ledger.bind_run(self.manifest, self.run_payload)

        self.assertEqual(list(self.events.iterdir()), [])
        self.assertEqual(list(self.manifest.parent.glob('*.partial')), [])
        self.assertEqual(ledger.inspect_task(self.manifest)['sequence'], 0)
        ledger.bind_run(self.manifest, self.run_payload)
        self.assertEqual([entry.name for entry in self.events.iterdir()], ['00000001.json'])
        self.assertEqual(ledger.inspect_task(self.manifest)['sequence'], 1)

    def test_process_exit_during_write_leaves_staging_outside_events(self):
        self._interrupt_child('before_event', self.run_payload, 45)

        self.assertEqual(list(self.events.iterdir()), [])
        leftovers = list(self.manifest.parent.glob('*.partial'))
        self.assertEqual(len(leftovers), 1)
        self.assertEqual(leftovers[0].stat().st_size, 13)
        self.assertEqual(ledger.inspect_task(self.manifest)['sequence'], 0)
        ledger.bind_run(self.manifest, self.run_payload)
        self.assertEqual(ledger.inspect_task(self.manifest)['sequence'], 1)

    def test_process_exit_after_event_replays_reservation_once(self):
        ledger.bind_run(self.manifest, self.run_payload)
        descriptor = dict(route='sheet', model='fal-ai/nano-banana-2/edit', conditioning='single_source',
                          inputs=[dict(role='source', sha256='a' * 64)])
        strategy = ledger.begin_attempt(self.manifest, 'r1', 'a1', descriptor)
        operation = dict(operation_id='op1', kind='provider_animation', config_sha256='c' * 64,
                         quote_sha256='d' * 64, amount_usd='.3')
        head = self.manifest.parent / 'head.json'
        previous_head = head.read_bytes()
        self._interrupt_child('after_event', dict(strategy=strategy, operation=operation), 46)

        self.assertEqual(head.read_bytes(), previous_head)
        lagged = ledger.inspect_task(self.manifest)
        self.assertTrue(lagged['recovery_required'])
        self.assertEqual(lagged['sequence'], 3)
        self.assertEqual(lagged['reserved_total_usd'], '0.3')
        ledger.reserve_plan(self.manifest, 'r1', 'a1', strategy, [operation])
        recovered = ledger.inspect_task(self.manifest)
        self.assertFalse(recovered['recovery_required'])
        self.assertEqual(recovered['sequence'], 3)
        self.assertEqual(recovered['reserved_total_usd'], '0.3')

    def test_process_exit_immediately_after_link_keeps_complete_event(self):
        self._interrupt_child('after_link', self.run_payload, 47)

        event = self.events / '00000001.json'
        self.assertEqual(list(self.events.iterdir()), [event])
        self.assertEqual(json.loads(event.read_bytes())['kind'], 'bind_run')
        self.assertTrue(ledger.inspect_task(self.manifest)['recovery_required'])
        ledger.bind_run(self.manifest, self.run_payload)
        state = ledger.inspect_task(self.manifest)
        self.assertEqual(state['sequence'], 1)
        self.assertFalse(state['recovery_required'])

    def test_known_corrupt_final_event_stays_blocked(self):
        event = self.events / '00000001.json'
        event.write_bytes(b'{')
        for operation in (lambda: ledger.inspect_task(self.manifest),
                          lambda: ledger.bind_run(self.manifest, self.run_payload)):
            with self.assertRaisesRegex(workflow.WorkflowError, '^TASK_JOURNAL_CORRUPT$'):
                operation()
        self.assertEqual(event.read_bytes(), b'{')

    def _publish_concurrently(self, path, first, second):
        gate = Barrier(2)
        real_link = os.link
        real_open = Path.open

        def competing_link(source, target):
            gate.wait(timeout=10)
            return real_link(source, target)

        def competing_open(open_path, mode='r', *args, **kwargs):
            if open_path == path and mode == 'xb':
                gate.wait(timeout=10)
            return real_open(open_path, mode, *args, **kwargs)

        def publish(payload):
            try:
                return workflow.new_or_identical(path, payload)
            except (OSError, workflow.WorkflowError) as error:
                return getattr(error, 'code', type(error).__name__)

        with patch.object(os, 'link', competing_link), patch.object(Path, 'open', competing_open):
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = [executor.submit(publish, payload) for payload in (first, second)]
                return [result.result(timeout=15) for result in results]

    def test_concurrent_identical_publications_both_succeed(self):
        path = self.root / 'immutable.json'
        payload = b'complete immutable contents'
        self.assertEqual(self._publish_concurrently(path, payload, payload), [None, None])
        self.assertEqual(path.read_bytes(), payload)

    def test_concurrent_conflicting_publication_preserves_only_winner(self):
        path = self.root / 'immutable.json'
        payloads = [b'first intact payload', b'second intact payload']
        results = self._publish_concurrently(path, *payloads)
        self.assertCountEqual(results, [None, 'OUTPUT_CONFLICT'])
        self.assertEqual(path.read_bytes(), payloads[results.index(None)])

    def test_symlink_conflicts_even_if_its_target_is_missing(self):
        source = self.root / 'source.json'
        source.write_bytes(b'existing payload')
        output = self.root / 'immutable.json'
        try:
            output.symlink_to(source)
        except (NotImplementedError, OSError) as error:
            self.skipTest(f'symlink creation unavailable: {error}')
        with self.assertRaisesRegex(workflow.WorkflowError, '^OUTPUT_CONFLICT$'):
            workflow.new_or_identical(output, source.read_bytes())
        source.unlink()
        with self.assertRaisesRegex(workflow.WorkflowError, '^OUTPUT_CONFLICT$'):
            workflow.new_or_identical(output, b'must not create source')
        self.assertTrue(output.is_symlink())
        self.assertFalse(source.exists())

    def test_dangling_link_is_rejected_before_opening_output(self):
        path = self.root / 'immutable.json'
        with patch.object(Path, 'is_symlink', lambda candidate: candidate == path):
            with self.assertRaisesRegex(workflow.WorkflowError, '^OUTPUT_CONFLICT$'):
                workflow.new_or_identical(path, b'complete payload')
        self.assertFalse(path.exists())

    def test_directory_at_final_path_is_a_conflict(self):
        path = self.root / 'immutable.json'
        path.mkdir()
        with self.assertRaisesRegex(workflow.WorkflowError, '^OUTPUT_CONFLICT$'):
            workflow.new_or_identical(path, b'complete payload')
        self.assertTrue(path.is_dir())

    def test_unsupported_atomic_link_leaves_final_absent(self):
        path = self.root / 'immutable.json'
        for reason in (errno.EXDEV, errno.ENOTSUP):
            with self.subTest(reason=reason):
                with patch.object(os, 'link', side_effect=OSError(reason, os.strerror(reason))):
                    with self.assertRaises(OSError) as raised:
                        workflow.new_or_identical(path, b'complete payload')
                self.assertEqual(raised.exception.errno, reason)
                self.assertFalse(path.exists())
                self.assertEqual(list(self.root.glob('*.partial')), [])


if __name__ == '__main__':
    unittest.main()
