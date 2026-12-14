"""Regression tests for read-only intent, view planning, cadence and source evidence."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import generic_sprite_workflow as workflow
import test_sheet_task_workflow as fixtures
from test_continuity_routing import RATES, K4, K3

VIEWS = ['front', 'back', 'left', 'right', 'front_left', 'front_right', 'back_left', 'back_right']


class RequestPolicyTests(unittest.TestCase):
    def setUp(self):
        self.host = fixtures.ManagedWorkflowTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.options = self.host.options | dict(strategy='continuity', subject=fixtures.WALK_SUBJECT)
        self.calls = []

    def rates(self, command, directory):
        self.calls.append((command, directory))
        if directory is not None or command != 'video-rates':
            self.fail(f'Unexpected transport {command}')
        return dict(state='PRICED', rates=RATES)

    def test_quote_precedes_reuse_and_never_reserves_or_sends(self):
        before = self.host.state()
        with patch.object(workflow, '_reopen_before_profile_upgrade', side_effect=AssertionError('reopen')):
            for text in ('camina a la izquierda. Solo cotizá, no generes todavía',
                         'walk left, quote it first', 'walk left, price only', 'walk left, just get a quote'):
                result = workflow.generate(self.options | dict(strategy=None, request_text=text), transport=self.rates)
                self.assertEqual(result['state'], 'QUOTED', result)
                self.assertEqual(result['total_estimate_usd'], '0.952')
                self.assertEqual(result['task_budget']['available_estimate_usd'], '1')
                self.assertFalse(result['delivery_allowed'])
        self.assertEqual(self.calls, [('video-rates', None)]*4)
        self.assertEqual(before, self.host.state())
        self.assertFalse(Path(self.options['workspace_root']).exists())

    def test_explicit_local_and_negative_requests_win_even_with_active_task(self):
        for field, message, expected in [
            ('request_text','camina a la izquierda, sin gastar dinero y sin FAL','LOCAL_ONLY'),
            ('request_text','walk left, quote only, no fal.ai','LOCAL_ONLY'),
            ('description','Run offline without using FAL','LOCAL_ONLY'),
            ('request_text','camina hacia la izquierda, no generes todavía','GENERATION_SUPPRESSED'),
            ('action','walk left, do not generate yet','GENERATION_SUPPRESSED'),
            ('request_text','walk left, without spending money','GENERATION_SUPPRESSED'),
        ]:
            with self.subTest(message=message):
                result = workflow.generate(self.options | {field:message}, transport=self.rates)
                self.assertEqual(result['state'], expected, result)
        self.assertEqual(workflow.quote({'request_text':'solo cotizá sin FAL'}, transport=self.rates)['state'], 'LOCAL_ONLY')
        self.assertEqual(self.calls, [])
        self.assertFalse(self.host.state()['attempts'])

    def test_quote_command_has_no_image_dependency_and_reports_real_budget_fit(self):
        with patch.object(workflow,'_transport',self.rates):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = workflow.main(['quote','--request','walk left','--max-cost-usd','0.85'])
            result = json.loads(output.getvalue())
        self.assertEqual(status,0)
        self.assertEqual(result['model'],K3)
        self.assertEqual((result['primary_estimate_usd'], result['cleanup_estimate_usd'], result['total_estimate_usd']),
                         ('0.84','0.01','0.85'))
        self.assertTrue(result['fits_budget'])
        explicit = workflow.quote(dict(video_model='kling-4',max_cost_usd=0.4),transport=self.rates)
        self.assertFalse(explicit['fits_budget'])
        self.assertEqual(explicit['model'],K4)
        for response in ({'state':'PRICED','rates':{}}, {'state':'BLOCKED'}, {'state':'KEY_SETUP_REQUIRED'}):
            with self.subTest(response=response):
                pending = workflow.quote({},transport=lambda *_:response)
                self.assertEqual(pending['state'],'QUOTE_PENDING')
                self.assertNotIn('total_estimate_usd',pending)

    def test_explicit_sheet_h3_and_batch_estimates(self):
        def read(command, directory):
            self.assertIsNone(directory)
            model, price = {'sheet-rates':(workflow.NANO, '0.12'), 'h3-rates':(workflow.H3,'0.02')}[command]
            return dict(state='PRICED', rates={model:price, workflow.CLEANUP:'0.01'})
        for choice in (dict(strategy='sheet'), dict(strategy='video'), dict(video_model='h3')):
            self.assertEqual(workflow.quote(choice, transport=read)['total_estimate_usd'], '0.13')
        batch = workflow.quote(dict(request_text='walk in eight directions', max_cost_usd=4), transport=self.rates)
        self.assertEqual(len(batch['clips']),8)
        self.assertEqual(batch['total_estimate_usd'],'3.44')
        self.assertTrue(batch['fits_budget'])
        self.assertEqual(self.calls,[('video-rates',None)])

    def test_both_actions_across_all_views_and_local_precedence(self):
        for text in ('camina y ataca en las ocho direcciones', 'walk and attack in 8 directions'):
            plan = workflow.plan_request(text, 'right')
            self.assertEqual([(c['orientation'],c['action']) for c in plan['clips']],
                             [(v,a) for v in VIEWS for a in ('walk','attack')])
            self.assertFalse(plan['compose_preview'])
        for text in ('no usar FAL, solo cotiza', 'sin recurrir a FAL, solo precio', "don't use FAL, quote only"):
            self.assertEqual(workflow.generate(dict(request_text=text),transport=self.rates)['state'],'LOCAL_ONLY')
        self.assertFalse(self.calls)

    def test_current_request_controls_explicit_resume_before_recovery(self):
        for text,expected in [('sin FAL','LOCAL_ONLY'), ('no generes todavía','GENERATION_SUPPRESSED'),
                              ('walk left, plan only','GENERATION_SUPPRESSED'),
                              ('solo planificá la caminata','GENERATION_SUPPRESSED')]:
            with self.subTest(request=text):
                result = workflow.resume('missing.json', request_text=text, transport=self.rates)
                self.assertEqual(result['state'],expected)
                direct = workflow.generate(self.options | dict(request_text=text),transport=self.rates)
                self.assertEqual(direct['state'],expected)
        self.assertFalse(self.calls)
        self.host.scene.update(kling_rates=RATES,cleanup_price='0.01',pending=True)
        saved=workflow.generate(self.options, transport=self.host.transport)
        path=Path(saved['run_manifest'])
        before=(path.read_bytes(),self.host.state())
        with patch.object(workflow,'_transport',self.rates), contextlib.redirect_stdout(io.StringIO()) as out:
            status=workflow.main(['resume','--run-manifest',str(path),'--request','just get a quote'])
        self.assertEqual(status,0)
        self.assertEqual(json.loads(out.getvalue())['model'],K4)
        self.assertEqual(self.calls,[('video-rates',None)])
        self.assertEqual(before,(path.read_bytes(),self.host.state()))
        self.assertEqual(len(self.host.posts()),1)

    def test_unknown_multi_view_quote_does_not_report_one_clip(self):
        result=workflow.quote({'request_text':'run in eight directions'},transport=self.rates)
        self.assertEqual(result['state'],'NEEDS_INPUT')
        self.assertFalse(self.calls)

    def test_known_id_and_legacy_inputs_are_not_reopened_on_restricted_text(self):
        fake = dict(run_manifest='absent',state='PENDING')
        with patch.object(workflow,'_reopen_before_profile_upgrade',return_value=fake) as reopen:
            response = workflow.generate(self.options | dict(strategy=None,description='sin FAL'),transport=self.rates)
            self.assertEqual(response['state'],'LOCAL_ONLY')
            reopen.assert_not_called()
        self.assertEqual(workflow.revise('missing.json','sin gastar',transport=self.rates)['state'],'GENERATION_SUPPRESSED')
        self.assertEqual(self.calls,[])

    def test_cardinals_inside_clauses_cannot_be_overridden_by_guide(self):
        for text,view in [('camina hacia el oeste','left'),('walk west','left'),('camina hacia el este','right'),
                          ('walk east','right'),('camina al norte','back'),('walk south','front'),
                          ('camina al noroeste','back_left'),('walk south-east','front_right'),
                          ('camina al oeste con la mano derecha arriba','left'),
                          ('camina con este personaje de perfil','left')]:
            plan = workflow.plan_request(text, 'left' if 'este personaje' in text or view=='right' else 'right')
            self.assertEqual(plan['clips'][0]['orientation'],view,plan)
        self.assertEqual(workflow.plan_request('walk east or west','right')['state'],'NEEDS_INPUT')
        result = workflow.generate(self.options | dict(request_text='walk east',source_orientation='left'),transport=self.rates)
        self.assertEqual(result.get('block_reason'),'TASK_SOURCE_MISMATCH',result)
        self.assertFalse(self.calls)

    def test_eight_views_are_an_independent_plan_never_an_implicit_batch(self):
        for text in ('camina en las ocho direcciones','attack in all eight directions','caminá en 8 vistas'):
            for guide in ('left',None):
                result=workflow.generate(self.options | dict(request_text=text,source_orientation=guide),transport=self.rates)
                self.assertEqual(result['state'],'CLIPS_PLANNED',result)
                self.assertEqual([c['orientation'] for c in result['clips']],VIEWS)
                self.assertEqual(result['guide_views'],VIEWS)
                self.assertFalse(result['compose_preview'])
        for text in ('corre en las ocho direcciones','turn in 8 directions'):
            self.assertEqual(workflow.plan_request(text,'left')['state'],'NEEDS_INPUT')
        self.assertFalse(self.calls)

    def test_timing_is_per_stage_and_structured_attack_matches_text(self):
        text='camina en 6 cuadros de 80 ms y ataca en 4 cuadros de 120 ms'
        for phrase in [text, 'walk 6 frames at 80 ms then attack 4 frames at 120 ms']:
            plan=workflow.plan_request(phrase,'right')
            self.assertEqual([(c['frames'],c['frame_ms']) for c in plan['clips']],[(6,80),(4,120)])
            self.assertEqual(sum(c['frames']*c['frame_ms'] for c in plan['clips']),960)
        self.assertEqual(workflow.plan_request(text.replace('120 ms','121 ms'),'right')['state'],'BLOCKED')
        for ms,expected in [(None,150),(90,90)]:
            prep,_=workflow._options(self.host.options | dict(action='attack', frame_ms=ms))
            self.assertEqual(prep['request']['frame_ms'],expected)
        flags=workflow.plan_request(text,'left',frames=5,frame_ms=100)
        self.assertEqual([(c['frames'],c['frame_ms']) for c in flags['clips']],[(5,100),(5,100)])

    def test_strict_appearance_gate_precedes_price_and_old_clients_get_a_warning(self):
        self.host.scene.update(kling_rates=RATES,cleanup_price='0.01',pending=True)
        for cues in [None,{},dict(features='A copper shoulder plate.')]:
            subject=dict(fixtures.WALK_SUBJECT)
            if cues is not None:
                subject['appearance']=cues
            result=workflow.generate(self.options | dict(subject=subject,require_appearance=True),transport=self.rates)
            self.assertEqual(result['state'],'NEEDS_SOURCE_REVIEW',result)
        self.assertFalse(self.calls)
        self.assertFalse(self.host.state()['attempts'])
        legacy=workflow.generate(self.options,transport=self.host.transport)
        self.assertEqual(legacy['state'],'PENDING',legacy)
        self.assertIn('SOURCE_APPEARANCE_MISSING',legacy['warnings'])
        self.assertEqual(len(self.host.posts()),1)

    def test_agent_can_supply_verified_style_without_persisting_the_cli_switch(self):
        cues=dict(features='Blue badge on the left shoulder with a dark angular contour.',
                  surface='Two shades of blue, contrasting two-pixel highlights on cloth.')
        self.host.scene.update(kling_rates=RATES,cleanup_price='0.01',pending=True)
        options=self.options | dict(subject=dict(fixtures.WALK_SUBJECT,appearance=cues),require_appearance=True)
        result=workflow.generate(options,transport=self.host.transport)
        self.assertEqual(result['state'],'PENDING',result)
        request=self.host.read(result)['request']
        self.assertNotIn('require_appearance',request)
        self.assertEqual(request['motion_profile']['subject']['appearance'],cues)
        self.assertNotIn('SOURCE_APPEARANCE_MISSING',result.get('warnings',[]))
