"""Managed run lifecycle with real OS locks, task files and the offline Node bridge."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import generic_sprite_workflow as workflow
import sprite_task_ledger as ledger
from sheet_workflow_state import encoded, run_lock, sha_file
import test_sheet_task_workflow as fixtures


class Interrupted(BaseException):
    """Bypass normal exception handling as an abruptly terminated writer would."""


def exit_before_head():
    """Exit the child after linking begin_attempt, without running either lock's cleanup."""
    write = ledger.atomic_json

    def interrupt(path, value):
        if Path(path).name == 'head.json' and value['sequence'] == 2:
            os._exit(72)
        write(path, value)

    ledger.atomic_json = interrupt
    workflow.generate(json.loads(Path(sys.argv[1]).read_bytes()), transport=lambda *_: dict(state='BLOCKED'))


class ManagedRecoveryTests(unittest.TestCase):
    def fixture(self):
        case = fixtures.ManagedWorkflowTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_creator_holds_lock_at_publication_and_bind_until_ready(self):
        case = self.fixture()
        observed = []
        bind = ledger.bind_run
        write = workflow.atomic_json

        def compete(path):
            before = path.read_bytes()
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(workflow.resume, path, transport=case.transport, poll_seconds=0).result(60)
            observed.append((result['block_reason'], before == path.read_bytes()))
            child = subprocess.run(
                [sys.executable, '-B', '-c',
                 "import sys,json,generic_sprite_workflow as g; "
                 "print(json.dumps(g.resume(sys.argv[1],transport=lambda *_:sys.exit(3),poll_seconds=0)))",
                 str(path)], cwd=Path(__file__).parent, capture_output=True, timeout=60, check=True)
            self.assertEqual(json.loads(child.stdout)['block_reason'], 'RUN_LOCKED')
            self.assertEqual(before, path.read_bytes())

        def on_write(path, value):
            write(path, value)
            if Path(path).name == 'run-manifest.json' and not observed and value.get('state') == 'INITIALIZED':
                compete(path)

        def on_bind(task, run):
            result = bind(task, run)
            compete(Path(run['manifest_path']))
            return result

        with patch.object(workflow, 'atomic_json', side_effect=on_write), patch.object(ledger, 'bind_run', side_effect=on_bind):
            created = case.generate()
        self.assertEqual(observed, [('RUN_LOCKED', True)] * 2)
        self.assertEqual(created['state'], workflow.READY, created)
        first_id = case.read(created)['attempts'][0]['jobs']['primary']['request_id']
        self.assertTrue(first_id)
        path = Path(created['run_manifest'])
        before = path.read_bytes()
        self.assertEqual(workflow.inspect(path)['state'], workflow.READY)
        self.assertEqual(workflow.resume(path, transport=case.transport)['state'], workflow.READY)
        self.assertEqual(before, path.read_bytes())
        self.assertEqual((len(case.posts()), len(case.state()['attempts'])), (1, 1))
        self.assertEqual(case.read(created)['attempts'][0]['jobs']['primary']['request_id'], first_id)

    def test_lock_loser_never_publishes_its_initial_snapshot_or_error(self):
        case = self.fixture()
        winner = b'{"writer":"winner"}\n'

        @contextmanager
        def busy(directory):
            with run_lock(directory):
                (directory / 'run-manifest.json').write_bytes(winner)
                with run_lock(directory):
                    yield

        with patch.object(workflow, 'run_lock', side_effect=busy):
            result = case.generate()
        self.assertEqual(result['block_reason'], 'RUN_LOCKED', result)
        manifest = next((case.root / 'runs').glob('*/run-manifest.json'))
        self.assertEqual(manifest.read_bytes(), winner)
        self.assertEqual(case.calls(), [])
        self.assertEqual(case.state()['runs'], {})

    def terminal(self, state, *, interrupt=False):
        case = self.fixture()
        task = case.state()
        case.task = ledger.create_task(case.root / 'limited', dict(task['authorization'], cap_usd='0.26'),
                                       list(task['targets'].values()))
        case.options.update(task_manifest=case.task['task_manifest'])
        network = fixtures.NETWORK.replace("scene.pending?'IN_QUEUE':'COMPLETED'", json.dumps(state))
        with patch.object(fixtures, 'NETWORK', network):
            if interrupt:
                with patch.object(ledger, 'release_unsubmitted', side_effect=Interrupted):
                    with self.assertRaises(Interrupted):
                        case.generate()
                path = next((case.root / 'runs').glob('*/run-manifest.json'))
                self.assertEqual(case.state()['reserved_total_usd'], '0.14')
            else:
                result = case.generate()
                self.assertEqual(result['state'], state if state != 'IN_QUEUE' else 'PENDING', result)
                path = Path(result['run_manifest'])
        return case, path

    def revise_failed(self, case, path):
        primary = next(op for op in case.state()['operations'].values() if op['kind'] == 'provider_animation')
        outcome = primary['outcomes'][-1]
        correction = dict(defect='provider:' + outcome['status'], plan='Retry after the confirmed terminal response.',
                          evidence=outcome['evidence'])
        result = workflow.revise(path, correction['plan'], correction=correction,
                                 transport=case.transport, poll_seconds=0)
        self.assertEqual(result['state'], workflow.READY, result)
        self.assertEqual((len(case.posts()), case.state()['reserved_total_usd']), (2, '0.24'))

    def test_known_failure_and_cancellation_release_only_unsent_cleanup_once(self):
        for state in ('FAILED', 'CANCELLED'):
            with self.subTest(state=state):
                case, path = self.terminal(state)
                task = case.state()
                primary, cleanup = task['operations'].values()
                self.assertEqual(task['reserved_total_usd'], '0.12')
                self.assertTrue(primary['provider_request_id'])
                self.assertEqual((primary['status'], cleanup['status']), ('committed', 'released'))
                self.assertFalse(cleanup['submission_started'])
                self.assertEqual(cleanup['release_evidence'], primary['outcomes'][-1]['evidence'])
                for _ in range(2):
                    self.assertEqual(workflow.resume(path, transport=case.transport, poll_seconds=0)['state'], state)
                self.assertEqual(case.state(), task)
                self.assertEqual(len(case.posts()), 1)
                self.revise_failed(case, path)

    def test_terminal_interruption_recovers_with_resume_or_direct_revision(self):
        for direct in (True, False):
            with self.subTest(direct_revision=direct):
                case, path = self.terminal('FAILED', interrupt=True)
                if not direct:
                    self.assertEqual(workflow.resume(path, transport=case.transport)['state'], 'FAILED')
                    self.assertEqual(case.state()['reserved_total_usd'], '0.12')
                self.revise_failed(case, path)

    def test_conflicting_terminal_evidence_or_cleanup_claim_retains_both_reservations(self):
        for conflict in ('evidence', 'claim'):
            with self.subTest(conflict=conflict):
                case, path = self.terminal('FAILED', interrupt=True)
                directory = path.parent / 'attempt-01'
                if conflict == 'evidence':
                    state = directory / 'primary' / 'job-state.json'
                    state.write_bytes(state.read_bytes() + b' ')
                else:
                    (directory / 'cleanup').mkdir()
                    (directory / 'cleanup' / 'submission.claim').write_bytes(b'{}')
                before = case.state()
                self.assertEqual(workflow.resume(path, transport=case.transport)['state'], 'BLOCKED')
                self.assertEqual(before, case.state())
                self.assertEqual(len(case.posts()), 1)

    def test_pending_and_uncertain_submissions_retain_the_full_plan(self):
        pending, _ = self.terminal('IN_QUEUE')
        self.assertEqual(pending.state()['reserved_total_usd'], '0.14')
        case = self.fixture()
        case.scene['submit_failure'] = True
        result = case.generate()
        self.assertEqual(result['state'], 'SUBMISSION_STATUS_UNKNOWN', result)
        self.assertEqual(case.state()['reserved_total_usd'], '0.14')
        self.assertEqual(len(case.posts()), 1)

    def interrupt_attempt(self, step, *, revision=False):
        case = self.fixture()
        feedback, correction = None, None
        if revision:
            result = case.generate()
            self.assertEqual(result['state'], workflow.READY, result)
            review = case.root / 'review.json'
            review.write_bytes(encoded(case.report(result)))
            rejected = workflow.record_visual_review(result['run_manifest'], review)
            self.assertEqual(rejected['state'], workflow.VISUAL_REJECTED, rejected)
            previous = next(iter(case.state()['attempts'].values()))['review']
            feedback = 'Keep the head and torso at the original scale.'
            correction = dict(defect=previous['defects'][0], plan=feedback, evidence=previous['evidence'])
        begin, save = ledger.begin_attempt, workflow.atomic_json

        def cut_begin(*args, **kwargs):
            if step == 'before_begin':
                raise Interrupted
            value = begin(*args, **kwargs)
            if step == 'after_begin':
                raise Interrupted
            return value

        def cut_manifest(path, value):
            publishing = (Path(path).name == 'run-manifest.json' and value.get('state') == 'GENERATING'
                          and len(value['attempts']) == (2 if revision else 1))
            if publishing and step == 'before_manifest':
                raise Interrupted
            save(path, value)
            if publishing and step == 'after_manifest':
                raise Interrupted

        with patch.object(ledger, 'begin_attempt', side_effect=cut_begin), patch.object(workflow, 'atomic_json', side_effect=cut_manifest):
            with self.assertRaises(Interrupted):
                if revision:
                    workflow.revise(result['run_manifest'], feedback, correction=correction, transport=case.transport)
                else:
                    case.generate()
        path = next((case.root / 'runs').glob('*/run-manifest.json'))
        return case, path, feedback, correction

    def test_attempt_and_correction_recover_each_publication_boundary(self):
        for revision in (False, True):
            for step in ('before_begin', 'after_begin', 'before_manifest', 'after_manifest'):
                with self.subTest(revision=revision, step=step):
                    case, path, feedback, correction = self.interrupt_attempt(step, revision=revision)
                    def snapshot():
                        return {p: (p.stat().st_mtime_ns, sha_file(p)) for p in case.root.rglob('*') if p.is_file()}
                    original = snapshot()
                    inspected = workflow.inspect(path)
                    self.assertEqual(snapshot(), original)
                    if step != 'after_manifest':
                        self.assertEqual(inspected['block_reason'], 'ATTEMPT_RECOVERY_REQUIRED')
                        reopened = case.generate()
                        self.assertEqual(reopened['run_manifest'], str(path))
                        self.assertEqual(reopened['block_reason'], 'ATTEMPT_RECOVERY_REQUIRED')
                        self.assertEqual(snapshot(), original)
                    calls = []

                    def stop(command, job):
                        calls.append(command)
                        return dict(state='BLOCKED', block_reason='MOCK_PRICE_STOP')

                    result = workflow.resume(path, transport=stop, poll_seconds=0)
                    self.assertEqual(result['block_reason'], 'MOCK_PRICE_STOP', result)
                    self.assertEqual(calls, ['pricing'])
                    manifest = case.read(result)
                    self.assertNotIn('pending_attempt', manifest)
                    self.assertEqual(manifest['artifact_paths'], {})
                    self.assertFalse(manifest.get('artifact_hashes'))
                    self.assertNotIn('visual_review', manifest)
                    attempt = manifest['attempts'][-1]
                    self.assertEqual((attempt['feedback'], attempt['correction']), (feedback, correction))
                    self.assertEqual(len(case.state()['attempts']), 2 if revision else 1)
                    self.assertEqual(len(case.posts()), int(revision))
                    self.assertEqual(workflow.inspect(path)['block_reason'], 'MOCK_PRICE_STOP')
                    if step == 'before_manifest':
                        ready = workflow.resume(path, transport=case.transport, poll_seconds=0)
                        self.assertEqual(ready['state'], workflow.READY, ready)
                        self.assertEqual(len(case.posts()), 2 if revision else 1)

    def test_process_exit_between_event_and_head_reuses_bound_identity(self):
        case = self.fixture()
        options = case.root / 'options.json'
        options.write_bytes(encoded(case.options))
        child = subprocess.run([sys.executable, '-B', '-c',
                                'from test_managed_run_recovery import exit_before_head; exit_before_head()', str(options)],
                               cwd=Path(__file__).parent, timeout=30, capture_output=True)
        self.assertEqual(child.returncode, 72, child.stderr.decode(errors='replace'))
        before = case.state()
        self.assertTrue(before['recovery_required'])
        self.assertEqual((len(before['attempts']), len(before['operations'])), (1, 0))
        path = next((case.root / 'runs').glob('*/run-manifest.json'))
        self.assertFalse((path.parent / 'attempt-01').exists())
        self.assertEqual(workflow.inspect(path)['block_reason'], 'ATTEMPT_RECOVERY_REQUIRED')
        self.assertEqual(case.state(), before)
        ready = workflow.resume(path, transport=case.transport, poll_seconds=0)
        self.assertEqual(ready['state'], workflow.READY, ready)
        self.assertFalse(case.state()['recovery_required'])
        self.assertEqual(list(case.state()['attempts']), list(before['attempts']))
        self.assertEqual(len(case.posts()), 1)

    def test_attempt_interruption_rejects_mismatched_identity_scope_prior_or_disk(self):
        for conflict in ('id', 'scope', 'prior', 'prompt', 'foreign', 'claim', 'missing_intent', 'missing_event',
                         'ledger_identity', 'reserved'):
            with self.subTest(conflict=conflict):
                step = 'before_begin' if conflict in ('missing_event', 'ledger_identity') else 'before_manifest'
                case, path, _, _ = self.interrupt_attempt(step)
                manifest = json.loads(path.read_bytes())
                if conflict == 'foreign':
                    (path.parent / 'attempt-02').mkdir()
                elif conflict == 'claim':
                    (path.parent / 'attempt-01' / 'submission.claim').write_bytes(b'{}')
                elif conflict == 'missing_event':
                    (path.parent / 'attempt-01').mkdir()
                elif conflict == 'ledger_identity':
                    intent = manifest['pending_attempt']
                    ledger.begin_attempt(case.task['task_manifest'], manifest['run_id'], intent['attempt_id'],
                                         intent['descriptor'], intent['max_attempts'], intent_sha256='a' * 64,
                                         raw_review_policy=intent['raw_review_policy'])
                elif conflict == 'reserved':
                    record = next(iter(case.state()['attempts'].values()))
                    op = dict(operation_id=record['attempt_id'] + ':primary', kind='provider_animation',
                              config_sha256='a' * 64, quote_sha256='b' * 64, amount_usd='0.12')
                    ledger.reserve_plan(case.task['task_manifest'], manifest['run_id'], record['attempt_id'],
                                        record['strategy_sha256'], [op])
                else:
                    if conflict == 'missing_intent':
                        manifest.pop('pending_attempt', None)
                    elif conflict == 'prior':
                        manifest['state'] = 'CANCELLED'
                    else:
                        key = dict(id='attempt_id', scope='scope_sha256', prompt='prompt')[conflict]
                        manifest.setdefault('pending_attempt', {})[key] = 'foreign'
                    path.write_bytes(encoded(manifest))
                before = path.read_bytes(), case.state()
                calls = []
                result = workflow.resume(path, transport=lambda *args: calls.append(args), poll_seconds=0)
                self.assertEqual(result['block_reason'], 'ATTEMPT_LEDGER_TAMPERED', result)
                self.assertEqual(calls, [])
                self.assertEqual(before, (path.read_bytes(), case.state()))

    def test_oversize_revision_keeps_the_previous_manifest_readable(self):
        case = self.fixture()
        result = case.generate()
        self.assertEqual(result['state'], workflow.READY, result)
        path = Path(result['run_manifest'])
        before = sha_file(path), case.state()
        correction = dict(defect='scale', plan='Preserve the original proportions.', evidence='x' * (5 * 1024 * 1024))
        blocked = workflow.revise(path, correction['plan'], correction=correction, transport=case.transport)
        self.assertEqual(blocked['block_reason'], 'TASK_SCHEMA_INVALID', blocked['block_reason'])
        self.assertEqual((sha_file(path), case.state()), before)
        self.assertEqual(workflow.inspect(path)['state'], workflow.READY)
        self.assertEqual(len(case.posts()), 1)

    def test_repeated_revision_must_match_pending_feedback_and_correction(self):
        case, path, feedback, correction = self.interrupt_attempt('before_manifest', revision=True)
        before = path.read_bytes(), case.state()
        blocked = workflow.revise(path, 'different', correction=correction, transport=case.transport)
        self.assertEqual(blocked['block_reason'], 'ATTEMPT_LEDGER_TAMPERED', blocked)
        self.assertEqual(before, (path.read_bytes(), case.state()))
        result = workflow.revise(path, feedback, correction=correction, transport=case.transport)
        self.assertEqual(result['state'], workflow.READY, result)
        self.assertEqual((len(case.posts()), len(case.state()['attempts'])), (2, 2))


if __name__ == '__main__':
    unittest.main()
