"""Managed optional layer animation with one attempt and a review before cleanup."""
from decimal import Decimal
import hashlib
from pathlib import Path
import re
import tempfile

import generic_sprite_workflow as workflow
import sprite_task_ledger as ledger
from sheet_workflow_state import WorkflowError, encoded, new_or_identical, run_lock, scope_sha, sha_file


SCOPE_FIELD = 'background_layer_scope'
REVIEW_POLICY = 'background_layer_motion_v1'
MOTION_FIELD = 'background_layer_motion'
MAP_SNAPSHOT = 'background-map.png'


def layer_scope(map_path, layer_id):
    if not isinstance(layer_id, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}', layer_id):
        raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
    path = Path(map_path).expanduser().resolve(strict=True)
    return dict(schema='sprite_background_layer_scope_v1', layer_id=layer_id,
                map_path=str(path), map_sha256=sha_file(path))


def _motion(value):
    def text(item):
        return isinstance(item, str) and 4 <= len(item.strip()) <= 350

    if not isinstance(value, dict) or set(value) != {'subject', 'anchors', 'phases'} or not text(value['subject']):
        raise WorkflowError('BACKGROUND_LAYER_MOTION_INVALID')
    for field, count in (('anchors', 2), ('phases', 3)):
        items = value[field]
        if (not isinstance(items, list) or len(items) != count or not all(text(item) for item in items)
                or len({item.strip().casefold() for item in items}) != count):
            raise WorkflowError('BACKGROUND_LAYER_MOTION_INVALID')
    return dict(subject=value['subject'].strip(), anchors=[item.strip() for item in value['anchors']],
                phases=[item.strip() for item in value['phases']])


def _profile(request):
    action, orientation = request['action'], request['orientation']
    loop = request['loop']
    finish = dict(id='finish', description='Reach the requested final pose once, with natural follow-through.')
    if MOTION_FIELD in request:
        motion = _motion(request[MOTION_FIELD])
        phase_ids = ('start', 'accent', 'recovery' if loop else 'finish')
        return dict(schema=REVIEW_POLICY, action=action, orientation=orientation,
                    subject=dict(scale_anchors=motion['anchors']),
                    phases=[dict(id=phase, description=detail)
                            for phase, detail in zip(phase_ids, motion['phases'])],
                    checks=[
                        dict(id='identity_features', description='Preserve the reference design, shapes, palette, and facing.'),
                        dict(id='framing', description='Keep the isolated subject and all moving parts inside the frame.'),
                        dict(id='motion', description='Show the requested progression, stable attachment points, and no camera movement.'),
                        dict(id='loop', description='Return to the opening pose at consistent scale and orientation.') if loop else finish,
                    ])
    if action != 'fly':
        raise WorkflowError('BACKGROUND_LAYER_MOTION_INVALID')
    return dict(
        schema=REVIEW_POLICY, action='fly', orientation=orientation,
        subject=dict(scale_anchors=['head and beak', 'torso and tail base']),
        phases=[
            dict(id='start', description='Open in the reference pose.'),
            dict(id='downstroke', description='Show the low point of one complete wing stroke.'),
            (dict(id='recovery', description='Lift the wings back into the opening pose.') if loop else
             dict(id='finish', description='Follow through from the downstroke into the final wing position.')),
        ],
        checks=[
            dict(id='identity_features', description='Preserve feather shapes, anatomy, palette, and facing.'),
            dict(id='framing', description='Keep safe margins around both wings and the tail throughout.'),
            dict(id='motion', description='One readable wingbeat with both wings attached and no body translation across the shot.'),
            dict(id='loop', description='Close at the reference size, facing, and pose.') if loop else finish,
        ],
    )


def _verify_recovery_map(manifest, scope):
    root = Path(manifest['source']['path']).parent
    if sha_file(root / MAP_SNAPSHOT) != scope['map_sha256']:
        return False
    ref = manifest['request']['task_ref']
    task = ledger.inspect_task(ref['task_manifest'])
    run_id = manifest['run_id']
    bound = task['runs'].get(run_id, {})
    operation = task['operations'].get(run_id + ':attempt-01:primary', {})
    return (task['task_id'] == ref['task_id']
            and task['authorization_sha256'] == ref['authorization_sha256']
            and bound.get('scope_sha256') == manifest['authorization_scope_sha256']
            and bound.get('target_id') == ref['target_id']
            and task['targets'][ref['target_id']]['requirements'].get(SCOPE_FIELD) == scope
            and operation.get('submission_started') is True
            and operation.get('run_id') == run_id)


def verify_scope(manifest):
    request = manifest['request']
    scope = request[SCOPE_FIELD]
    try:
        original = Path(scope['map_path'])
        valid = (request['route'] == 'video' and type(request['loop']) is bool
                 and request['motion_profile'] == _profile(request)
                 and manifest['authorization']['max_generation_attempts'] == 1
                 and 'task_ref' in request and not request.get('view_guides'))
        if valid:
            valid = (original.is_file() and not original.is_symlink()
                     and scope == layer_scope(original, scope['layer_id']))
            if not valid:
                valid = _verify_recovery_map(manifest, scope)
    except (OSError, KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')


def prompt(request):
    if MOTION_FIELD in request:
        motion = request[MOTION_FIELD]
        phases = ' '.join(motion['phases'])
        sequence = 'Show one complete cycle in this order:' if request['loop'] else 'Perform the action once in this order:'
        ending = 'Return to the start pose.' if request['loop'] else 'Finish in the stated final pose.'
        return (
            f"Animate only this isolated {motion['subject']}. Keep the reference orientation ({request['orientation']}). "
            f"Requested action: {request['action']}. Source observations: {request['description']} "
            f"{sequence} {phases} Maintain the original form and fixed scale "
            f"at the reference landmarks ({', '.join(motion['anchors'])}). Keep the original drawing, palette, "
            "edge treatment, and texture. Use flat neutral gray behind the subject and safe margins in every pose. "
            f"{ending} Keep the camera stationary and omit the scene, added subjects, and effects."
        )
    wingbeat = ("Perform one full wingbeat across the clip: start with the reference wings, lower both, "
                "then recover to the opening pose." if request['loop'] else
                "Perform one wingbeat from the opening pose through the downstroke to its natural final wing position.")
    return (
        f"Animate only the isolated bird facing screen {request['orientation']}. "
        f"Source and wingbeat observations: {request['description']} "
        "Keep its head, beak, torso and tail at the reference proportions and stay in place. "
        f"{wingbeat} Animate the far and near wing at their original shoulder joints, "
        "including natural feather overlap. Keep every wingtip in the frame. Use the original painterly "
        "texture, feather contours, local contrast, and palette, against a perfectly flat neutral gray. "
        "Lock the camera. No landscape, additional birds, tracking shot, parallax, lighting effects, or cuts."
    )


def prepare(options, *, transport=None):
    """Bind an isolated layer and its map to a pre-authorized target in the shared ledger."""
    try:
        scope = layer_scope(options['map_path'], options['layer_id'])
        task_path = str(Path(options['task_manifest']).expanduser().resolve(strict=True))
        description = options['description']
        if not isinstance(description, str) or not 10 <= len(description.strip()) <= 1800:
            raise WorkflowError('BACKGROUND_LAYER_SOURCE_OBSERVATIONS_REQUIRED')
        task = ledger.inspect_task(task_path)
        if not {'provider_animation', 'alpha_edge_cleanup'}.issubset(task['authorization']['allowed_operations']):
            raise WorkflowError('OPERATION_NOT_AUTHORIZED')
        strategy = options.get('strategy') or ('video' if options.get('video_model') else 'continuity')
        if strategy not in ('video', 'continuity'):
            raise WorkflowError('VIDEO_MODEL_REQUIRES_VIDEO')
        fields = ('source', 'orientation', 'workspace_root', 'frames', 'frame_ms', 'ffmpeg_exe', 'pixel_art', 'video_model')
        prepared, missing = workflow._options({
            **{key: options[key] for key in fields if key in options},
            'action': options.get('action', 'fly'), 'strategy': strategy, 'loop': workflow._bool(options.get('loop'), True),
            'description': description.strip(),
            'max_generation_attempts': 1, 'max_cost_usd': float(Decimal(task['cap_usd'])),
        }, background_layer=True)
        if missing:
            return workflow._result('NEEDS_INPUT', missing_fields=missing)
        request = prepared['request']
        request['action'] = request['action'].lower()
        request[SCOPE_FIELD] = scope
        if 'motion' in options:
            request[MOTION_FIELD] = _motion(options['motion'])
        request['motion_profile'] = _profile(request)
        if request['frames'] < len(request['motion_profile']['phases']):
            raise WorkflowError('BACKGROUND_LAYER_FRAME_COUNT_INVALID')
        source_sha = hashlib.sha256(prepared['payload']).hexdigest()
        target = workflow._target(task, request, source_sha, options['target_id'])
        if sum(candidate['requirements'].get(SCOPE_FIELD) == scope for candidate in task['targets'].values()) != 1:
            raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
        if target['requirements'].get(SCOPE_FIELD) != scope:
            raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
        request['task_ref'] = dict(schema='sprite_task_ref_v1', task_id=task['task_id'],
                                   task_manifest=task_path, authorization_sha256=task['authorization_sha256'],
                                   target_id=target['target_id'])
        ledger.check_history_context(task_path, target['target_id'])
        # Separate from the ledger's own lock, shared before any run exists.
        lock_dir = Path(task_path).parent / 'background-provider-prepare'
        lock_dir.mkdir(exist_ok=True)
        with run_lock(lock_dir):
            task = ledger.inspect_task(task_path)
            map_bytes = Path(scope['map_path']).read_bytes()
            if hashlib.sha256(map_bytes).hexdigest() != scope['map_sha256']:
                raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
            for run in task['runs'].values():
                if run['target_id'] != target['target_id']:
                    continue
                existing, manifest = workflow._load(run['manifest_path'])
                if manifest.get('derivation'):
                    continue
                comparable = dict(request)
                stored = manifest['request']
                if 'video_model' not in comparable and 'video_model' in stored:
                    comparable['video_model'] = stored['video_model']
                if not options.get('strategy') and not options.get('video_model') and 'continuity_policy' not in stored:
                    comparable.pop('continuity_policy', None)
                    comparable['strategy'] = stored['strategy']
                if stored != comparable:
                    raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
                new_or_identical(existing.parent / MAP_SNAPSHOT, map_bytes)
                return workflow.inspect(existing)
            unavailable = workflow._select_video(prepared, task, transport)
            if unavailable:
                return unavailable
            ledger.check_history_context(task_path, target['target_id'], workflow._generation_descriptor(request, source_sha))
            prepared['background_map_snapshot'] = map_bytes
            return workflow._create_run(prepared, 0, None, defer_start=True)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return workflow._result(reason=getattr(error, 'code', 'BACKGROUND_LAYER_PROVIDER_INPUT_INVALID'))


def _load(run_manifest):
    path, manifest = workflow._load(run_manifest, allow_reservation_lag=True)
    if SCOPE_FIELD not in manifest['request'] or manifest.get('derivation'):
        raise WorkflowError('BACKGROUND_LAYER_SCOPE_MISMATCH')
    verify_scope(manifest)
    return path, manifest


def quote(run_manifest, *, transport=None):
    """Quote the exact configured video and one deferred cleanup without opening an attempt."""
    try:
        path, manifest = _load(run_manifest)
        transport = transport or workflow._transport
        model = workflow.video_models.video_model(manifest['request'])
        if model in workflow.video_models.KLING_MODELS:
            response = transport('video-rates', None)
            if response['state'] != 'PRICED':
                return workflow._result(response['state'], path, manifest, response.get('block_reason'),
                                        response.get('retry_safe', False))
            rates = response.get('rates') or {}
            if model not in rates or workflow.CLEANUP not in rates:
                raise WorkflowError('PRICE_NOT_VERIFIABLE')
            video_cost = Decimal(ledger._money(rates[model], True)) * 6
            cleanup = Decimal(ledger._money(rates[workflow.CLEANUP], True))
            return workflow._result('PRICED', path, manifest, estimated_video_usd=format(video_cost, 'f'),
                                    estimated_cleanup_usd=format(cleanup, 'f'),
                                    estimated_total_usd=format(video_cost + cleanup, 'f'))
        attempt = {'attempt_id': manifest['run_id'] + ':attempt-01'}
        model_input = workflow._video_input(manifest['request'], prompt(manifest['request']))
        config = dict(schema_version=3, model=model,
                      source={key: manifest['source'][key] for key in ('path', 'sha256')},
                      input=model_input, max_cost_usd=0,
                      authorization=dict(request_authorized=True, scope_sha256=manifest['authorization_scope_sha256'],
                                         task_context=workflow._task_context(path, manifest, attempt, 'primary')))
        with tempfile.TemporaryDirectory(prefix='sprite-background-quote-') as tmp:
            directory = Path(tmp)
            primary_dir = directory / 'primary'
            primary_dir.mkdir()
            new_or_identical(primary_dir / 'config.json', encoded(config))
            response = transport('pricing', primary_dir)
            if response['state'] != 'PRICED':
                return workflow._result(response['state'], path, manifest, response.get('block_reason'),
                                        response.get('retry_safe', False))
            primary = workflow._quote(primary_dir, response)
            plan = workflow._deferred_cleanup(manifest['request'], attempt['attempt_id'] + ':primary',
                                              primary['config_sha256'])
            plan_dir = directory / 'cleanup-plan'
            plan_dir.mkdir()
            new_or_identical(plan_dir / 'plan.json', encoded(plan))
            response = transport('pricing-plan', plan_dir)
            if response['state'] != 'PRICED':
                return workflow._result(response['state'], path, manifest, response.get('block_reason'),
                                        response.get('retry_safe', False))
            cleanup = workflow._quote(plan_dir, response, plan=plan)
        amounts = [primary['estimated_cost_usd_decimal'], cleanup['estimated_cost_usd_decimal']]
        return workflow._result('PRICED', path, manifest, estimated_video_usd=amounts[0],
                                estimated_cleanup_usd=amounts[1],
                                estimated_total_usd=format(sum(map(Decimal, amounts)), 'f'))
    except (OSError, ValueError, TypeError, KeyError) as error:
        return workflow._result(path=run_manifest, reason=getattr(error, 'code', 'BACKGROUND_LAYER_QUOTE_INVALID'))


def resume(run_manifest, *, transport=None, poll_seconds=45):
    try:
        path, _ = _load(run_manifest)
        return workflow.resume(path, transport=transport, poll_seconds=poll_seconds)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return workflow._result(path=run_manifest, reason=getattr(error, 'code', 'BACKGROUND_LAYER_SCOPE_MISMATCH'))


def start(run_manifest, *, transport=None, poll_seconds=45):
    return resume(run_manifest, transport=transport, poll_seconds=poll_seconds)


def select_frames(run_manifest, indices):
    path, _ = _load(run_manifest)
    return workflow.select_frames(path, indices)


def review_raw(run_manifest, report_path):
    path, _ = _load(run_manifest)
    return workflow.review_raw(path, report_path)
