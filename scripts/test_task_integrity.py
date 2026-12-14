"""Offline bounds and dispatch tests on real task files, including legacy replay."""
import hashlib
import json
from pathlib import Path
import unittest

import sprite_task_ledger as ledger
from sheet_workflow_state import encoded
import test_sprite_task_ledger as fixtures


LIMIT = 5 * 1024 * 1024


def next_event(manifest, kind, payload):
    head = json.loads((Path(manifest).parent / 'head.json').read_bytes())
    content = dict(sequence=head['sequence'] + 1, previous_sha256=head['event_sha256'],
                   kind=kind, payload=payload)
    return dict(content, sha256=hashlib.sha256(encoded(content)).hexdigest())


def append_legacy_review(manifest, **fields):
    """Create an already signed, pre-fix event without calling the current writer."""
    root = Path(manifest).parent
    payload = dict(decision='pass', defects=[], evidence='legacy fixture', **fields)
    event = next_event(manifest, 'record_review', payload)
    (root / 'events' / f"{event['sequence']:08d}.json").write_bytes(encoded(event))
    head = json.loads((root / 'head.json').read_bytes())
    head.update(sequence=event['sequence'], event_sha256=event['sha256'])
    (root / 'head.json').write_bytes(encoded(head))


class JournalTests(unittest.TestCase):
    def fixture(self, cls=fixtures.LedgerTests):
        case = cls()
        case.setUp()
        self.addCleanup(case.doCleanups)
        return case

    def test_task_exact_limit_and_one_extra_byte_before_creating_any_output(self):
        case = self.fixture()
        manifest = json.loads(Path(case.manifest).read_bytes())
        requirements = manifest['targets']['wolf']['requirements']
        requirements['notes'] = 'ñ'
        requirements['notes'] += 'x' * (LIMIT - len(encoded(manifest)))
        targets = list(manifest['targets'].values())
        task = ledger.create_task(case.root, manifest['authorization'], targets)
        self.assertEqual(Path(task['task_manifest']).stat().st_size, LIMIT)
        self.assertEqual(ledger.inspect_task(task['task_manifest'])['sequence'], 0)
        before = set(case.root.iterdir())
        requirements['notes'] += 'x'
        case.blocked('TASK_SCHEMA_INVALID', ledger.create_task, case.root, manifest['authorization'], targets)
        self.assertEqual(set(case.root.iterdir()), before)

    def test_review_exact_limit_and_plus_one_preserve_orphan_head_and_balance(self):
        case = self.fixture()
        case.prepare()
        head = Path(case.manifest).parent / 'head.json'
        previous = head.read_bytes()
        case.reserve()
        payload = dict(run_id='r1', attempt_id='a1', decision='reject', defects=['ñ' * 2048] * 1276,
                       evidence='review')
        event = next_event(case.manifest, 'record_review', payload)
        remaining = LIMIT - len(encoded(event))
        self.assertTrue(0 < remaining < 4090, remaining)
        payload['evidence'] += 'x' * remaining
        head.write_bytes(previous)  # Simulate a crash immediately after the reservation was linked.
        before = case.history_files()
        case.blocked('TASK_SCHEMA_INVALID', ledger.record_review, case.manifest,
                     **dict(payload, evidence=payload['evidence'] + 'x'))
        self.assertEqual(before, case.history_files())
        state = ledger.inspect_task(case.manifest)
        self.assertEqual((state['reserved_total_usd'], state['recovery_required']), ('0.3', True))
        ledger.record_review(case.manifest, **payload)
        self.assertEqual(max((head.parent / 'events').iterdir()).stat().st_size, LIMIT)
        self.assertEqual(ledger.inspect_task(case.manifest)['reserved_total_usd'], '0.3')

    def test_multibyte_import_exact_limit_and_one_extra_byte_preserve_existing_balance(self):
        case = self.fixture()
        case.prepare()
        case.reserve()
        entries = [dict(import_id=str(i) + 'ñ' * 4090, provider_request_id=str(i),
                        target_id='wolf', kind='provider_animation', source_sha256=fixtures.H,
                        config_sha256=fixtures.C, evidence_sha256=fixtures.Q, amount_usd='0.001',
                        uncertain=False) for i in range(256)]
        event = next_event(case.manifest, 'import_reservations', dict(entries=entries))
        count, extra = divmod(LIMIT - len(encoded(event)), 3)
        for index, entry in enumerate(entries):
            entry['provider_request_id'] += '経' * (count // len(entries) + int(index < count % len(entries)))
        entries[-1]['provider_request_id'] += 'x' * (extra + 1)
        self.assertEqual(len(encoded(event)), LIMIT + 1)
        before = case.history_files()
        case.blocked('TASK_SCHEMA_INVALID', ledger.import_reservations, case.manifest, entries)
        self.assertEqual(before, case.history_files())
        self.assertEqual(ledger.inspect_task(case.manifest)['reserved_total_usd'], '0.3')
        entries[-1]['provider_request_id'] = entries[-1]['provider_request_id'][:-1]
        ledger.import_reservations(case.manifest, entries)
        self.assertEqual(max((Path(case.manifest).parent / 'events').iterdir()).stat().st_size, LIMIT)
        self.assertEqual(ledger.inspect_task(case.manifest)['reserved_total_usd'], '0.556')

    def test_dispatch_rejects_ambiguous_ids_and_decisions_without_any_write(self):
        for cls in (fixtures.RegionalLedgerTests, fixtures.EndpointLedgerTests):
            case = self.fixture(cls)
            ctx = case.ready() if cls is fixtures.RegionalLedgerTests else case.setup_endpoint()
            operation = ctx['ops'][0]['operation_id']
            before = fixtures.LedgerTests.history_files(case)
            case.blocked('TASK_PARENT_OPERATION_INCOMPLETE', ledger.record_review,
                         case.manifest, ctx['run'], ctx['aid'], 'pass', [], 'no completed work')
            for wrap in (' {}', '{} '):
                for key in ('run_id', 'attempt_id', 'decision', 'operation_id'):
                    with self.subTest(branch=cls.__name__, wrap=wrap, field=key):
                        if key == 'operation_id':
                            case.blocked('TASK_SCHEMA_INVALID', ledger.mark_submission,
                                         case.manifest, wrap.format(operation))
                        else:
                            fields = dict(run_id=ctx['run'], attempt_id=ctx['aid'], decision='pass')
                            fields[key] = wrap.format(fields[key])
                            case.blocked('TASK_SCHEMA_INVALID', ledger.record_review, case.manifest,
                                         **fields, defects=[], evidence='no completed work')
                        self.assertEqual(before, fixtures.LedgerTests.history_files(case))

    def test_replay_checks_the_correct_branch_without_rewriting_signed_bytes(self):
        for cls in (fixtures.RegionalLedgerTests, fixtures.EndpointLedgerTests):
            case = self.fixture(cls)
            ctx = case.ready() if cls is fixtures.RegionalLedgerTests else case.setup_endpoint()
            append_legacy_review(case.manifest, run_id=ctx['run'] + ' ', attempt_id=ctx['aid'])
            before = fixtures.LedgerTests.history_files(case)
            case.blocked('TASK_JOURNAL_CORRUPT', ledger.inspect_task, case.manifest)
            self.assertEqual(before, fixtures.LedgerTests.history_files(case))

    def test_names_entering_the_journal_and_terminal_status_must_be_canonical(self):
        case = self.fixture()
        case.blocked('TASK_SCHEMA_INVALID', case.run_bind, 'r1 ')
        case.run_bind()
        case.blocked('TASK_SCHEMA_INVALID', case.attempt, attempt=' a1')
        case.strategy = case.attempt()
        case.blocked('TASK_SCHEMA_INVALID', case.reserve, [case.op(name='op1 ')])
        case.reserve()
        ledger.mark_submission(case.manifest, 'op1')
        before = case.history_files()
        case.blocked('TASK_SCHEMA_INVALID', ledger.record_outcome, case.manifest, 'op1',
                     dict(status='failed ', provider_request_id='known', evidence='test'))
        self.assertEqual(before, case.history_files())

    def test_safe_legacy_generic_review_is_still_readable_with_original_hash(self):
        case = self.fixture()
        case.prepare()
        append_legacy_review(case.manifest, run_id='r1 ', attempt_id=' a1')
        before = case.history_files()
        attempt = next(iter(ledger.inspect_task(case.manifest)['attempts'].values()))
        self.assertEqual(attempt['review']['decision'], 'pass')
        self.assertEqual(before, case.history_files())


if __name__ == '__main__':
    unittest.main()
