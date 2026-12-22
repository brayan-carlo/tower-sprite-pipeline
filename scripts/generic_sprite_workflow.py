"""Single-operation v3 sprite generation. Provider transport is the only network boundary."""
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from PIL import Image
from sheet_images import assemble_sheet, consistency_diagnostics, SheetImageError, VIDEO_SCALE_POLICY
from sheet_video import prepare_source, sample_video, resolve_ffmpeg, VideoError
from sheet_workflow_state import WorkflowError, atomic_json, encoded, new_or_identical, read_json, run_lock, scope_sha, sha_file, sync_directory
from sprite_runtime import resolve_node as _node_exe, transport_environment
import sprite_task_ledger as task_ledger
import action_video_review as motion_review
import opaque_sheet_review as sheet_review
import sprite_action_profiles as action_profiles
import sprite_views as views
import sprite_view_guides as guides
import sprite_video_models as video_models
import manus_video

NANO='fal-ai/nano-banana-2/edit'
H3=video_models.H3
CLEANUP=video_models.CLEANUP
SKILL_ROOT=Path(__file__).resolve().parent.parent
READY='READY_FOR_VISUAL_REVIEW'
DELIVERABLE='READY_FOR_DELIVERY'
VISUAL_REJECTED='VISUAL_REJECTED'
ASSEMBLED={READY,DELIVERABLE,VISUAL_REJECTED}
VISUAL_CHECKS={'identity','scale','orientation','framing','background','motion','loop'}
PENDING={'IN_QUEUE','IN_PROGRESS','REQUEST_ACCEPTED','COMPLETED','RESULT_READY'}
TECHNICAL={'GRID_INVALID','CELL_EMPTY','CELL_CLIPPED','DUPLICATE_FRAME'}
CYCLE_REJECTIONS={'CYCLE_UNRELIABLE_ZERO_MOTION','CYCLE_UNRELIABLE_TOO_SHORT','CYCLE_UNRELIABLE_FLAT_SCORES'}
ASSEMBLY_FEEDBACK = ('Technical rejection {code}. Correct the pose separation, empty trailing cells and '
                     'distinct silhouettes; use a materially different phase realization.')

def _normal(text):return ''.join(c for c in unicodedata.normalize('NFKD',text.strip().lower()) if not unicodedata.combining(c))
ORIENTATIONS={}
for canonical,aliases in {'left':['left','izquierda','izquierdo','west','w','o','oeste'],'right':['right','derecha','derecho','east','e','este'],'front':['front','frente','frontal'],'back':['back','espalda','atras','detras'],'north':['north','n','norte'],'south':['south','s','sur'],'northeast':['northeast','ne','noreste'],'northwest':['northwest','nw','no','noroeste'],'southeast':['southeast','se','sureste','sudeste'],'southwest':['southwest','sw','so','suroeste','sudoeste']}.items():
    ORIENTATIONS.update({a:canonical for a in aliases})

def _raw_reviewer(m):
    if sheet_review.applies(m):
        return sheet_review
    if motion_review.applies(m):
        return motion_review
    return None


def _sheet_followup(m):
    if m.get('derivation'):
        return m['request'].get('sheet_followup', {})
    return m['attempts'][-1].get('sheet_followup', {}) if m.get('attempts') else {}


def _obscured_checks(report):
    if report['decision'] != 'needs_cleanup':
        return {}
    return {name: {'frames': entry.get('obscured_frames', entry['frames']), 'notes': entry['notes']}
            for name, entry in report['checks'].items() if entry['status'] == 'obscured'}


def _result(state='BLOCKED', path=None, manifest=None, reason=None, retry=False, *, task_snapshot=None, **extra):
    m=manifest or {};allowed=state==DELIVERABLE
    action='export_reviewed_artifacts' if allowed else 'inspect_artifacts_and_record_visual_review' if state==READY else 'correct_rejected_artifacts_within_authorization' if state==VISUAL_REJECTED else 'provide_missing_fields' if state=='NEEDS_INPUT' else 'resume' if retry else 'inspect_diagnosis'
    if state==READY and m.get('request',{}).get('alignment_policy') and not m.get('derivation'):
        action='annotate_homologous_body_point_and_align_body_x_before_visual_pass'
    profile = m.get('request',{}).get('motion_profile')
    if isinstance(profile,dict):
        anchors=profile.get('subject',{}).get('scale_anchors')
        if anchors:
            extra['required_scale_anchors']=list(anchors)
    if isinstance(profile, dict) and not _has_appearance(profile.get('subject')):
        extra['warnings'] = ['SOURCE_APPEARANCE_MISSING']
    if state == 'NEEDS_SOURCE_REVIEW':
        action = 'inspect_source_and_supply_subject_observations'
    elif state in {motion_review.REQUIRED, motion_review.APPROVED, motion_review.REJECTED, sheet_review.UNCERTAIN}:
        reviewer = _raw_reviewer(m)
        if reviewer is None:
            raise WorkflowError('RAW_REVIEW_NOT_PENDING')
        action = {motion_review.REQUIRED:'inspect_raw_and_selected_frames', motion_review.APPROVED:'resume',
                  motion_review.REJECTED:'inspect_raw_defects_before_directed_revision', sheet_review.UNCERTAIN:'resume'}[state]
        if state == motion_review.REQUIRED and reviewer is sheet_review:
            action = 'inspect_opaque_sheet_before_cleanup'
        last = m['attempts'][-1]
        extra['raw_review'] = reviewer.context(m, last)
        if last.get('raw_review_sha256'):
            receipt_path = reviewer.folder(m, last) / 'review.json'
            extra['raw_review']['review_evidence'] = f'{receipt_path}#sha256={last["raw_review_sha256"]}'
    if state == 'GUIDE_IMAGE_READY':
        extra['guide_candidate'] = str(_verified_raw(m['attempts'][-1]['jobs']['primary']))
        extra['guide_sha256'] = sha_file(Path(extra['guide_candidate']))
        extra['guide_attempt'] = m['attempts'][-1]['attempt_id']
        action = 'compare_single_pose_to_original_then_register_guide'
    if state == 'GUIDE_REJECTED':
        extra['guide_rejection'] = _guide_evidence(m, m['attempts'][-1])
        action = 'inspect_guide_rejection_before_directed_revision'
    if _sheet_followup(m):
        extra['sheet_followup'] = _sheet_followup(m)
    manus = m.get('request', {}).get('manus')
    if manus:
        job = manus_video.usage_source(m)
        extra.update(provider='manus', manus_mode=manus['mode'], profile=manus.get('profile'),
                     task_id=job.get('request_id'), credit_usage=job.get('credit_usage'),
                     credit_split_verified=False, spent_estimate_basis='no_fal_reservation_manus_credits_separate')
        if state == 'MANUS_LOCAL_ALPHA_REQUIRED':
            action = 'resolve_local_alpha_permission_before_cleaning'
        if state == 'MANUS_WAITING':
            action = 'inspect_pending_confirmation_without_automatic_consent'
    budget={}
    if _managed(m) or task_snapshot is not None:
        try:
            task=task_snapshot if task_snapshot is not None else task_ledger.inspect_task(m['request']['task_ref']['task_manifest'])
            budget={'task_budget':{key:task[key] for key in ('cap_usd','reserved_total_usd','available_estimate_usd','uncertainty')}}
            budget['task_budget'].update(budget_basis=task['authorization']['budget_basis'],invoice_verified=False)
            if 'history_status' in task:budget['history_status']=task['history_status']
            prospective_regional=(m.get('request',{}).get('route')=='regional_video_inpaint_v1' and m.get('attempts')
                and not any(a['run_id']==m.get('run_id') and a['attempt_id']==m['attempts'][-1]['attempt_id'] for a in task['attempts'].values()))
            if allowed and prospective_regional:
                state='BLOCKED';allowed=False;reason='TASK_STRATEGY_MISMATCH';action='inspect_diagnosis'
            if m.get('attempts') and not prospective_regional:
                projection=_task_review_state(m,task=task)
                budget['effective_defects']=projection['effective_defects']
                if allowed and (projection.get('review',{}).get('decision')!='pass' or projection['effective_defects']):
                    state='BLOCKED';allowed=False;reason='TASK_SOURCE_DEFECT_UNRESOLVED' if projection['effective_defects'] else 'VISUAL_REVIEW_REQUIRED';action='inspect_diagnosis'
        except (OSError,ValueError,KeyError,TypeError) as error:
            budget={'task_budget':None}
            if allowed:state='BLOCKED';allowed=False;reason=getattr(error,'code','TASK_SCOPE_MISMATCH');action='inspect_diagnosis'
        budget['spent_estimate_basis']='local reservation estimate; not invoice or additional task cost'
    return {'state':state,'run_manifest':str(path) if path else None,'artifact_paths':m.get('artifact_paths',{}),
            'delivery_allowed':allowed,'delivery_artifact_paths':m.get('artifact_paths',{}) if allowed else {},
            'human_acceptance':False,'artifact_set_sha256':_review_target(m) if m.get('artifact_hashes') else None,
            'consistency':m.get('consistency'),
            'spent_estimate_usd':round(sum(j.get('reserved_usd',0) for a in m.get('attempts',[]) for j in a.get('jobs',{}).values()),12),
            'next_action':action,'retry_safe':retry,'block_reason':reason,'defaults_notice':m.get('defaults_notice'),**budget,**extra}


def _review_target(m):
    return scope_sha({'run_id':m['run_id'],'attempt':len(m['attempts']),'artifact_hashes':m['artifact_hashes']})

def _bool(value,default):
    if value is None or value=='auto':return default
    if value is True or value=='true':return True
    if value is False or value=='false':return False
    raise WorkflowError('INPUT_INVALID')

_TIMING = re.compile(r"(?<![\w.,+-])([+-]?[0-9]+)\s+(?:frames?\s+(?:at|de)|cuadros?\s+de)\s+"
                     r"([+-]?[0-9]+)\s*ms\b", re.IGNORECASE)


def _default_delay(action):
    return 150 if action == 'attack' else 100


def plan_request(text, source_orientation=None, *, frames=None, frame_ms=None, strategy=None):
    # A complete timing sequence is useful even before the source view is known.
    timed_chain = isinstance(text, str) and len(_TIMING.findall(text)) > 1
    try:
        clips = views.parse_request(text, source_orientation, allow_unoriented=timed_chain, continuity=strategy=='continuity')
    except ValueError as err:
        return {'state':'NEEDS_INPUT', 'detail':str(err), 'clips':[]}
    needed = []
    for clip in clips:
        turn = clip['action'] == 'walk_turn'
        timing = _TIMING.findall(clip.get('requested_action', ''))
        if len(timing) > 1:
            return {'state':'NEEDS_INPUT', 'detail':'Indica una cadencia por acción.', 'clips':[]}
        try:
            count = frames if frames is not None else int(timing[0][0]) if timing else 8
            ms = frame_ms if frame_ms is not None else int(timing[0][1]) if timing else _default_delay(clip['action'])
        except ValueError:
            return {'state':'BLOCKED', 'block_reason':'INPUT_INVALID', 'clips':[]}
        if (type(count) is not int or not (3 if turn else 2) <= count <= 16
                or type(ms) is not int or not 20 <= ms <= 1000 or ms % 10):
            return {'state':'BLOCKED', 'block_reason':'INPUT_INVALID', 'clips':[]}
        clip.update(frames=count, frame_ms=ms, loop=clip['action'] in ('walk', 'run'))
        for angle in (clip.get('start_orientation'), clip['orientation']):
            if angle and angle not in needed:
                needed.append(angle)
    if any(not clip['orientation'] for clip in clips):
        return dict(state='NEEDS_INPUT', detail='Indica la vista de origen.', clips=clips,
                    duration_ms=sum(c['frames']*c['frame_ms'] for c in clips), compose_preview=False)
    discontinuities = [i for i in range(1,len(clips)) if
                       clips[i-1]['orientation'] != clips[i].get('start_orientation',clips[i]['orientation'])]
    result = {'state':'CLIPS_PLANNED','clips':clips,'guide_views':needed,'compose_preview':len(clips)>1 and not discontinuities}
    if (len(clips)==1 and clips[0]['action']=='run'
            and clips[0]['orientation'] in ('front_left','front_right')):
        result.update(profile='continuous_motion_v1',checks=['support_transfer','depth_gait'])
    if discontinuities:
        result['discontinuous_joins'] = discontinuities
    return result


_LOCAL = re.compile(
    r"\b(?:sin (?:usar |utilizar |recurrir a |conectar(?:se)? a )?fal|no[- ](?:uses? |usar |utilices? |utilizar )?fal|"
    r"without (?:using )?fal|(?:do not|don't|dont|never) use fal|offline|local[- ]only|solo local)\b")
_QUOTE = re.compile(
    r"\b(?:cotiza(?:r|me|cion)?|presupuesta(?:r|me)?|(?:solo|solamente) (?:el )?(?:precio|presupuesto|costo)|"
    r"quote|pricing|price (?:only|first)|(?:only|just) (?:the )?(?:price|cost|estimate)|estimate (?:only|first))\b")
_NO_SPEND = re.compile(
    r"\b(?:no (?:generes?|generar|gastes?|gastar|envies|subas|ejecutes|reanudes)|sin (?:gastar|generar|costo|gastos)|"
    r"(?:do not|don't|dont|never) (?:generate|spend|submit|upload|run|resume)|"
    r"without (?:spending|generating|uploading)|no (?:generation|spending|charges?|uploads?)|"
    r"(?:solo|solamente) (?:planifica(?:r)?|el plan)|(?:plan|planning) only|(?:only|just) plan)\b")


def _intent(options):
    text = ' '.join(value for key in ('request_text', 'description', 'action')
                    if isinstance(value := options.get(key), str))
    text = ' '.join(_normal(text).replace('’', "'").split())
    if (options.get('local_only') or _LOCAL.search(text)
            or re.search(r"\b(?:sin (?:usar )?|no (?:usar |uses )?|without (?:using )?)manus\b", text)):
        return 'LOCAL_ONLY'
    if _QUOTE.search(text):
        return 'QUOTE'
    if _NO_SPEND.search(text):
        return 'GENERATION_SUPPRESSED'
    return None


def _provider(options):
    provider = options.get('provider') or 'fal'
    if provider == 'fal' and (any(options.get(k) for k in ('manus_profile', 'manus_agent', 'manus_video',
                                                           'manus_task', 'accept_variable_credits', 'allow_local_alpha'))
                              or re.search(r'\bmanus\b', str(options.get('request_text') or ''), re.I)):
        return 'unspecified'
    return provider


def _quote_route(options, clip):
    action = clip.get('action')
    orientation = clip.get('orientation')
    strategy = options.get('strategy') or ('auto' if action == 'view_guide' else 'continuity')
    pinned = options.get('video_model')
    if pinned:
        if strategy == 'sheet' or action == 'view_guide':
            raise WorkflowError('VIDEO_MODEL_REQUIRES_VIDEO')
        return video_models.model_id(pinned)
    if strategy == 'continuity':
        return None  # Ranked after reading the prices and the available balance.
    if strategy == 'sheet' and action == 'walk_turn':
        raise WorkflowError('TURN_REQUIRES_VIDEO')
    if strategy == 'auto' and action in ('attack', 'walk') and not orientation:
        raise WorkflowError('ORIENTATION_INVALID')
    if strategy not in ('sheet', 'auto', 'video'):
        raise WorkflowError('INPUT_INVALID')
    guided = action == 'walk_turn' or (action in ('walk','attack') and strategy != 'sheet'
                                      and views.is_depth_view(orientation))
    return H3 if _video_route(strategy, action, orientation, guided) else NANO


def _video_route(strategy, action, orientation, guided):
    return (guided or strategy in ('video', 'continuity') or
            strategy == 'auto' and action == 'walk' and orientation in ('left','right'))


def quote(options, *, transport=None):
    """Price independent requests using GET only. Never create a task, job or reservation."""
    if _intent(options) == 'LOCAL_ONLY':
        return _result('LOCAL_ONLY', next_action='plan_locally')
    if _provider(options) == 'manus':
        return manus_video.quote()
    if _provider(options) != 'fal':
        return _result('QUOTE_PENDING', reason='PROVIDER_REQUIRED')
    task = None
    try:
        if options.get('task_manifest'):
            task = task_ledger.inspect_task(options['task_manifest'])
        balance = Decimal(task['available_estimate_usd'] if task else task_ledger.DEFAULT_TASK_CAP_USD)
        if options.get('max_cost_usd') is not None:
            cap = Decimal(task_ledger._money(str(options['max_cost_usd'])))
            balance = min(cap, balance) if task else cap
        clips = []
        if options.get('request_text'):
            plan = plan_request(options['request_text'], options.get('source_orientation'),
                                frames=options.get('frames'), frame_ms=options.get('frame_ms'),
                                strategy=options.get('strategy') or 'continuity')
            if plan['state'] == 'BLOCKED' or (plan['state'] == 'NEEDS_INPUT'
                                               and views.requests_all_views(options['request_text'])):
                return plan
            clips = plan['clips']
        if not clips:
            action = options.get('action')
            view = options.get('orientation')
            clips = [dict(action=action_profiles.resolve_action(action) if action else None,
                          orientation=views.normalize_view(view) if view else None)]
        prices = {}
        items = []
        primary = cleanup = Decimal(0)
        with localcontext() as ctx:
            ctx.prec = 512
            for clip in clips:
                model = _quote_route(options, clip)
                command = {NANO:'sheet-rates', H3:'h3-rates'}.get(model, 'video-rates')
                if command not in prices:
                    response = (transport or _transport)(command, None)
                    if not isinstance(response, dict) or response.get('state') != 'PRICED':
                        raise WorkflowError('PRICE_NOT_VERIFIABLE')
                    prices[command] = response['rates']
                rates = prices[command]
                if not isinstance(rates, dict):
                    raise WorkflowError('PRICE_NOT_VERIFIABLE')
                if model is None:
                    try:
                        model = video_models.ranked_model(rates, balance / len(clips))
                    except WorkflowError as err:
                        if err.code != 'TASK_BUDGET_EXCEEDED':
                            raise
                        model = min((name for name in video_models.PREFERENCE if name in rates),
                                    key=lambda name: Decimal(task_ledger._money(rates[name], True)))
                cost = Decimal(task_ledger._money(rates[model], True)) * (1 if model == NANO else 6)
                removal = Decimal(task_ledger._money(rates[CLEANUP], True))
                primary += cost
                cleanup += removal
                items.append(dict(**clip, model=model, primary_estimate_usd=task_ledger._format_money(cost),
                                  cleanup_estimate_usd=task_ledger._format_money(removal)))
            total = primary + cleanup
        return _result('QUOTED', task_snapshot=task, next_action='await_generation_request', clips=items,
                       model=items[0]['model'] if len({i['model'] for i in items}) == 1 else 'mixed',
                       primary_estimate_usd=task_ledger._format_money(primary),
                       cleanup_estimate_usd=task_ledger._format_money(cleanup), cleanup_model=CLEANUP,
                       total_estimate_usd=task_ledger._format_money(total), fits_budget=total <= balance,
                       budget_limit_usd=task_ledger._format_money(balance))
    except (WorkflowError, OSError, KeyError, ValueError, TypeError, ArithmeticError) as err:
        return _result('QUOTE_PENDING', reason=getattr(err, 'code', 'PRICE_NOT_VERIFIABLE'),
                       next_action='verify_pricing', task_snapshot=task)


def _has_appearance(subject):
    cues = subject.get('appearance') if isinstance(subject, dict) else None
    return (isinstance(cues, dict) and set(cues) == {'features','surface'}
            and all(isinstance(value, str) and len(value.strip()) <= 320
                    and any(c.isalnum() for c in value) for value in cues.values()))


def _options(options, *, background_layer=False):
    natural = options.get('request_text')
    if natural:
        plan = plan_request(natural, options.get('source_orientation'), frames=options.get('frames'),
                            frame_ms=options.get('frame_ms'),strategy=options.get('strategy'))
        if plan['state'] != 'CLIPS_PLANNED' or len(plan['clips']) != 1:
            raise WorkflowError('REQUEST_REQUIRES_PLAN')
        clip = plan['clips'][0]
        explicit_loop = options.get('loop')
        options = options | clip
        if explicit_loop not in (None, 'auto'):
            options['loop'] = explicit_loop
        if 'requested_action' in clip and clip['action'] != 'walk_turn':
            options['action'] = clip['requested_action']
    missing=[k for k in ('source','action','orientation') if not options.get(k)]
    if missing:return None,missing
    action=options['action'];orientation=options['orientation']
    if not isinstance(action,str) or not 1<=len(action.strip())<=200 or not isinstance(orientation,str):raise WorkflowError('INPUT_INVALID')
    requested_action = action.strip()
    action=action_profiles.resolve_action(requested_action)
    try:
        orientation = ORIENTATIONS.get(_normal(orientation)) or views.normalize_view(orientation)
    except ValueError:
        raise WorkflowError('ORIENTATION_INVALID') from None
    start_orientation = options.get('start_orientation')
    turn = not background_layer and (action == 'walk_turn' or requested_action == 'walk_turn')
    guide_generation = not background_layer and requested_action == 'view_guide'
    strategy = options.get('strategy') or 'auto'
    selected_model = options.get('video_model')
    if selected_model is not None:
        selected_model = video_models.model_id(selected_model)
        if guide_generation or strategy == 'sheet':
            raise WorkflowError('VIDEO_MODEL_REQUIRES_VIDEO')
    continuous = strategy == 'continuity' or selected_model is not None
    if turn:
        action = 'walk_turn'
        try:
            start_orientation = views.normalize_view(start_orientation)
            views.validate_turn(start_orientation, orientation)
        except ValueError:
            raise WorkflowError('TURN_VIEWS_INVALID') from None
        if strategy == 'sheet':
            raise WorkflowError('TURN_REQUIRES_VIDEO')
        if natural and clip.get('requested_action'):
            requested_action = clip['requested_action']
    elif start_orientation:
        raise WorkflowError('TURN_VIEWS_INVALID')
    depth_action = not background_layer and views.is_depth_view(orientation) and action in {'walk','attack'}
    lateral_guide = (action=='walk' and orientation in ('left','right') and bool(options.get('start_guide'))
                     and strategy!='sheet')
    guided = turn or lateral_guide or depth_action and strategy != 'sheet'
    if not guided and (options.get('start_guide') or options.get('end_guide')):
        raise WorkflowError('GUIDE_CONDITIONING_REQUIRES_VIDEO')
    if orientation is None:raise WorkflowError('ORIENTATION_INVALID')
    try:source=Path(options['source']).expanduser().resolve(strict=True)
    except (OSError,ValueError):raise WorkflowError('SOURCE_INVALID') from None
    if not source.is_file() or source.stat().st_size>20*1024*1024:raise WorkflowError('SOURCE_INVALID')
    try:
        payload=source.read_bytes()
        with Image.open(io.BytesIO(payload)) as im:
            if im.format!='PNG' or im.width*im.height>64_000_000:raise WorkflowError('SOURCE_INVALID')
            size=im.size
            if im.convert('RGBA').getchannel('A').getbbox() is None:raise WorkflowError('SOURCE_INVALID')
    except (OSError,ValueError,Image.DecompressionBombError):raise WorkflowError('SOURCE_INVALID') from None
    frames=options.get('frames')
    frames=(1 if guide_generation else 8) if frames is None else frames
    ms=options.get('frame_ms')
    ms=_default_delay(action) if ms is None else ms
    attempts=options.get('max_generation_attempts',2);cap=options.get('max_cost_usd')
    if cap is None:cap=float(task_ledger.DEFAULT_TASK_CAP_USD)
    if any(not isinstance(v,int) or isinstance(v,bool) for v in (frames,ms,attempts)) or not (frames==1 if guide_generation else (3 if turn else 2)<=frames<=16) or not 20<=ms<=1000 or ms%10 or not 1<=attempts<=3:raise WorkflowError('INPUT_INVALID')
    if not isinstance(cap,(int,float)) or isinstance(cap,bool) or not math.isfinite(cap) or cap<0:raise WorkflowError('INPUT_INVALID')
    canvas=options.get('canvas','source')
    if canvas=='source':canvas=list(size)
    elif isinstance(canvas,str) and re.fullmatch(r'\d+x\d+',canvas):canvas=[int(v) for v in canvas.split('x')]
    else:raise WorkflowError('INPUT_INVALID')
    if any(not 16<=v<=4096 for v in canvas) or canvas[0]*canvas[1]*frames>64_000_000:raise WorkflowError('INPUT_INVALID')
    loop=_bool(options.get('loop'),action in {'walk','run','idle','fly'});pixel_art=_bool(options.get('pixel_art'),True)
    if strategy not in {'auto','sheet','video','continuity'}:raise WorkflowError('INPUT_INVALID')
    if guide_generation and (orientation not in guides.VIEWS or strategy in {'video','continuity'} or loop or frames!=1):
        raise WorkflowError('VIEW_GUIDE_SCOPE_MISMATCH')
    if turn and loop:
        raise WorkflowError('TURN_CANNOT_LOOP')
    route='video' if continuous or _video_route(strategy, action, orientation, guided) else 'sheet'
    start=options.get('cycle_start_seconds');duration=options.get('cycle_duration_seconds')
    if (start is None)!=(duration is None):raise WorkflowError('CYCLE_OPTIONS_INVALID')
    if start is not None and (route!='video' or any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) for v in (start,duration)) or start<0 or duration<=0 or start+duration>30 or round(duration*24)<frames):raise WorkflowError('CYCLE_OPTIONS_INVALID')
    description=options.get('description')
    if description is not None and (not isinstance(description,str) or len(description)>2000):raise WorkflowError('INPUT_INVALID')
    workspace=Path(options.get('workspace_root') or Path.home()/'.codex/work/tower-sprite-pipeline/sheet-runs').expanduser().resolve()
    installed=Path.home()/'.codex/skills'
    if workspace==SKILL_ROOT or SKILL_ROOT in workspace.parents or workspace==installed or installed in workspace.parents:raise WorkflowError('WORKSPACE_NOT_ALLOWED')
    ffmpeg=resolve_ffmpeg(options.get('ffmpeg_exe')) if route=='video' else None
    # All new routes preserve source-cell Y; body X is reviewed in a local derivation.
    grounded=False
    request={'action':action,'orientation':orientation,'frames':frames,'frame_ms':ms,'canvas':canvas,'loop':loop,'pixel_art':pixel_art,'grounded':grounded,'alignment_policy':'body_x_preserve_y_v1','columns':min(4,frames),'rows':math.ceil(frames/min(4,frames)),'strategy':strategy,'route':route,'description':description,'cycle_start_seconds':start,'cycle_duration_seconds':duration,'ffmpeg_exe':ffmpeg}
    if continuous:
        request['continuity_policy'] = video_models.CONTINUITY
    if selected_model and (selected_model != H3 or continuous):
        request['video_model'] = selected_model
    if turn:
        request['start_orientation'] = start_orientation
    if guided or depth_action:
        request['camera_view_policy'] = 'directional_action_v1'
    if guide_generation:
        request['guide_generation'] = 'single_pose_v1'
    if requested_action != action:
        request['requested_action'] = requested_action
    if route == 'sheet' and orientation in ('left', 'right'):
        request['cell_facing'] = orientation
    subject = options.get('subject')
    if options.get('subject_file'):
        if subject is not None:
            raise WorkflowError('SOURCE_OBSERVATIONS_INVALID')
        subject = read_json(Path(options['subject_file']))
    if options.get('require_appearance') and not guide_generation and not _has_appearance(subject):
        return None, ['subject.appearance']
    generic_motion = (continuous and subject is not None and
                      (not action_profiles.supports_profile(action, orientation) or
                       isinstance(subject, dict) and subject.get('anatomy') not in ('biped','quadruped')))
    if generic_motion:
        try:
            request['motion_profile'] = action_profiles.continuous_profile(
                action, orientation, subject, frames, guided=guided, start=start_orientation)
        except ValueError as error:
            raise WorkflowError('SOURCE_OBSERVATIONS_INVALID') from error
        if tuple(canvas) == size:
            request['video_scale_policy'] = VIDEO_SCALE_POLICY
    elif isinstance(subject, dict) and subject.get('anatomy') == 'other':
        if guided or 'equipment_span' in subject or 'free_arm' in subject:
            raise WorkflowError('ACTION_PROFILE_UNSUPPORTED')
        observation = subject.get('description')
        if not isinstance(observation, str) or not 6 <= len(observation.strip()) <= 500:
            raise WorkflowError('SOURCE_OBSERVATIONS_INVALID')
        request['other_anatomy'] = observation.strip()
    elif subject is not None:
        try:
            profile = (action_profiles.build_profile(action, orientation, subject, start_orientation=start_orientation)
                       if turn else action_profiles.build_profile(action, orientation, subject))
        except ValueError as error:
            raise WorkflowError('SOURCE_OBSERVATIONS_INVALID') from error
        if profile is None:
            raise WorkflowError('ACTION_PROFILE_UNSUPPORTED')
        if lateral_guide:
            # Keep the lateral gait phases and checks under the sealed guide review.
            profile=dict(profile,schema='directional_action_v1')
        request['motion_profile'] = profile
        span = profile['subject'].get('equipment_span')
        if span:
            target = action_profiles.positive_pixels(span['target_px'])
            with localcontext() as ctx:
                ctx.prec = 100
                lowest = target - Decimal(1).scaleb(target.as_tuple().exponent) / 2
                if lowest * lowest > sum(size * size for size in canvas):
                    raise WorkflowError('EQUIPMENT_SPAN_OUTSIDE_CANVAS')
        if route == 'video' and tuple(canvas) == size:
            request['video_scale_policy'] = VIDEO_SCALE_POLICY
    extra = {}
    if guided:
        records, inputs, missing_views = guides.resolve(source, request, options)
        if lateral_guide and missing_views:
            raise WorkflowError('VIEW_GUIDE_INVALID')
        extra = {'view_inputs':inputs, 'missing_views':missing_views}
        if not missing_views:
            request['view_guides'] = records
            if 'motion_profile' in request:
                facts = request['motion_profile']['subject']
                start_review = records['start']['review']
                if not {a['name'] for a in start_review['anchors']}.issubset(facts['scale_anchors']):
                    raise WorkflowError('VIEW_GUIDE_ANCHORS_MISMATCH')
                if start_review['equipment'] and re.search(
                    r'\b(?:no (?:held )?(?:equipment|items|weapons)|unarmed|sin (?:armas|equipo))\b',
                    facts.get('equipment', ''), flags=re.I):
                    raise WorkflowError('VIEW_GUIDE_EQUIPMENT_MISMATCH')
    return {**extra,'source':source,'payload':payload,'request':request,'workspace':workspace,'authorization':{'source':'session_request','request_authorized':True,'max_cost_usd':float(cap),'max_generation_attempts':attempts}},None

def _poll(value):
    if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or not 0<=value<=300:raise WorkflowError('POLL_SECONDS_INVALID')
    return value

def _transport(command, job_dir):
    # Never emit the key; child environment is an allowlist without Node preload/debug options.
    key=os.environ.get('FAL_KEY')
    if (not isinstance(key,str) or not key.strip()) and os.name=='nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Environment') as handle:key=winreg.QueryValueEx(handle,'FAL_KEY')[0]
        except OSError:key=None
    if not isinstance(key,str) or not key.strip():return {'state':'KEY_SETUP_REQUIRED','block_reason':'FAL_KEY_MISSING','retry_safe':True}
    env=transport_environment();env['FAL_KEY']=key
    args = [_node_exe(), str(SKILL_ROOT/'scripts/fal_sheet_transport.mjs'), command]
    if command not in ('video-rates','sheet-rates','h3-rates'):
        args.extend(['--job-dir', str(job_dir)])
    try:r=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,timeout=110,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:raise WorkflowError('TRANSPORT_INTERRUPTED') from None
    if len(r.stdout)>65536 or len(r.stderr)>65536:raise WorkflowError('TRANSPORT_RESPONSE_INVALID')
    try:value=json.loads(r.stdout)
    except (ValueError,UnicodeError):raise WorkflowError('TRANSPORT_RESPONSE_INVALID') from None
    if not isinstance(value,dict) or not isinstance(value.get('state'),str):raise WorkflowError('TRANSPORT_RESPONSE_INVALID')
    return value

def _managed(m):return 'task_ref' in m.get('request',{})


def _target(task,request,original,target_id=None):
    def matches(target):
        if request.get('action') == 'walk_turn' and target['requirements'].get('start_orientation') != request.get('start_orientation'):
            return False
        if request.get('guide_generation') and target['requirements'].get('guide_generation') != request['guide_generation']:
            return False
        return (target['source_sha256']==original and target['action']==request['action'] and target['orientation']==request['orientation']
                and all(key in request and request[key]==value for key,value in target['requirements'].items()))
    if target_id is None:
        candidates=[value for value in task['targets'].values() if matches(value)]
        if len(candidates)!=1:raise WorkflowError('TASK_TARGET_AMBIGUOUS' if len(candidates)>1 else 'TASK_SOURCE_MISMATCH')
        return candidates[0]
    target=task['targets'].get(target_id)
    if not target:raise WorkflowError('TASK_SOURCE_MISMATCH')
    if any(key not in request for key in target['requirements']):raise WorkflowError('TASK_POLICY_UNSUPPORTED')
    if not matches(target):raise WorkflowError('TASK_SOURCE_MISMATCH')
    return target


def _task_state(path,m,*,recover_bind=False):
    ref=m['request']['task_ref']
    if (not isinstance(ref,dict) or set(ref)!={'schema','task_id','task_manifest','authorization_sha256','target_id'}
            or ref['schema']!='sprite_task_ref_v1' or not isinstance(ref['task_manifest'],str)
            or str(Path(ref['task_manifest']).resolve())!=ref['task_manifest']):raise WorkflowError('TASK_SCOPE_MISMATCH')
    task=task_ledger.inspect_task(ref['task_manifest'])
    if task['task_id']!=ref['task_id'] or task['authorization_sha256']!=ref['authorization_sha256']:raise WorkflowError('TASK_SCOPE_MISMATCH')
    _target(task,m['request'],m['source']['sha256'],ref['target_id'])
    if task.get('history_status')=='pending':task_ledger.check_history_context(ref['task_manifest'],ref['target_id'])
    expected=dict(run_id=m['run_id'],target_id=ref['target_id'],scope_sha256=m['authorization_scope_sha256'],manifest_path=str(path))
    if m.get('derivation'):
        parent=m['derivation'].get('parent_run_id')
        if parent:expected['parent_run_id']=parent
    bound=task['runs'].get(m['run_id'])
    if bound is None and recover_bind:
        task_ledger.check_history_context(ref['task_manifest'],ref['target_id'])
        task_ledger.bind_run(ref['task_manifest'],expected);task=task_ledger.inspect_task(ref['task_manifest']);bound=task['runs'].get(m['run_id'])
    if bound!=expected:raise WorkflowError('TASK_SCOPE_MISMATCH')
    return task


def _task_context(path,m,a,role):
    return dict(task_ref=m['request']['task_ref'],run_manifest=str(path),run_id=m['run_id'],attempt_id=a['attempt_id'],operation_id=a['attempt_id']+':'+role)


def _verify_prepared(m,a):
    if m['request'].get('view_guides'):
        return guides.verify_prepared(Path(m['source']['path']).parent,a,m['request'],pixel_art=m['request']['pixel_art'])
    prepared=a['prepared'];source=Path(m['source']['path']);dest=source.parent/f'attempt-{a["index"]:02d}'/'prepared-source.png'
    with Image.open(source) as opened:im=opened.convert('RGBA')
    scale=min(1024/im.width,1024/im.height);size=[max(1,round(im.width*scale)),max(1,round(im.height*scale))];offset=[(1024-size[0])//2,(1024-size[1])//2]
    im=im.resize(tuple(size),Image.Resampling.NEAREST if m['request']['pixel_art'] else Image.Resampling.LANCZOS)
    expected=Image.new('RGB',(1024,1024),(110,110,110));expected.paste(im,tuple(offset),im.getchannel('A'))
    payload=io.BytesIO();expected.save(payload,format='PNG')
    record=dict(path=str(dest),sha256=hashlib.sha256(payload.getvalue()).hexdigest(),original_sha256=m['source']['sha256'],transform=dict(scale=scale,size=size,offset=offset,canvas=[1024,1024],background_rgb=[110,110,110]))
    if prepared!=record or dest.read_bytes()!=payload.getvalue():raise WorkflowError('TASK_SOURCE_PROVENANCE_MISMATCH')


def _verify_sampling(m,a):
    q=m['request'];record=a['sampling'];raw=_verified_raw(a['jobs']['primary'])
    indices = None
    if motion_review.applies(m):
        motion_review.receipt(m, a, require_pass=True)
        indices = a['raw_candidate']['indices']
        _, chosen = motion_review.candidate(m, a)
        if chosen != record['selection']:
            raise WorkflowError('TASK_SOURCE_PROVENANCE_MISMATCH')
    with tempfile.TemporaryDirectory(prefix='sprite-sampling-verify-') as temp:
        rebuilt=sample_video(raw,Path(temp),**motion_review.options(q, indices))
        if rebuilt['selection']!=record['selection']:raise WorkflowError('TASK_SOURCE_PROVENANCE_MISMATCH')
        actual=[record['grid_path'],record['selection_path'],*record['frame_paths']]
        expected=[rebuilt['grid_path'],rebuilt['selection_path'],*rebuilt['frame_paths']]
        if len(actual)!=len(expected) or any(Path(left).read_bytes()!=Path(right).read_bytes() for left,right in zip(actual,expected)):
            raise WorkflowError('TASK_SOURCE_PROVENANCE_MISMATCH')


def _review_evidence(path,m):return f'{path}#sha256={sha_file(path)};artifact_set={_review_target(m)}'


def _task_review_state(m,*,task=None,require_pass=False):
    """Live logical projection only; callers still validate their actual artifacts."""
    task=task or task_ledger.inspect_task(m['request']['task_ref']['task_manifest']);ref=m['request']['task_ref']
    if task['task_id']!=ref['task_id'] or task['authorization_sha256']!=ref['authorization_sha256']:raise WorkflowError('TASK_SCOPE_MISMATCH')
    run=task['runs'].get(m['run_id'])
    if not run or run['target_id']!=ref['target_id']:raise WorkflowError('TASK_SCOPE_MISMATCH')
    attempts=[attempt for attempt in task['attempts'].values() if attempt['run_id']==m['run_id'] and attempt['attempt_id']==m['attempts'][-1]['attempt_id']]
    if len(attempts)!=1 or not isinstance(attempts[0].get('effective_defects'),list):raise WorkflowError('TASK_STRATEGY_MISMATCH')
    attempt=attempts[0]
    if require_pass:
        if attempt['effective_defects']:raise WorkflowError('TASK_SOURCE_DEFECT_UNRESOLVED')
        if attempt.get('review',{}).get('decision')!='pass':raise WorkflowError('VISUAL_REVIEW_REQUIRED')
    return attempt


def _canonical_review_receipt(m,review):
    directory=Path(m['source']['path']).parent/f'attempt-{m["attempts"][-1]["index"]:02d}'
    for receipt in sorted(directory.glob('visual-review-*.json')):
        if re.fullmatch(r'visual-review-\d{3}\.json',receipt.name) and _review_evidence(receipt,m)==review['evidence']:
            report=read_json(receipt);defects=_validate_visual_report(m,report)
            if report['decision']!=review['decision'] or defects!=review['defects']:raise WorkflowError('VISUAL_REVIEW_TAMPERED')
            return receipt,report
    raise WorkflowError('VISUAL_REVIEW_TAMPERED')


def _record_task_review(path,m,report):
    defects=_validate_visual_report(m,report);attempt=_task_review_state(m)
    if report['decision']=='pass' and attempt.get('review',{}).get('decision')=='pass':
        canonical,original=_canonical_review_receipt(m,attempt['review'])
        if m['request'].get('alignment_policy'):
            from sprite_alignment_workflow import validate_body_review
            validate_body_review(m,original)
        _task_review_state(m,require_pass=True)
        return canonical  # A validated observation never replaces/re-PASSes its canonical ledger review.
    task_ledger.record_review(m['request']['task_ref']['task_manifest'],m['run_id'],m['attempts'][-1]['attempt_id'],report['decision'],defects,_review_evidence(path,m))
    if report['decision']=='pass':_task_review_state(m,require_pass=True)
    return path


def _guide_evidence(m, attempt):
    raw = _verified_raw(attempt['jobs']['primary'])
    receipt = raw.parent / 'guide-rejection.json'
    record = read_json(receipt)
    expected = dict(schema='guide_rejection_v1', original_sha256=m['source']['sha256'],
                    guide_sha256=sha_file(raw), orientation=m['request']['orientation'],
                    attempt_id=attempt['attempt_id'], run_id=m['run_id'], decision='reject')
    if (not isinstance(record,dict) or record != dict(expected, reason=record.get('reason'))
            or not isinstance(record['reason'],str) or not 1<=len(record['reason'].strip())<=2000):
        raise WorkflowError('GUIDE_REJECTION_TAMPERED')
    return dict(defect='guide:'+record['guide_sha256'], evidence=f'{receipt}#sha256={sha_file(receipt)}')


def reject_guide(manifest_path, attempt_id, guide_sha256, reason, *, guide_library=None):
    """Record a negative human camera/material decision. Never creates a paid attempt."""
    path=Path(manifest_path).expanduser().resolve()
    try:
        with run_lock(path.parent):
            path,m=_load(path)
            if (not _managed(m) or m['request'].get('guide_generation')!='single_pose_v1'
                    or m['state'] not in ('GUIDE_IMAGE_READY','GUIDE_REJECTED')):
                raise WorkflowError('GUIDE_REVIEW_UNAVAILABLE')
            attempt=m['attempts'][-1]
            raw=_verified_raw(attempt['jobs']['primary'])
            if (attempt_id!=attempt['attempt_id'] or guide_sha256!=sha_file(raw)
                    or not isinstance(reason,str) or not 1<=len(reason.strip())<=2000):
                raise WorkflowError('GUIDE_REJECTION_INVALID')
            receipt=raw.parent/'guide-rejection.json'
            source=m['source']['sha256']
            record=dict(schema='guide_rejection_v1',original_sha256=source, guide_sha256=guide_sha256,
                        orientation=m['request']['orientation'],attempt_id=attempt_id,run_id=m['run_id'],
                        decision='reject',reason=reason.strip())
            new_or_identical(receipt, encoded(record))
            denial=guides.rejection_path(guide_library or guides.LIBRARY, source, guide_sha256)
            denial.parent.mkdir(parents=True,exist_ok=True)
            new_or_identical(denial, encoded(dict(original_sha256=source,guide_sha256=guide_sha256)))
            evidence=_guide_evidence(m,attempt)
            task_ledger.record_review(m['request']['task_ref']['task_manifest'],m['run_id'],attempt_id,
                                      'reject',[evidence['defect']],evidence['evidence'])
            return _save(path,m,'GUIDE_REJECTED')
    except (OSError,TypeError,KeyError,ValueError) as error:
        return _result(path=path,reason=getattr(error,'code','GUIDE_REJECTION_INVALID'))


def _reconcile_reviews(path,m):
    if not _managed(m) or not m.get('attempts'):return
    a=m['attempts'][-1];directory=path.parent/f'attempt-{a["index"]:02d}'
    technical=directory/'cycle-rejection.json'
    if technical.exists():
        record=read_json(technical)
        if (set(record)!={'schema','run_id','attempt_id','code','raw_sha256'} or record['schema']!='sprite_technical_cycle_rejection_v1'
                or record['run_id']!=m['run_id'] or record['attempt_id']!=a['attempt_id'] or record['code'] not in CYCLE_REJECTIONS
                or record['raw_sha256']!=sha_file(_verified_raw(a['jobs']['primary']))):raise WorkflowError('TECHNICAL_REVIEW_TAMPERED')
        task_ledger.record_review(m['request']['task_ref']['task_manifest'],m['run_id'],a['attempt_id'],'reject',['technical_cycle:'+record['code']],f'{technical}#sha256={sha_file(technical)}')
        m.update(state='TECHNICAL_REJECTED',block_reason=record['code']);atomic_json(path,m)
    receipts=sorted(directory.glob('visual-review-*.json'))
    if not receipts:return
    _visual_context(m);records=[]
    for number,receipt in enumerate(receipts,1):
        if receipt.name!=f'visual-review-{number:03d}.json':raise WorkflowError('VISUAL_REVIEW_TAMPERED')
        report=read_json(receipt);_validate_visual_report(m,report);records.append((receipt,report))
    rejects=[item for item in records if item[1]['decision']=='reject'];current=_task_review_state(m).get('review')
    if rejects:
        receipt,report=rejects[0]
        if current and current['decision']=='reject':
            receipt,report=_canonical_review_receipt(m,current)
            if any(_review_evidence(candidate,m)!=current['evidence'] for candidate,_ in rejects):raise WorkflowError('TASK_REVIEW_CONFLICT')
    elif current:receipt,report=_canonical_review_receipt(m,current)
    else:receipt,report=records[0]
    if report['decision']=='pass' and m['request'].get('alignment_policy'):
        from sprite_alignment_workflow import validate_body_review
        validate_body_review(m,report)
    receipt=_record_task_review(receipt,m,report)
    m.update(visual_review={'path':str(receipt),'sha256':sha_file(receipt)},state=VISUAL_REJECTED if rejects else DELIVERABLE)
    atomic_json(path,m)


def _reservation_value(operation):return float(operation['amount_usd']) if operation['status']!='released' else 0


def _reservation_lag(job,operation,record,*,allowed=False):
    """Only ledger-recorded amounts (or initial zero) can be stale mirrors."""
    expected=_reservation_value(operation);manifest_value=job['reserved_usd']
    if (isinstance(record,dict) and type(record.get('reserved_usd')) in (int,float) and record=={'reserved_usd':expected}
            and type(manifest_value) in (int,float) and manifest_value==expected):return False
    values={0,float(operation['amount_usd']),float(operation['reservation']['amount_usd'])}
    values.update(float(quote['amount_usd']) for quote in operation['quote_history'])
    def historical(value):return type(value) in (int,float) and math.isfinite(value) and value in values
    if (not allowed or not historical(manifest_value) or (record is not None and (
            not isinstance(record,dict) or set(record)!={'reserved_usd'} or not historical(record['reserved_usd'])))):
        raise WorkflowError('RESERVATION_TAMPERED')
    return True


def _repair_reservation_mirrors(path,m):
    """Called only after full managed load while holding the run lifecycle lock."""
    if not _managed(m):return
    task=_task_state(path,m);changed=False
    for attempt in m['attempts']:
        for job in attempt['jobs'].values():
            operation=task['operations'].get(job['operation_id'])
            if not operation or not operation.get('execution_binding'):continue
            target=Path(job['path'])/'reservation.json';record=read_json(target) if target.exists() else None
            if _reservation_lag(job,operation,record,allowed=True):
                job['reserved_usd']=_reservation_value(operation)
                atomic_json(target,{'reserved_usd':job['reserved_usd']});changed=True
    if changed:atomic_json(path,m)


def _read_scope(path):
    path=Path(path).expanduser().resolve();root=path.parent
    installed=Path.home()/'.codex/skills'
    if root==SKILL_ROOT or SKILL_ROOT in root.parents or root==installed or installed in root.parents:raise WorkflowError('WORKSPACE_NOT_ALLOWED')
    m=read_json(path);scope=read_json(root/'scope.json')
    if (root/'scope.sha256').read_text().strip()!=scope_sha(scope) or m.get('authorization_scope_sha256')!=scope_sha(scope) or m.get('request')!=scope.get('request') or m.get('authorization')!=scope.get('authorization') or m.get('source')!=scope.get('source') or m.get('run_id')!=scope.get('run_id'):raise WorkflowError('SCOPE_TAMPERED')
    if m.get('schema_version')!=3 or not isinstance(m.get('attempts'),list):raise WorkflowError('STATE_INVALID')
    if m.get('derivation')!=scope.get('derivation'):raise WorkflowError('SCOPE_TAMPERED')
    return path,m,scope


def _checked_attempt_dirs(root, m, task, pending):
    """Only a matching, registered intent can explain one extra empty directory."""
    records = {item['attempt_id']: item for item in task['attempts'].values() if item['run_id'] == m['run_id']}
    expected = set()
    for number, attempt in enumerate(m['attempts'], 1):
        name = f'attempt-{number:02d}'
        expected.add(name)
        identity = m['run_id'] + ':' + name
        record = records.pop(identity, None)
        if (not record or attempt.get('attempt_id') != identity
                or attempt.get('strategy_sha256') != record['strategy_sha256']
                or attempt.get('intent_sha256') != record.get('intent_sha256')):
            raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    if pending is not None:
        if (not isinstance(pending, dict) or 'feedback' not in pending or 'correction' not in pending
                or pending.get('feedback') is not None and not isinstance(pending['feedback'], str)
                or not m['attempts'] and (pending['feedback'] is not None or pending['correction'] is not None
                                          or m['state'] not in ('INITIALIZED', 'BLOCKED', 'RUNTIME_REQUIRED'))
                or m['attempts'] and m['state'] not in ASSEMBLED | {motion_review.REJECTED, 'GUIDE_REJECTED', 'TECHNICAL_REJECTED',
                                                                     'REMOTE_REJECTED', 'FAILED', 'CANCELLED'}
                or encoded(pending) != encoded(_attempt_intent(m, pending['feedback'], pending['correction']))):
            raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
        record = records.pop(pending['attempt_id'], None)
        name = f"attempt-{pending['index']:02d}"
        directory = root / name
        if (record and (record.get('intent_sha256') != pending['sha256'] or record.get('plan_operation_ids')
                        or record.get('review') or record.get('raw_review_policy') != pending['raw_review_policy'])
                or any(pending['attempt_id'] + ':' + role in task['operations'] for role in ('primary', 'cleanup'))):
            raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
        if directory.exists():
            if (not record or not directory.is_dir() or directory.is_symlink() or directory.resolve() != directory
                    or any(directory.iterdir())):
                raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
            expected.add(name)
    actual = list(root.glob('attempt-*'))
    if (records or {p.name for p in actual} != expected
            or any(not p.is_dir() or p.is_symlink() or p.resolve() != p for p in actual)):
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')


def _load(path,*,recover_bind=False,allow_reservation_lag=False,allow_pending=False):
    path,m,scope=_read_scope(path);root=path.parent
    if 'pending_attempt' in m and (not _managed(m) or m.get('derivation') or m.get('mode') != 'whole_sheet'
            or m['request'].get('route') not in ('sheet', 'video') or not isinstance(m['pending_attempt'], dict)):
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    pending = m.pop('pending_attempt', None)
    if 'background_layer_scope' in m['request']:
        from background_provider import verify_scope
        verify_scope(m)
    if m.get('derivation') and m['request'].get('derivation_sha256')!=scope_sha(m['derivation']):raise WorkflowError('SCOPE_TAMPERED')
    if 'alignment_policy' in m['request'] and m['request']['alignment_policy']!='body_x_preserve_y_v1':raise WorkflowError('ALIGNMENT_POLICY_UNSUPPORTED')
    request = m['request']
    if 'video_model' in request or 'continuity_policy' in request:
        model = video_models.video_model(request)
        if (request['route'] != 'video' or
                request.get('continuity_policy') not in (None, video_models.CONTINUITY) or
                model in video_models.KLING_MODELS and request.get('continuity_policy') != video_models.CONTINUITY):
            raise WorkflowError('VIDEO_MODEL_REQUIRES_VIDEO')
    if 'sheet_review_policy' in m['request'] and (m['request']['route'] != 'sheet' or m['request']['sheet_review_policy'] != sheet_review.POLICY):
        raise WorkflowError('RAW_REVIEW_POLICY_REQUIRED')
    if (root/'regional-plan.json').exists() and not m.get('derivation') and m['request'].get('route')!='regional_video_inpaint_v1':
        raise WorkflowError('REGIONAL_CONTEXT_REQUIRED')
    if m['request'].get('route')=='regional_video_inpaint_v1' and not m.get('derivation'):
        from regional_video_workflow import validate_regional_attempt
        verified,manifest,_=validate_regional_attempt(path,require_artifacts=m.get('state') in ASSEMBLED)
        return verified,manifest
    if m['request'].get('route')=='endpoint_cycle_v1' and not m.get('derivation'):
        from endpoint_cycle_contract import validate_endpoint_attempt
        verified,manifest,_=validate_endpoint_attempt(path,require_artifacts=m.get('state') in ASSEMBLED)
        return verified,manifest
    source=Path(m['source']['path'])
    if source!=root/'source.png' or sha_file(source)!=m['source']['sha256']:raise WorkflowError('SOURCE_TAMPERED')
    if m['request'].get('view_guides') and not m.get('derivation'):
        guides.verify_snapshots(root, m['request'])
    managed=_managed(scope)
    if managed:task=_task_state(path,m,recover_bind=recover_bind and pending is None)
    if managed and not m.get('derivation'):
        _checked_attempt_dirs(root, m, task, pending)
    elif len(list(root.glob('attempt-*'))) != len(m['attempts']):
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    if len(m['attempts'])>m['authorization']['max_generation_attempts']:raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    for i,a in enumerate(m['attempts'],1):
        if a['index']!=i:raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
        if managed:
            cleanup=task['operations'].get(a['attempt_id']+':cleanup')
            if cleanup and 'deferred_config' in cleanup:
                plan=root/f'attempt-{i:02d}'/'cleanup-plan'/'plan.json'
                if plan.is_symlink() or plan.read_bytes()!=encoded(cleanup['deferred_config']):raise WorkflowError('TASK_PLAN_INVALID')
        for role,j in a['jobs'].items():
            if role not in {'primary','cleanup'} or Path(j['path'])!=root/f'attempt-{i:02d}'/role:raise WorkflowError('JOB_CONFIG_TAMPERED')
            config=read_json(Path(j['path'])/'config.json')
            config_hash=scope_sha(config)
            authorization={'request_authorized':True,'scope_sha256':m['authorization_scope_sha256']}
            if managed:authorization['task_context']=_task_context(path,m,a,role)
            if config_hash!=j['config_sha256'] or (Path(j['path'])/'config.sha256').read_text().strip()!=config_hash or config.get('max_cost_usd',float('inf'))>m['authorization']['max_cost_usd'] or config.get('authorization')!=authorization:raise WorkflowError('JOB_CONFIG_TAMPERED')
            if managed and (config['max_cost_usd']!=m['authorization']['max_cost_usd'] or j.get('operation_id')!=a['attempt_id']+':'+role
                            or j.get('config_file_sha256')!=sha_file(Path(j['path'])/'config.json')):raise WorkflowError('JOB_CONFIG_TAMPERED')
            reservation=Path(j['path'])/'reservation.json'
            if not managed and reservation.exists() and read_json(reservation)!= {'reserved_usd':j['reserved_usd']}:raise WorkflowError('RESERVATION_TAMPERED')
            if j['state']=='DOWNLOADED':_verified_raw(j)
            if managed:
                op=task['operations'].get(j['operation_id'])
                if op and op.get('execution_binding'):
                    from sprite_task_bridge import check_context
                    binding=op['execution_binding']
                    check_context(dict(schema='sprite_transport_context_v1',job_dir=j['path'],config_sha256=binding['config_sha256'],config_file_sha256=j['config_file_sha256'],source_sha256=config['source']['sha256']))
                    _reservation_lag(j,op,read_json(reservation) if reservation.exists() else None,allowed=allow_reservation_lag)
                elif reservation.exists() and read_json(reservation)!={'reserved_usd':j['reserved_usd']}:raise WorkflowError('RESERVATION_TAMPERED')
        if managed and request.get('guide_generation')=='single_pose_v1':
            review=next(t for t in task['attempts'].values() if t['run_id']==m['run_id']
                        and t['attempt_id']==a['attempt_id']).get('review',{})
            if any(d.startswith('guide:') for d in review.get('defects',[])):
                evidence=_guide_evidence(m,a)
                if review!=dict(decision='reject',defects=[evidence['defect']],evidence=evidence['evidence']):
                    raise WorkflowError('GUIDE_REJECTION_TAMPERED')
                if i==len(m['attempts']):
                    m['state']='GUIDE_REJECTED'
            elif i==len(m['attempts']) and m['state']=='GUIDE_REJECTED':
                raise WorkflowError('GUIDE_REJECTION_TAMPERED')
        if a.get('prepared') and sha_file(a['prepared']['path'])!=a['prepared']['sha256']:raise WorkflowError('SOURCE_TAMPERED')
        if managed and a.get('prepared'):_verify_prepared(m,a)
        if motion_review.applies(m) and ('raw_preview' in a or a.get('sampling') or 'cleanup' in a['jobs']):
            motion_review.receipt(m, a, require_pass=bool(a.get('sampling') or 'cleanup' in a['jobs']))
        if sheet_review.applies(m) and ('sheet_preview' in a or 'cleanup' in a['jobs'] or 'raw_review_sha256' in a or 'sheet_followup' in a):
            cleaning = 'cleanup' in a['jobs']
            receipt = sheet_review.receipt(m, a, require_cleanup=cleaning)
            if cleaning and (not receipt or a.get('raw_review_sha256') != receipt[1]):
                raise WorkflowError('RAW_REVIEW_TAMPERED')
            report = read_json(receipt[0]) if receipt else None
            if i == len(m['attempts']) and m['state'] in (sheet_review.APPROVED, sheet_review.UNCERTAIN, sheet_review.REJECTED):
                if not receipt:
                    raise WorkflowError('RAW_APPROVAL_REQUIRED')
                states = {'pass': sheet_review.APPROVED, 'needs_cleanup': sheet_review.UNCERTAIN, 'reject': sheet_review.REJECTED}
                if m['state'] != states[report['decision']] or a.get('raw_review_sha256') != receipt[1]:
                    raise WorkflowError('RAW_REVIEW_TAMPERED')
            expected = _obscured_checks(report) if report and a.get('raw_review_sha256') else {}
            if a.get('sheet_followup', {}) != expected:
                raise WorkflowError('RAW_REVIEW_TAMPERED')
        if managed and a.get('sampling'):_verify_sampling(m,a)
    if 'manus' in request and not m.get('derivation'):
        manus_video.check_run(m)
    if _result(manifest=m)['spent_estimate_usd']>m['authorization']['max_cost_usd']+1e-10:raise WorkflowError('RESERVATION_TAMPERED')
    if m.get('derivation'):
        if m['state'] not in ASSEMBLED:raise WorkflowError('ALIGNMENT_PROOF_INVALID')
        from sprite_alignment_workflow import verify_alignment
        verify_alignment(m)
        parent=read_json(root/'derivation/parent-manifest.json')
        if parent.get('request',{}).get('view_guides') or 'manus' in parent.get('request',{}):
            _, live = _load(m['derivation']['parent_manifest'])
            if live['authorization_scope_sha256'] != m['derivation']['parent_scope_sha256']:
                raise WorkflowError('ALIGNMENT_PROOF_INVALID')
            if 'manus' in parent['request']:
                _verify_artifacts(live)
                if _review_target(live) != _review_target(parent) or live['attempts'] != parent['attempts']:
                    raise WorkflowError('ALIGNMENT_PROOF_INVALID')
                if live['state'] == VISUAL_REJECTED:
                    defects = _validate_visual_report(live,read_json(live['visual_review']['path']))
                    if not defects or not all(d.startswith('position_x:') for d in defects):
                        raise WorkflowError('TASK_SOURCE_DEFECT_UNRESOLVED')
        if parent.get('request',{}).get('route')=='regional_video_inpaint_v1':
            if parent.get('derivation'):
                _,live=_load(m['derivation']['parent_manifest'])
            else:
                from regional_video_workflow import validate_regional_attempt
                _,live,_=validate_regional_attempt(m['derivation']['parent_manifest'],require_artifacts=True)
            _verify_visual_state(live)
            if (any(live.get(k)!=parent.get(k) for k in ('run_id','source','request','authorization_scope_sha256','visual_review','state'))
                    or _review_target(live)!=_review_target(parent)):
                raise WorkflowError('ALIGNMENT_PROOF_INVALID')
    if pending is not None:
        if m['state'] in ASSEMBLED:
            _verify_visual_state(m)
        if not allow_pending:
            raise WorkflowError('ATTEMPT_RECOVERY_REQUIRED')
        m['pending_attempt'] = pending
    return path,m

def _verify_artifacts(m):
    if not m.get('attempts'):raise WorkflowError('ARTIFACT_TAMPERED')
    active=m['attempts'][-1];directory=Path(m['source']['path']).parent/f'attempt-{active["index"]:02d}'/'artifacts'
    expected={'sheet':str(directory/'sprite-sheet.png'),'preview_gif':str(directory/'preview.gif'),'contact':str(directory/'contact.png'),'qa_report':str(directory/'qa.json'),'frames':[str(directory/f'frame-{i+1:02d}.png') for i in range(m['request']['frames'])]}
    if m.get('artifact_paths')!=expected:raise WorkflowError('ARTIFACT_TAMPERED')
    required=[]
    for value in expected.values():required.extend(value if isinstance(value,list) else [value])
    if active.get('sampling'):required.extend([active['sampling']['selection_path'],active['sampling']['grid_path'],*active['sampling']['frame_paths']])
    if set(m.get('artifact_hashes',{}))!=set(required):raise WorkflowError('ARTIFACT_TAMPERED')
    for name,digest in m.get('artifact_hashes',{}).items():
        try:actual=sha_file(name)
        except (OSError,WorkflowError):raise WorkflowError('ARTIFACT_TAMPERED') from None
        if actual!=digest:raise WorkflowError('ARTIFACT_TAMPERED')
    if not m.get('artifact_hashes'):raise WorkflowError('ARTIFACT_TAMPERED')

def inspect(manifest_path):
    try:
        path,m=_load(manifest_path)
        if m['state'] in ASSEMBLED:_verify_visual_state(m)
        return _result(m['state'],path,m,m.get('block_reason'),m.get('retry_safe',False))
    except (OSError,ValueError,KeyError,TypeError) as e:
        reason=getattr(e,'code','STATE_INVALID')
        return _result(path=manifest_path,reason=reason,retry=reason=='ATTEMPT_RECOVERY_REQUIRED')


def _visual_context(m):
    _verify_artifacts(m)
    frames=[]
    for path in m['artifact_paths']['frames']:
        with Image.open(path) as image:frames.append(image.convert('RGBA'))
    m['consistency']=consistency_diagnostics(frames)


def _validate_equipment_frames(request, report):
    subject = request['motion_profile']['subject']
    span = subject.get('equipment_span')
    track_wrist = 'free_arm' in subject
    if span is None and not track_wrist:
        return
    rows = report.get('equipment_frames')
    if not isinstance(rows, list) or len(rows) != request['frames']:
        raise WorkflowError('EQUIPMENT_FRAME_EVIDENCE_REQUIRED')
    wrist_offsets = set()
    depth = request['motion_profile']['schema'] == 'directional_action_v1'
    visible_grips = 0
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or type(row.get('frame')) is not int or row['frame'] != index:
            raise WorkflowError('EQUIPMENT_FRAME_EVIDENCE_REQUIRED')
        if span is not None and not _span_at_requested_precision(span['target_px'], row.get('span_px'), request['canvas']):
            raise WorkflowError('EQUIPMENT_SPAN_UNVERIFIED')
        grip = row.get('grip')
        if track_wrist and grip not in ('confirmed', 'occluded'):
            raise WorkflowError('EQUIPMENT_GRIP_UNVERIFIED')
        if track_wrist:
            if 'free_wrist_xy' not in row:
                raise WorkflowError('EQUIPMENT_FRAME_EVIDENCE_REQUIRED')
            if grip == 'confirmed':
                visible_grips += 1
            position = row['free_wrist_xy']
            if position is not None:
                if (not isinstance(position, list) or len(position) != 2
                        or any(type(v) not in (int, float) or not -bound <= v <= bound
                               for v, bound in zip(position, request['canvas']))):
                    raise WorkflowError('FREE_ARM_MOTION_UNVERIFIED')
                wrist_offsets.add(tuple(position) if depth else position[0])
    if track_wrist and visible_grips < 2:
        raise WorkflowError('EQUIPMENT_GRIP_UNVERIFIED')
    if track_wrist and len(wrist_offsets) < 2:
        raise WorkflowError('FREE_ARM_MOTION_UNVERIFIED')


def _span_at_requested_precision(target_text, interval, canvas):
    if not isinstance(interval, list) or len(interval) != 2:
        return False
    try:
        target = action_profiles.positive_pixels(target_text)
        low, high = (action_profiles.positive_pixels(v) for v in interval)
    except ValueError:
        return False
    with localcontext() as context:
        context.prec = 100  # Both fixed-point inputs are bounded to 48 characters.
        unit = Decimal(1).scaleb(target.as_tuple().exponent)
        return (low <= high and high * high <= sum(size * size for size in canvas)
                and all(v.quantize(unit, rounding=ROUND_HALF_UP) == target for v in (low, high)))


def _validate_visual_report(m, report):
    if not isinstance(report,dict):raise WorkflowError('VISUAL_REVIEW_INVALID')
    if report.get('artifact_set_sha256')!=_review_target(m):raise WorkflowError('VISUAL_REVIEW_STALE')
    decision=report.get('decision');checks=report.get('checks')
    if decision not in {'pass','reject'} or not isinstance(checks,dict) or set(checks)!=VISUAL_CHECKS:
        raise WorkflowError('VISUAL_REVIEW_INVALID')
    def text_present(value):return isinstance(value,str) and 10<=len(value.strip())<=4000
    for check in checks.values():
        if not isinstance(check,dict) or check.get('status') not in {'pass','fail'} or not text_present(check.get('notes')):
            raise WorkflowError('VISUAL_REVIEW_INVALID')
    failures=any(check['status']=='fail' for check in checks.values())
    if (decision=='pass' and failures) or (decision=='reject' and not failures):raise WorkflowError('VISUAL_REVIEW_INVALID')
    if decision=='pass':
        pending = _sheet_followup(m)
        if pending:
            recheck = report.get('sheet_recheck')
            if not isinstance(recheck, dict) or set(recheck) != set(pending):
                raise WorkflowError('SHEET_CLEANUP_RECHECK_REQUIRED')
            for name, original in pending.items():
                checked = recheck[name]
                cells = checked.get('frames') if isinstance(checked, dict) else None
                if (not isinstance(cells, list) or any(type(i) is not int or not 1 <= i <= m['request']['frames'] for i in cells)
                        or len(set(cells)) != len(cells) or not set(original['frames']).issubset(cells)
                        or checked.get('status') != 'pass' or not text_present(checked.get('notes'))
                        or ' '.join(checked['notes'].casefold().split()) == ' '.join(original['notes'].casefold().split())):
                    raise WorkflowError('SHEET_CLEANUP_RECHECK_REQUIRED')
        anchors=report.get('scale_anchors')
        if not isinstance(anchors,list) or len(anchors)<2 or any(not isinstance(a,dict) or not isinstance(a.get('name'),str) or not a['name'].strip() or not text_present(a.get('notes')) for a in anchors):
            raise WorkflowError('VISUAL_REVIEW_INVALID')
        if len({a['name'].strip().lower() for a in anchors})<2:raise WorkflowError('VISUAL_REVIEW_INVALID')
        if m['request'].get('motion_profile'):
            observed = {a['name'].strip().casefold() for a in anchors}
            expected = m['request']['motion_profile']['subject']['scale_anchors']
            missing=[name for name in expected if name.casefold() not in observed]
            if missing:
                error=WorkflowError('SOURCE_SCALE_ANCHORS_REQUIRED')
                error.missing_scale_anchors=missing
                raise error
            _validate_equipment_frames(m['request'], report)
    findings=report.get('flagged_frame_findings',[])
    if not isinstance(findings,list):raise WorkflowError('VISUAL_REVIEW_INVALID')
    seen=set()
    for item in findings:
        if not isinstance(item,dict) or type(item.get('frame')) is not int or not 1<=item['frame']<=m['request']['frames'] or not text_present(item.get('notes')) or item['frame'] in seen:
            raise WorkflowError('VISUAL_REVIEW_INVALID')
        seen.add(item['frame'])
    if decision=='pass' and not set(m['consistency']['flagged_frames']).issubset(seen):
        raise WorkflowError('FLAGGED_FRAMES_UNREVIEWED')
    repairable=report.get('repairable_defects',[]);mapping={};kinds=set()
    rules={
        'framing':('position_x',{'all_frames_inspected','only_horizontal_body_translation','no_clipping_or_missing_pixels','no_y_scale_pose_anatomy_change'}),
        'background':('alpha_edge',{'all_frames_inspected','only_exterior_alpha_edge_residue','no_missing_subject_pixels','no_rgb_anatomy_pose_change'})}
    if not isinstance(repairable,list) or len(repairable)>2:raise WorkflowError('VISUAL_REVIEW_INVALID')
    for entry in repairable:
        if not isinstance(entry,dict) or set(entry)!={'check','kind','frame_findings','attestations'}:raise WorkflowError('VISUAL_REVIEW_INVALID')
        check=entry['check'];kind=entry['kind']
        if (not isinstance(check,str) or not isinstance(kind,str) or check not in rules or kind!=rules[check][0]
                or check in mapping or kind in kinds or decision!='reject' or checks[check]['status']!='fail'):raise WorkflowError('VISUAL_REVIEW_INVALID')
        attestations=entry['attestations']
        if not isinstance(attestations,dict) or set(attestations)!=rules[check][1] or any(value is not True for value in attestations.values()):raise WorkflowError('VISUAL_REVIEW_INVALID')
        findings=entry['frame_findings'];frames=set()
        if not isinstance(findings,list) or not findings:raise WorkflowError('VISUAL_REVIEW_INVALID')
        for finding in findings:
            if (not isinstance(finding,dict) or set(finding)!={'frame','notes'} or type(finding['frame']) is not int
                    or not 1<=finding['frame']<=m['request']['frames'] or finding['frame'] in frames or not text_present(finding['notes'])):raise WorkflowError('VISUAL_REVIEW_INVALID')
            frames.add(finding['frame'])
        mapping[check]=kind;kinds.add(kind)
    # JSON object order is not semantic. Canonical check-name order is shared
    # before archival/ledger submission and when replaying an encoded receipt.
    return [mapping.get(name,name)+':'+checks[name]['notes'].strip() for name in sorted(checks) if checks[name]['status']=='fail']


def _verify_visual_state(m):
    _visual_context(m)
    # The semantic report validator is shared with native workflows and stays pure.
    if m.get('derivation'):
        from sprite_alignment_workflow import verify_alignment
        verify_alignment(m)
    try:
        directory=Path(m['source']['path']).parent/f'attempt-{len(m["attempts"]):02d}'
        if m['state']!=READY:
            receipt=m['visual_review'];path=Path(receipt['path'])
            if path.parent!=directory or not re.fullmatch(r'visual-review-\d{3}\.json',path.name) or sha_file(path)!=receipt['sha256']:
                raise WorkflowError('VISUAL_REVIEW_TAMPERED')
            report=read_json(path);_validate_visual_report(m,report)
            if report['decision']=='pass' and m.get('request',{}).get('alignment_policy'):
                from sprite_alignment_workflow import validate_body_review
                validate_body_review(m,report)
            if (report['decision']=='pass')!=(m['state']==DELIVERABLE):raise WorkflowError('VISUAL_REVIEW_TAMPERED')
        # A receipt can survive an interrupted manifest save. Rejects are
        # authoritative; orphan passes never grant delivery implicitly.
        for number,path in enumerate(sorted(directory.glob('visual-review-*.json')),1):
            if path.name!=f'visual-review-{number:03d}.json':raise WorkflowError('VISUAL_REVIEW_TAMPERED')
            report=read_json(path);_validate_visual_report(m,report)
            if report['decision']=='reject':
                m['visual_review']={'path':str(path),'sha256':sha_file(path)}
                m['state']=VISUAL_REJECTED
        if _managed(m) and m['state']==DELIVERABLE:_task_review_state(m,require_pass=True)
    except WorkflowError as error:
        if error.code in {'ALIGNMENT_REQUIRED','ALIGNMENT_PROOF_INVALID','ALIGNMENT_POLICY_UNSUPPORTED','BODY_ALIGNMENT_REVIEW_INVALID','TASK_SOURCE_DEFECT_UNRESOLVED','VISUAL_REVIEW_REQUIRED','TASK_SCOPE_MISMATCH','TASK_STRATEGY_MISMATCH'}:raise
        raise WorkflowError('VISUAL_REVIEW_TAMPERED') from None
    except (OSError,KeyError,ValueError,TypeError):raise WorkflowError('VISUAL_REVIEW_TAMPERED') from None


def record_visual_review(manifest_path, review_file):
    path=Path(manifest_path).expanduser().resolve();m=None
    try:
        path,m=_load(path)
        with run_lock(path.parent):
            path,m=_load(path)
            _reconcile_reviews(path,m)
            if m['state'] not in ASSEMBLED:raise WorkflowError('VISUAL_REVIEW_REQUIRES_ARTIFACTS')
            _verify_visual_state(m)
            report=read_json(Path(review_file));_validate_visual_report(m,report)
            if _managed(m) and m.get('visual_review') and read_json(m['visual_review']['path'])==report:
                return _result(m['state'],path,m)
            if m['state']==VISUAL_REJECTED and report['decision']=='pass':
                raise WorkflowError('REJECTED_ARTIFACTS_REQUIRE_REVISION')
            if _managed(m) and _task_review_state(m).get('review',{}).get('decision')=='reject':
                raise WorkflowError('TASK_REVIEW_CONFLICT')
            if report['decision']=='pass' and m.get('request',{}).get('alignment_policy'):
                from sprite_alignment_workflow import validate_body_review
                validate_body_review(m,report)
            directory=path.parent/f'attempt-{len(m["attempts"]):02d}'
            number=len(list(directory.glob('visual-review-*.json')))+1
            receipt=directory/f'visual-review-{number:03d}.json'
            new_or_identical(receipt,encoded(report))
            if _managed(m):receipt=_record_task_review(receipt,m,report)
            m['visual_review']={'path':str(receipt),'sha256':sha_file(receipt)}
            return _save(path,m,DELIVERABLE if report['decision']=='pass' else VISUAL_REJECTED)
    except (OSError,ValueError,KeyError,TypeError) as e:
        more={}
        if hasattr(e,'missing_scale_anchors'):
            more['missing_scale_anchors']=e.missing_scale_anchors
        return _result(path=path,manifest=m,reason=getattr(e,'code','VISUAL_REVIEW_INVALID'),**more)


def export_artifacts(manifest_path, output_dir):
    from sheet_workflow_state import checked_bytes
    path=Path(manifest_path).expanduser().resolve();m=None
    try:
        path,m=_load(path)
        with run_lock(path.parent):
            path,m=_load(path)
            _reconcile_reviews(path,m)
            if m['state'] not in ASSEMBLED:raise WorkflowError('VISUAL_REVIEW_REQUIRED')
            _verify_visual_state(m)
            if m['state']==READY and m.get('request',{}).get('alignment_policy'):
                from sprite_alignment_workflow import verify_alignment
                verify_alignment(m)
            if m['state']!=DELIVERABLE:raise WorkflowError(VISUAL_REJECTED if m['state']==VISUAL_REJECTED else 'VISUAL_REVIEW_REQUIRED')
            destination=Path(output_dir).expanduser().resolve()
            installed=Path.home()/'.codex/skills'
            if any(destination==p or p in destination.parents for p in (installed,SKILL_ROOT,path.parent)):
                raise WorkflowError('WORKSPACE_NOT_ALLOWED')
            files=[Path(p) for value in m['artifact_paths'].values() for p in (value if isinstance(value,list) else [value])]
            payloads={destination/p.name:checked_bytes(p,m['artifact_hashes'][str(p)],'ARTIFACT_TAMPERED') for p in files}
            review=m['visual_review']
            receipt=checked_bytes(review['path'],review['sha256'],'VISUAL_REVIEW_TAMPERED')
            if m.get('derivation'):
                from sprite_alignment_workflow import export_provenance
                payloads.update(export_provenance(m,destination))
            receipt_path=destination/'visual-review.json'
            for target,payload in (*payloads.items(),(receipt_path,receipt)):
                if target.exists() and (not target.is_file() or target.read_bytes()!=payload):raise WorkflowError('OUTPUT_CONFLICT')
            if _managed(m):_task_review_state(m,require_pass=True)
            destination.mkdir(parents=True,exist_ok=True)
            for target,payload in payloads.items():
                target.parent.mkdir(parents=True,exist_ok=True);new_or_identical(target,payload)
            if any(target.read_bytes()!=payload for target,payload in payloads.items()):raise WorkflowError('OUTPUT_CONFLICT')
            new_or_identical(receipt_path,receipt)
            if (sha_file(receipt_path)!=review['sha256']
                    or any(target.read_bytes()!=payload for target,payload in payloads.items())):
                raise WorkflowError('OUTPUT_CONFLICT')
            exported={key:[str(destination/Path(p).name) for p in value] if isinstance(value,list) else str(destination/Path(value).name) for key,value in m['artifact_paths'].items()}
            return _result(DELIVERABLE,path,m,delivery_artifact_paths=exported,export_directory=str(destination))
    except (OSError,ValueError,KeyError,TypeError) as e:
        return _result(path=path,manifest=m,reason=getattr(e,'code','EXPORT_FAILED'))

def _prompt(q,feedback):
    if 'background_layer_scope' in q:
        from background_provider import prompt
        return prompt(q)
    if q.get('continuity_policy') and q.get('motion_profile'):
        profile = q['motion_profile']
        view = views.view_description(q['orientation']) if q['orientation'] in guides.VIEWS else q['orientation']
        if q.get('start_orientation'):
            view = views.view_description(q['start_orientation']) + ' to ' + view
        observations = json.dumps(profile['subject'], ensure_ascii=False)
        sequence = [p['description'] for p in profile['phases']]
        ending = 'Close one complete cycle through its first pose.' if q['loop'] else 'Perform the action once and finish in its natural final pose.'
        instruction = (f"Animate {q.get('requested_action', q['action'])}, {view}. {q.get('description') or ''} "
                       f"One continuous fixed-camera shot, flat neutral gray background, full silhouette in frame. "
                       f"Match the original drawing, colors and scale. Track the same landmarks, contacts and attachments "
                       f"through successive poses and occlusions. {ending} Source observations {observations}.")
        if q.get('view_guides'):
            guide = q['view_guides']['start']
            attachments = {item['item']:item['guide_limb'] for item in guide['review']['equipment']}
            instruction += f" Retain guide attachments {json.dumps(attachments, ensure_ascii=False)}."
            if q['action'] == 'walk_turn':
                instruction += f" Enter and exit on support {guide['support']}."
        if feedback:
            instruction += f" Correction requested {feedback}."
        prompt = instruction + ' Ordered phases. ' + ' '.join(sequence)
        if q.get('video_model') in (video_models.KLING_3, video_models.KLING_26) and len(prompt) > 2500:
            prompt = instruction + ' Ordered phases. ' + ', '.join(p['id'] for p in profile['phases'])
        return prompt
    details=json.dumps({'action':q['action'],'orientation':q['orientation'],'description':q['description'],'correction':feedback},ensure_ascii=False)
    if q.get('requested_action'):
        details += ' Original action wording: ' + json.dumps(q['requested_action'],ensure_ascii=False)
    drawing = ('Match the original PNG at native scale in every view and pose. Keep its contour treatment, '
               'palette, local contrast and the size and spacing of its marks. Preserve hard pixel clusters '
               'where they occur and soft transitions where the original uses them. ')
    shared=f'Preserve the exact source character identity, silhouette and clothing. {drawing}Full body always visible with safe margins. Fixed camera and constant character scale. No automatic mirroring. Requested action and orientation as JSON data: {details}. Nose, torso and toes point toward the requested page edge. No environment, grid lines, text, outline glow or added objects. '
    if q.get('guide_generation') == 'single_pose_v1':
        view = views.view_description(q['orientation'])
        return ('Create one isolated full-body reference pose from the supplied original character PNG. '
                f'Depict the same character in {view}. Fixed orthographic game camera at the original height. '
                'Center the body at the same scale within the square. Keep original proportions, '
                'clothing, anatomy and every attachment on its anatomical limb. ' + drawing + 'Draw the newly visible surfaces. '
                'Use a featureless neutral gray background, a single pose, clear support and safe margins. '
                + details)
    if q.get('camera_view_policy'):
        view = views.view_description(q['orientation'])
        facing = ('Turn on planted and alternating walking supports from ' +
                  views.view_description(q['start_orientation']) + ' to ' + view) if q['action']=='walk_turn' else 'Hold ' + view
        shared = shared.replace('Nose, torso and toes point toward the requested page edge.',
                                facing + '. Lock camera distance and horizontal body center; preserve natural vertical bounce.')
    gait='For walk/run, show opposite near/far leg contacts: near leg forward and far leg back, passing pose, far leg forward and near leg back, opposite passing pose. Knees and feet must alternate with a complete weight transfer. ' if q['action'] in {'walk','run'} else ''
    if q.get('motion_profile'):
        gait = action_profiles.profile_prompt(q['motion_profile']) + ' '
        if q.get('view_guides'):
            initial = q['view_guides']['start']
            ownership = {item['item']:item['guide_limb'] for item in initial['review']['equipment']}
            gait += 'Keep this anatomical attachment map across all projections: ' + json.dumps(ownership, ensure_ascii=False) + '. '
            if q['action'] == 'walk_turn':
                gait += 'Start and finish on anatomical support ' + initial['support'] + '. '
        if q['motion_profile']['subject'].get('equipment_span'):
            width, height = q['canvas']
            gait += (f'The named pixel span is measured in one final {width} x {height} pixel frame. '
                     'Keep that proportion of the frame throughout the action. ')
    elif q.get('other_anatomy'):
        gait = 'Use the visible anatomy described from the source: ' + json.dumps(q['other_anatomy'],ensure_ascii=False) + '. '
    if q['route']=='video':
        ending='Smooth complete repeating motion cycle. Return to the initial pose at the end.' if q['loop'] else 'Perform the complete requested action once with a natural start and finish.'
        return shared+gait+'Animate naturally in place on a perfectly flat neutral gray background. No camera movement or sliding. '+ending
    phases=[{'frame':i+1,'cycle_phase':round(i/q['frames'],4)} for i in range(q['frames'])]
    layout = f'Create exactly {q["frames"]} distinct sequential full-body poses in a uniform {q["columns"]}-column by {q["rows"]}-row grid, read left to right then top to bottom. '
    if q.get('cell_facing'):
        layout += f'This is the time order. In every pose the character faces toward the {q["cell_facing"]} edge of its own cell. '
    return shared+gait+layout+f'Keep each pose strictly inside its cell. Leave {q["columns"]*q["rows"]-q["frames"]} trailing cells empty. Transparent background, no visible dividers. Phase schedule: '+json.dumps(phases)

def _save(path,m,state=None,reason=None,retry=False):
    if state is not None:m.update(state=state,block_reason=reason,retry_safe=retry)
    atomic_json(path,m)
    return _result(m['state'],path,m,m.get('block_reason'),m.get('retry_safe',False))


def _official_markdown_pricing(document, model):
    document = re.sub(r'<!--.*?-->', '', document, flags=re.DOTALL)
    if '<!--' in document or '-->' in document:
        raise WorkflowError('PRICE_RECEIPT_INVALID')
    sections = {}
    current = parent = fence = None
    for line in document.splitlines():
        marker = re.fullmatch(r' {0,3}(`{3,}|~{3,})(.*)', line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        # Model URLs in inline code may contain <endpoint-id>, outside pricing evidence.
        if re.search(r'</?[A-Za-z][\w:-]*(?:\s[^<>]*)?/?>', re.sub(r'`[^`]*`', '', line)):
            raise WorkflowError('PRICE_RECEIPT_INVALID')
        heading = re.fullmatch(r' {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*', line)
        if heading and len(heading[1]) != 2 and heading[2].lower() in {'overview', 'pricing'}:
            raise WorkflowError('PRICE_RECEIPT_INVALID')
        if heading and (len(heading[1]) <= 2 or parent == 'api information'):
            level, title = len(heading[1]), heading[2].lower()
            if level <= 2:
                parent = title if level == 2 else None
                current = parent if parent in {'overview', 'pricing'} else None
            else:
                current = title if title == 'input schema' else None
            if current:
                if current in sections:raise WorkflowError('PRICE_RECEIPT_INVALID')
                sections[current] = []
        elif current:
            sections[current].append(line)
    if fence or 'pricing' not in sections:raise WorkflowError('PRICE_RECEIPT_INVALID')
    for label, value in [('Endpoint', 'https://fal.run/' + model), ('Model ID', model)]:
        prefix = f'- **{label}**:'
        overview = [re.sub(r'^ {0,3}', '', line).rstrip() for line in sections.get('overview', [])]
        fields = [line for line in overview if line.startswith(prefix)]
        if fields != [f'{prefix} `{value}`']:raise WorkflowError('PRICE_RECEIPT_INVALID')
    pricing = '\n'.join(sections['pricing'])
    if re.search(r'^(?: {4}|\t|>)', pricing, re.MULTILINE):
        raise WorkflowError('PRICE_RECEIPT_INVALID')
    text = ' '.join(pricing.replace('**', '').split()).removesuffix(' For more details, see [fal.ai pricing](https://fal.ai/pricing).')
    return text, '\n'.join(sections.get('input schema', []))


def _markdown_public_rates(document, model, retrieved_day, account_base=None):
    """Reproduce the rates from the direct model's archived Pricing section."""
    text, input_schema = _official_markdown_pricing(document, model)
    number = r'[0-9]+(?:\.[0-9]+)?'
    if model == NANO:
        formula = (rf'Your request will cost \$({number}) per image\. '
                   rf'(?:For \${number}, you can run this model [0-9]+ times\. )?'
                   rf'2K and 4K outputs will be charged at ({number}) times and {number} times the standard rate, respectively\.'
                   rf'(?: 0\.5K \(512px\) resolution outputs will be charged at {number} times the standard rate\.)?'
                   rf'(?: If web search is used, an additional \${number} will be charged\.)?'
                   rf'(?: If high thinking is used, an additional \$({number}) will be charged\.)?'
                   r'(?: Note: Pricing is subject to change\.)?')
        match = re.fullmatch(formula, text)
        if not match:raise WorkflowError('PRICE_RECEIPT_INVALID')
        if match[3]:
            fields = [field for field in re.split(r'^(?=- \*\*`)', input_schema, flags=re.MULTILINE)
                      if field.startswith('- **`thinking_level`** ')]
            if (len(fields) != 1 or "Omit to use the provider default ('minimal')" not in fields[0]
                    or len(re.findall(r'\bdefault\b', fields[0], re.IGNORECASE)) != 1):
                raise WorkflowError('PRICE_RECEIPT_INVALID')
        return Decimal(match[1]), Decimal(match[2])

    # Undated quotes must include an exact 768p example. No discount inference.
    price = r'\$((?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,16})?)'
    prefix = r'Billing is calculated per second of (?:video generated|output video)\. '
    triple = (rf'(?:Video costs |Rates are )?{price} per second at 480p, {price} per second at 768p, and {price} per second at 1080p',
              rf'(?:Rates are |Standard rates are )?{price} at 480p, {price} at 768p, and {price} at 1080p per second',
              rf'(?:Standard rates are |Rates are |Video costs ){price}, {price}, and {price} per second at 480p, 768p, and 1080p, respectively')
    example = (rf'\. For example, ([1-9][0-9]{{0,3}}) seconds of video at 768p costs {price}\.',
               rf'(?:, so a|\. For example, a) ([1-9][0-9]{{0,3}})-second (?:768p (?:clip|video)|video at 768p) costs {price}\.')
    for table in triple:
        for sample in example:
            hit = re.fullmatch(prefix + table + sample, text)
            if not hit:
                continue
            low, high, full, seconds, cost = map(Decimal,hit.groups())
            with localcontext() as ctx:
                ctx.prec=64
                if (not 0 < low <= high <= full or high*seconds != cost
                        or account_base is not None and account_base != low):
                    raise WorkflowError('PRICE_RECEIPT_INVALID')
            return low, high
    month_day = r'[A-Za-z]+ [0-9]{1,2}'
    date_text = rf'{month_day}, [0-9]{{4}}'
    months = 'January February March April May June July August September October November December'.split()

    def calendar_day(value, fallback_year=None):
        month, day, *years = value.replace(',', '').split()
        year = years[0] if years else fallback_year
        try:return datetime(int(year), months.index(month) + 1, int(day)).date()
        except ValueError:raise WorkflowError('PRICE_RECEIPT_INVALID') from None

    # Historical discounts are recognized only inside closed periods preceding the final standard rate.
    historical_rates = rf'\${number} at 480p, \${number} at 768p, and \${number} at 1080p per second\. '
    formula = (r'Billing is calculated per second of video generated\. '
               rf'(?:Through (?P<until>{date_text}), the {number}% promotional discount applies: {historical_rates})?'
               rf'(?:From (?P<begin>{month_day}(?:, [0-9]{{4}})?) through (?P<end>{date_text}), get {number}% off standard rates: {historical_rates})?'
               rf'(?:During the (?P<example>[A-Za-z]+) promotion, [0-9]+ seconds of video at 768p costs \${number}\. )?'
               rf'From (?P<start>{date_text}), standard rates are \$(?P<low>{number}), \$(?P<high>{number}), and \$(?P<full>{number}) '
               r'per second at 480p, 768p, and 1080p, respectively\.(?: Contact your sales representative to discuss permanent discounted pricing\.)?')
    rates = re.fullmatch(formula, text)
    if not rates:raise WorkflowError('PRICE_RECEIPT_INVALID')
    start = calendar_day(rates['start'])
    last_end = calendar_day(rates['until']) if rates['until'] else None
    if rates['end']:
        end = calendar_day(rates['end']);begin = calendar_day(rates['begin'], end.year)
        if begin > end or (last_end and begin <= last_end):raise WorkflowError('PRICE_RECEIPT_INVALID')
        last_end = end
    if rates['example'] and (not rates['end'] or rates['example'] != months[last_end.month - 1]):raise WorkflowError('PRICE_RECEIPT_INVALID')
    low, high, full = (Decimal(rates[name]) for name in ('low', 'high', 'full'))
    if start > retrieved_day or (last_end and last_end >= start) or not 0 < low <= high <= full:raise WorkflowError('PRICE_RECEIPT_INVALID')
    return low, high


def _verify_markdown_account_price(api, model):
    """A separate per-resolution published price cannot resolve an incomplete or conditional API tariff."""
    if (set(api) not in ({'prices'}, {'prices', 'has_more', 'next_cursor'})
            or api.get('has_more', False) is not False or api.get('next_cursor') is not None or len(api['prices']) != 1):
        raise WorkflowError('PRICE_RECEIPT_INVALID')
    row = api['prices'][0]
    fields = {'endpoint_id', 'currency', 'unit', 'unit_price'}
    if set(row) == fields:return
    if model != NANO or set(row) != fields | {'resolution_multipliers'}:raise WorkflowError('PRICE_RECEIPT_INVALID')
    multipliers = row['resolution_multipliers']
    if not isinstance(multipliers, dict) or '2K' not in multipliers or set(multipliers) - {'0.5K', '1K', '2K', '4K'}:
        raise WorkflowError('PRICE_RECEIPT_INVALID')
    try:multiplier = Decimal(task_ledger._money(multipliers['2K'], True))
    except ValueError:raise WorkflowError('PRICE_RECEIPT_INVALID') from None
    if multiplier != Decimal('1.5'):raise WorkflowError('PRICE_RECEIPT_INVALID')


def _quote(directory,response,*,plan=None):
    """Reopen exact Node receipt and archived API evidence before reserving."""
    quote=response.get('quote');planning=plan is not None
    fields={'receipt_path','receipt_sha256','estimated_cost_usd_decimal'}|({'plan_sha256'} if planning else {'config_sha256','config_file_sha256'})
    if not isinstance(quote,dict) or set(quote)!=fields:raise WorkflowError('PRICE_RECEIPT_INVALID')
    receipt_dir=directory/('planning-pricing-receipts' if planning else 'pricing-receipts')
    receipt_path=Path(quote['receipt_path'])
    if not receipt_path.is_absolute() or receipt_path.parent!=receipt_dir or receipt_dir.is_symlink():
        raise WorkflowError('PRICE_RECEIPT_INVALID')
    def verified_bytes(path, digest):
        limit=5*1024*1024  # Same bound as the archived Node price response.
        if path.is_symlink() or not path.is_file():raise WorkflowError('PRICE_RECEIPT_INVALID')
        with path.open('rb') as handle:payload=handle.read(limit+1)
        if len(payload)>limit or hashlib.sha256(payload).hexdigest()!=digest:raise WorkflowError('PRICE_RECEIPT_INVALID')
        return payload
    def strict_json(payload):
        def pairs(items):
            result={}
            for key,value in items:
                if key in result:raise WorkflowError('PRICE_RECEIPT_INVALID')
                result[key]=value
            return result
        def invalid(_):raise WorkflowError('PRICE_RECEIPT_INVALID')
        return json.loads(payload,parse_float=Decimal,object_pairs_hook=pairs,parse_constant=invalid)
    def amount(value):
        if not isinstance(value,(str,int,Decimal)) or isinstance(value,bool):raise WorkflowError('PRICE_RECEIPT_INVALID')
        try:return Decimal(task_ledger._money(value,True))
        except ValueError:raise WorkflowError('PRICE_RECEIPT_INVALID') from None
    receipt=strict_json(verified_bytes(receipt_path,quote['receipt_sha256']))
    if not isinstance(quote['estimated_cost_usd_decimal'],str):raise WorkflowError('PRICE_RECEIPT_INVALID')
    estimate=amount(quote['estimated_cost_usd_decimal'])
    common={'receipt_id','model','retrieved_at','expires_at','currency','api_unit','estimated_cost_usd','reserved_units','planning_basis','sources'}
    expected=common|({'schema','plan_sha256','unit_price_usd'} if planning else {'schema_version','config_sha256','base_unit_price_usd','resolution_multiplier','effective_unit_price_usd','input_duration_seconds','driving_video_sha256','estimated_cost_usd_decimal'})
    if set(receipt)!=expected:raise WorkflowError('PRICE_RECEIPT_INVALID')
    if planning:
        model=CLEANUP
        if receipt['schema']!='sprite_cleanup_planning_quote_v1' or quote['plan_sha256']!=sha_file(directory/'plan.json') or receipt['plan_sha256']!=quote['plan_sha256'] or read_json(directory/'plan.json')!=plan:
            raise WorkflowError('PRICE_RECEIPT_INVALID')
    else:
        config=read_json(directory/'config.json');model=config['model']
        if (receipt['schema_version']!=3 or receipt['config_sha256']!=quote['config_sha256'] or not re.fullmatch('[0-9a-f]{64}',str(quote['config_sha256']))
                or quote['config_file_sha256']!=sha_file(directory/'config.json') or amount(receipt['estimated_cost_usd_decimal'])!=estimate):raise WorkflowError('PRICE_RECEIPT_INVALID')
    video = model == H3 or model in video_models.KLING_MODELS
    units=6 if video else 1;basis='configured_duration+1_reserved_output_second' if video else 'configured_output_count'
    if (receipt['model']!=model or receipt['currency']!='USD' or receipt['api_unit'] not in ({'seconds'} if video else {'image','images'})
            or type(receipt['reserved_units']) is not int or receipt['reserved_units']!=units or receipt['planning_basis']!=basis
            or amount(receipt['estimated_cost_usd'])!=estimate):raise WorkflowError('PRICE_RECEIPT_INVALID')
    retrieved=datetime.fromisoformat(receipt['retrieved_at'].replace('Z','+00:00'));expires=datetime.fromisoformat(receipt['expires_at'].replace('Z','+00:00'))
    if retrieved.utcoffset()!=timedelta(0) or expires-retrieved!=timedelta(minutes=15):raise WorkflowError('PRICE_RECEIPT_INVALID')
    if not -timedelta(seconds=30)<=datetime.now(timezone.utc)-retrieved<=timedelta(minutes=15):raise WorkflowError('PRICE_STALE')
    rid=receipt['receipt_id']
    if str(uuid.UUID(rid,version=4))!=rid or receipt_path.name!=f'{int(retrieved.timestamp()*1000):016d}-{rid}.receipt.json':raise WorkflowError('PRICE_RECEIPT_INVALID')
    sources=receipt['sources']
    if not isinstance(sources,list) or len(sources)!=(2 if model in {NANO,H3} else 1):raise WorkflowError('PRICE_RECEIPT_INVALID')
    base=None
    for i,source in enumerate(sources):
        if set(source)!={'source_url','retrieved_at','body_sha256','archive_file','selected'} or source['retrieved_at']!=receipt['retrieved_at']:
            raise WorkflowError('PRICE_RECEIPT_INVALID')
        archive=rid+('.api.body' if i==0 else '.public.body')
        if source['archive_file']!=archive:raise WorkflowError('PRICE_RECEIPT_INVALID')
        payload=verified_bytes(receipt_dir/archive,source['body_sha256'])
        if i==0:
            from urllib.parse import urlencode
            if source['source_url']!='https://api.fal.ai/v1/models/pricing?'+urlencode({'endpoint_id':model}):raise WorkflowError('PRICE_RECEIPT_INVALID')
            body=strict_json(payload);prices=body.get('prices')
            if not isinstance(prices,list):raise WorkflowError('PRICE_RECEIPT_INVALID')
            matches=[item for item in prices if isinstance(item,dict) and item.get('endpoint_id')==model]
            selected=source['selected']
            if len(matches)!=1 or set(selected)!={'endpoint_id','currency','unit','unit_price_usd'}:raise WorkflowError('PRICE_RECEIPT_INVALID')
            api=matches[0];base=amount(api.get('unit_price'))
            if model in video_models.KLING_MODELS:
                _verify_markdown_account_price(body, model)
            if (api.get('currency')!='USD' or api.get('unit')!=receipt['api_unit'] or selected['endpoint_id']!=model or selected['currency']!='USD'
                    or selected['unit']!=receipt['api_unit'] or amount(selected['unit_price_usd'])!=base):raise WorkflowError('PRICE_RECEIPT_INVALID')
            multipliers=api.get('resolution_multipliers',{})
            if not isinstance(multipliers,dict):raise WorkflowError('PRICE_RECEIPT_INVALID')
            multiplier=multipliers.get('2K')
            if model==NANO and multiplier is not None and amount(multiplier)!=Decimal('1.5'):raise WorkflowError('PRICE_RECEIPT_INVALID')
        else:
            canonical='https://fal.ai/models/'+model
            if source['source_url'] not in {canonical,canonical+'/llms.txt'}:raise WorkflowError('PRICE_RECEIPT_INVALID')
            try:public=payload.decode('utf-8')
            except UnicodeError:raise WorkflowError('PRICE_RECEIPT_INVALID') from None
            selected=source['selected']
            rate_field='resolution_multiplier' if model==NANO else 'effective_unit_price_usd'
            if (not public or not isinstance(selected,dict) or set(selected)!={'base_unit_price_usd','resolution',rate_field}
                    or selected['resolution']!=('2K' if model==NANO else '768P')):raise WorkflowError('PRICE_RECEIPT_INVALID')
            public_base,rate=amount(selected['base_unit_price_usd']),amount(selected[rate_field])
            if source['source_url']==canonical:
                # Historical HTML receipts require matching endpoint and public base prices.
                if public_base!=base:raise WorkflowError('PRICE_RECEIPT_INVALID')
            else:
                _verify_markdown_account_price(body,model)
                if (public_base,rate)!=_markdown_public_rates(public,model,retrieved.date(),base):raise WorkflowError('PRICE_RECEIPT_INVALID')
                if model==H3 and base>public_base:raise WorkflowError('PRICE_RECEIPT_INVALID')
            if model==NANO and (public_base!=base or rate!=Decimal('1.5')):raise WorkflowError('PRICE_RECEIPT_INVALID')
    with localcontext() as context:
        context.prec=512
        if planning:
            if amount(receipt['unit_price_usd'])!=base or estimate!=base:raise WorkflowError('PRICE_RECEIPT_INVALID')
        else:
            effective=amount(receipt['effective_unit_price_usd'])
            if amount(receipt['base_unit_price_usd'])!=base or estimate!=effective*units:raise WorkflowError('PRICE_RECEIPT_INVALID')
            if model==NANO and (effective!=base*Decimal('1.5') or receipt['resolution_multiplier']!=Decimal('1.5')):raise WorkflowError('PRICE_RECEIPT_INVALID')
            if model==CLEANUP and effective!=base:raise WorkflowError('PRICE_RECEIPT_INVALID')
            if model in video_models.KLING_MODELS and (effective!=base or receipt['resolution_multiplier'] is not None):raise WorkflowError('PRICE_RECEIPT_INVALID')
            if model==H3 and (receipt['resolution_multiplier'] is not None or effective!=amount(sources[1]['selected']['effective_unit_price_usd'])):raise WorkflowError('PRICE_RECEIPT_INVALID')
            if receipt['input_duration_seconds']!=(5 if video else None) or receipt['driving_video_sha256'] is not None:raise WorkflowError('PRICE_RECEIPT_INVALID')
    return quote


def _generation_descriptor(request,source_sha256):
    if request.get('view_guides'):
        return task_ledger.view_generation_descriptor(request, source_sha256)
    return dict(route=request['route'],model=video_models.video_model(request) if request['route']=='video' else NANO,
        conditioning='single_source',inputs=[dict(role='source',sha256=source_sha256)])


def _attempt_prompt(m, feedback):
    index=len(m['attempts'])+1
    if index>m['authorization']['max_generation_attempts']:raise WorkflowError('ATTEMPT_LIMIT_REACHED')
    prompt = _prompt(m['request'],feedback)
    if (len(prompt.encode('utf-16-le')) // 2 > 10000 or
            m['request'].get('video_model') in (video_models.KLING_3, video_models.KLING_26) and len(prompt) > 2500):
        raise WorkflowError('PROMPT_TOO_LONG')
    return index, prompt


def _attempt_intent(m, feedback, correction):
    index, prompt = _attempt_prompt(m, feedback)
    request = m['request']
    policy = request['motion_profile']['schema'] if motion_review.applies(m) else request.get('sheet_review_policy')
    intent = dict(schema='sprite_attempt_intent_v1', run_id=m['run_id'], task_ref=request['task_ref'],
                  scope_sha256=m['authorization_scope_sha256'], previous_manifest_sha256=scope_sha(m),
                  index=index, attempt_id=m['run_id'] + f':attempt-{index:02d}',
                  descriptor=_generation_descriptor(request, m['source']['sha256']),
                  max_attempts=m['authorization']['max_generation_attempts'], raw_review_policy=policy,
                  feedback=feedback, prompt=prompt, correction=correction)
    return dict(intent, sha256=scope_sha(intent))


def _publish_attempt(path, m, attempt):
    m.pop('visual_review', None)
    m.pop('consistency', None)
    if m['attempts']:
        m.update(artifact_paths={}, artifact_hashes={})
    m['attempts'].append(attempt)
    _save(path, m, 'GENERATING')
    sync_directory(path.parent)
    return attempt


def _commit_attempt(path, m, *, recovering):
    intent = m.pop('pending_attempt')
    directory = path.parent / f"attempt-{intent['index']:02d}"
    if scope_sha(m) != intent['previous_manifest_sha256']:
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    task_path = intent['task_ref']['task_manifest']
    try:
        # An interrupted event publication replays the exact same identity and commitment.
        strategy = task_ledger.begin_attempt(task_path, m['run_id'], intent['attempt_id'], intent['descriptor'],
            intent['max_attempts'], intent['correction'], raw_review_policy=intent['raw_review_policy'],
            intent_sha256=intent['sha256'])
    except WorkflowError:
        # A refused new revision (e.g. missing evidence) must remain correctable.
        # Never discard a durable event or replace a previously interrupted intent.
        if not recovering and not directory.exists():
            task = _task_state(path, m)
            if (not any(a['attempt_id'] == intent['attempt_id'] for a in task['attempts'].values())
                    and read_json(path) == dict(m, pending_attempt=intent)):
                atomic_json(path, m)
                sync_directory(path.parent)
        raise
    if not recovering or not directory.exists():
        directory.mkdir()
    if directory.is_symlink() or directory.resolve() != directory or any(directory.iterdir()):
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    sync_directory(path.parent)
    attempt = {key: intent[key] for key in ('index', 'attempt_id', 'feedback', 'prompt', 'correction')}
    attempt.update(strategy_sha256=strategy, intent_sha256=intent['sha256'], jobs={}, diagnoses=[])
    return _publish_attempt(path, m, attempt)


def _new_attempt(path,m,feedback,correction=None):
    if not _managed(m):
        index, prompt = _attempt_prompt(m, feedback)
        (path.parent / f'attempt-{index:02d}').mkdir()
        return _publish_attempt(path, m, dict(index=index, feedback=feedback, prompt=prompt, jobs={}, diagnoses=[]))
    task = _task_state(path, m)
    if not {'provider_animation','alpha_edge_cleanup'}.issubset(task['authorization']['allowed_operations']):
        raise WorkflowError('OPERATION_NOT_AUTHORIZED')
    _checked_attempt_dirs(path.parent, m, task, None)
    if scope_sha(read_json(path)) != scope_sha(m):
        raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
    intent = _attempt_intent(m, feedback, correction)
    staged = dict(m, pending_attempt=intent)
    # read_json must still be able to recover the run if the caller supplied
    # oversized correction evidence and the ledger has not validated it yet.
    if len(encoded(staged)) > 5 * 1024 * 1024:
        raise WorkflowError('TASK_SCHEMA_INVALID')
    atomic_json(path, staged)
    sync_directory(path.parent)
    m['pending_attempt'] = intent
    return _commit_attempt(path, m, recovering=False)

def _video_input(request, prompt):
    model = video_models.video_model(request)
    if model in video_models.KLING_MODELS:
        settings = {'resolution':'720p', 'hdr':False} if model == video_models.KLING_4 else {'generate_audio':False}
        return dict(prompt=prompt, duration=5, end_image_same_as_start=request['loop'], **settings)
    return {'prompt':prompt,'duration':5,'resolution':'768P','prompt_expansion_mode':'balanced',
            'enable_safety_checker':True,'sync_mode':False,'end_image_same_as_start':request['loop']}


def _job(path,m,a,role,source):
    q=m['request'];directory=path.parent/f'attempt-{a["index"]:02d}'/role
    if role in a['jobs']:return a['jobs'][role]
    model=CLEANUP if role=='cleanup' else video_models.video_model(q) if q['route']=='video' else NANO
    if model==CLEANUP:inputs={'sync_mode':False}
    elif q['route']=='video':inputs=_video_input(q,a['prompt'])
    else:inputs={'prompt':a['prompt'],'resolution':'2K','aspect_ratio':'1:1' if q.get('guide_generation') else '16:9','num_images':1,'output_format':'png','limit_generations':True,'enable_web_search':False}
    remaining=round(m['authorization']['max_cost_usd']-_result(manifest=m)['spent_estimate_usd'],12)
    auth={'request_authorized':True,'scope_sha256':m['authorization_scope_sha256']}
    if _managed(m):auth['task_context']=_task_context(path,m,a,role);remaining=m['authorization']['max_cost_usd']
    config={'schema_version':3,'model':model,'source':{'path':str(source),'sha256':sha_file(source)},'input':inputs,'authorization':auth,'max_cost_usd':remaining}
    if role == 'primary' and 'prepared_end' in a:
        config['end_source'] = {key:a['prepared_end'][key] for key in ('path','sha256')}
    directory.mkdir(exist_ok=True);new_or_identical(directory/'config.json',encoded(config));new_or_identical(directory/'config.sha256',(scope_sha(config)+'\n').encode());job={'path':str(directory),'config_sha256':scope_sha(config),'reserved_usd':0,'state':'NEW','request_id':None}
    if _managed(m):
        job.update(operation_id=a['attempt_id']+':'+role,config_file_sha256=sha_file(directory/'config.json'))
        evidence={};kind='original_source'
        if role=='primary' and q['route']=='video':
            _verify_prepared(m,a);kind='prepared_source_v1';evidence={'transform':a['prepared']['transform']}
        if role=='cleanup':
            parent=a['jobs']['primary'];_verified_raw(parent)
            kind='video_sample_grid_v1' if q['route']=='video' else 'primary_raw_png'
            evidence=dict(parent_operation_id=parent['operation_id'],parent_request_id=parent['request_id'],parent_raw_sha256=parent['raw_sha256'])
            if q['route']=='video':
                _verify_sampling(m,a);evidence.update(selection_sha256=sha_file(a['sampling']['selection_path']),grid_sha256=sha_file(source))
                if motion_review.applies(m):
                    evidence['raw_review_sha256'] = motion_review.receipt(m, a, require_pass=True)[1]
            elif sheet_review.applies(m):
                evidence['raw_review_sha256'] = sheet_review.receipt(m, a, require_cleanup=True)[1]
            with Image.open(source) as image:
                image.load()
                if image.format!='PNG' or image.width>4096 or image.height>4096 or source.stat().st_size>10485760:raise WorkflowError('TASK_SOURCE_PROVENANCE_MISMATCH')
        new_or_identical(directory/'source-provenance.json',encoded(dict(schema='sprite_source_provenance_v1',kind=kind,original_source_sha256=m['source']['sha256'],input_sha256=sha_file(source),evidence=evidence)))
    a['jobs'][role]=job;_save(path,m);return job

def _verified_raw(job):
    try:
        raw=Path(job['raw_path'])
        if raw.parent!=Path(job['path']) or sha_file(raw)!=job['raw_sha256']:
            raise WorkflowError('RAW_TAMPERED')
    except (OSError,KeyError,TypeError,ValueError):
        raise WorkflowError('RAW_TAMPERED') from None
    return raw


def _plan_operations(task,a):
    ids=[a['attempt_id']+':primary',a['attempt_id']+':cleanup'];result=[]
    for name in ids:
        op=task['operations'][name]
        item={key:op['reservation'][key] for key in ('operation_id','kind','config_sha256','deferred_config') if key in op['reservation']}
        item.update(op['current_quote']);result.append(item)
    return result


def _local_cap(task,m,operations):
    with localcontext() as context:
        context.prec=512
        total=sum((Decimal(op['amount_usd']) for op in task['operations'].values() if op['run_id']==m['run_id'] and op['status']!='released'),Decimal(0))
        for proposed in operations:
            existing=task['operations'].get(proposed['operation_id']);previous=Decimal(existing['amount_usd']) if existing else Decimal(0)
            if existing and existing['status']=='released':raise WorkflowError('TASK_PLAN_INVALID')
            total+=max(Decimal(proposed['amount_usd'])-previous,Decimal(0))
        if total>Decimal(str(m['authorization']['max_cost_usd'])):raise WorkflowError('COST_CAP_EXCEEDED')


def _mirror_reservations(path,m,a,task):
    for job in a['jobs'].values():
        op=task['operations'].get(job['operation_id'])
        if op:
            job['reserved_usd']=_reservation_value(op)
            atomic_json(Path(job['path'])/'reservation.json',{'reserved_usd':job['reserved_usd']})
    _save(path,m)


def _materialize(path,m,a,job,quote,plan=None):
    directory=Path(job['path']);config=read_json(directory/'config.json')
    job.update(transport_config_sha256=quote['config_sha256'],config_file_sha256=quote['config_file_sha256'])
    _save(path,m)
    task_ledger.bind_operation_config(m['request']['task_ref']['task_manifest'],job['operation_id'],dict(schema='sprite_execution_binding_v1',config_sha256=quote['config_sha256'],config_file_sha256=quote['config_file_sha256'],source_sha256=sha_file(config['source']['path']),provenance_sha256=sha_file(directory/'source-provenance.json'),deferred_plan_sha256=scope_sha(plan) if plan else None))
    _mirror_reservations(path,m,a,_task_state(path,m))


def _deferred_cleanup(request, primary_operation_id, primary_config_sha256):
    return dict(schema='sprite_deferred_cleanup_v1',primary_operation_id=primary_operation_id,
                primary_config_sha256=primary_config_sha256,model=CLEANUP,input={'sync_mode':False},
                reserved_units=1,source_from='video_sample_grid_v1' if request['route']=='video' else 'primary_raw_png',
                source_limits=dict(mime='image/png',max_bytes=10485760,max_width=4096,max_height=4096))


def _managed_price(path,m,a,job,transport,*,refresh=False):
    task=_task_state(path,m);task_path=m['request']['task_ref']['task_manifest'];primary=a['jobs']['primary'];is_primary=job is primary
    current=task['operations'].get(job['operation_id'])
    if not current or not (current['submission_started'] or current.get('provider_request_id')):
        task_ledger.check_history_context(task_path,m['request']['task_ref']['target_id'],
            _generation_descriptor(m['request'],m['source']['sha256']) if is_primary else None)
    operation=task['operations'].get(primary['operation_id'])
    if operation is None:
        response=transport('pricing',Path(primary['path']))
        if response.get('state')!='PRICED':return response
        primary_quote=_quote(Path(primary['path']),response)
        plan=_deferred_cleanup(m['request'],primary['operation_id'],primary_quote['config_sha256'])
        directory=path.parent/f'attempt-{a["index"]:02d}'/'cleanup-plan';directory.mkdir(exist_ok=True);new_or_identical(directory/'plan.json',encoded(plan))
        response=transport('pricing-plan',directory)
        if response.get('state')!='PRICED':return response
        cleanup_quote=_quote(directory,response,plan=plan)
        operations=[dict(operation_id=primary['operation_id'],kind='provider_animation',config_sha256=primary_quote['config_sha256'],quote_sha256=primary_quote['receipt_sha256'],amount_usd=primary_quote['estimated_cost_usd_decimal']),dict(operation_id=a['attempt_id']+':cleanup',kind='alpha_edge_cleanup',deferred_config=plan,quote_sha256=cleanup_quote['receipt_sha256'],amount_usd=cleanup_quote['estimated_cost_usd_decimal'])]
        _local_cap(task,m,operations)
        task_ledger.reserve_plan(task_path,m['run_id'],a['attempt_id'],a['strategy_sha256'],operations)
        _materialize(path,m,a,primary,primary_quote)
        primary.update(state='PRICED',needs_price=False);_mirror_reservations(path,m,a,_task_state(path,m));return None
    operation=task['operations'].get(job['operation_id'])
    if operation is None:raise WorkflowError('TASK_PLAN_INVALID')
    binding=operation.get('execution_binding')
    if binding and not refresh:
        job.update(transport_config_sha256=binding['config_sha256'],config_file_sha256=binding['config_file_sha256'])
        # A cleanup bind may have persisted before its exact executable quote
        # repricing. Only the matching current quote completes materialization.
        current=operation['current_quote']['quote_sha256']
        receipts=Path(job['path'])/'pricing-receipts'
        executable=next((p for p in receipts.glob('*.receipt.json') if sha_file(p)==current),None)
        if executable is not None or operation['submission_started']:
            _mirror_reservations(path,m,a,task);return None
    if operation['submission_started'] or operation.get('provider_request_id'):return None
    response=transport('pricing',Path(job['path']))
    if response.get('state')!='PRICED':return response
    quote=_quote(Path(job['path']),response);operations=_plan_operations(task,a)
    chosen=next(item for item in operations if item['operation_id']==job['operation_id'])
    chosen.update(quote_sha256=quote['receipt_sha256'],amount_usd=quote['estimated_cost_usd_decimal'])
    plan=operation.get('deferred_config');_materialize(path,m,a,job,quote,plan)
    _local_cap(task,m,operations);task_ledger.reprice_plan(task_path,m['run_id'],a['attempt_id'],operations)
    job.update(state='PRICED',needs_price=False);_mirror_reservations(path,m,a,_task_state(path,m));return None


def _capture_managed(path,m,job,response):
    task=_task_state(path,m);op=task['operations'][job['operation_id']];directory=Path(job['path']);state_path=directory/'job-state.json'
    durable=read_json(state_path) if state_path.exists() else {}
    known=response.get('request_id') or durable.get('request_id') or op.get('provider_request_id')
    if known:
        if (not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',str(known)) or durable.get('request_id')!=known
                or durable.get('config_sha256')!=job.get('transport_config_sha256')
                or (op.get('provider_request_id') and op['provider_request_id']!=known)):
            raise WorkflowError('TASK_CONTEXT_CONFLICT')
        if not op['submission_started']:raise WorkflowError('TASK_CONTEXT_CONFLICT')
        if not op.get('provider_request_id'):
            claim=read_json(directory/'submission.claim')
            if claim.get('config_sha256')!=job['transport_config_sha256'] or claim.get('pricing_receipt_sha256')!=durable.get('pricing_receipt_sha256'):
                raise WorkflowError('TASK_CONTEXT_CONFLICT')
        job['request_id']=known
        state=durable.get('state');status={'FAILED':'failed','CANCELLED':'cancelled','REMOTE_REJECTED':'rejected','REQUEST_ACCEPTED':'accepted'}.get(state,'pending')
        if state=='DOWNLOADED':
            job.update({key:durable[key] for key in ('raw_path','raw_sha256')});raw=_verified_raw(job)
            if raw.suffix=='.png':
                with Image.open(raw) as image:image.load()
            status='completed'
        previous=op['outcomes'][-1]['status'] if op['outcomes'] else None
        if previous in {'completed','failed','cancelled','rejected'}:status=previous
        evidence=f'{state_path}#sha256={sha_file(state_path)}'
        task_ledger.record_outcome(m['request']['task_ref']['task_manifest'],job['operation_id'],dict(status=status,provider_request_id=known,evidence=evidence))
        if response.get('state')!='BLOCKED':job['state']=state
    elif op['submission_started']:
        evidence=f'{directory}#marker_without_known_id'
        task_ledger.record_outcome(m['request']['task_ref']['task_manifest'],job['operation_id'],dict(status='uncertain',evidence=evidence))
        job['state']='SUBMISSION_STATUS_UNKNOWN';response=dict(response,state='SUBMISSION_STATUS_UNKNOWN',retry_safe=False)
    _save(path,m);return response


def _run_managed_job(path,m,job,transport,deadline):
    a=next(item for item in m['attempts'] if job in item['jobs'].values());delay_index=0;refreshed=False
    while True:
        task=_task_state(path,m);op=task['operations'].get(job['operation_id'])
        if op and (op['submission_started'] or op.get('provider_request_id')):
            binding=op.get('execution_binding')
            if not binding:raise WorkflowError('TASK_OPERATION_NOT_MATERIALIZED')
            job.update(transport_config_sha256=binding['config_sha256'],config_file_sha256=binding['config_file_sha256']);_save(path,m)
        else:
            response=_managed_price(path,m,a,job,transport,refresh=bool(job.get('needs_price')))
            if response is not None:return response
        response=transport('execute',Path(job['path']))
        response=_capture_managed(path,m,job,response)
        if response.get('block_reason')=='PRICE_STALE' and not refreshed:
            op=_task_state(path,m)['operations'][job['operation_id']]
            if not op['submission_started']:
                job['needs_price']=True;refreshed=True;_save(path,m);continue
        state=response.get('state')
        if state not in PENDING:return response
        remaining=deadline-time.monotonic();delay=[2,5,10][min(delay_index,2)]
        if remaining<=0 or delay>remaining:return response
        time.sleep(delay);delay_index+=1


def _run_job(path,m,job,transport,deadline):
    if _managed(m):return _run_managed_job(path,m,job,transport,deadline)
    directory=Path(job['path'])
    if job['state']=='SUBMISSION_STATUS_UNKNOWN':return {'state':'SUBMISSION_STATUS_UNKNOWN','retry_safe':False}
    if job['state']=='DOWNLOADED':
        _verified_raw(job)
        return dict(job)
    if job['state'] in {'REMOTE_REJECTED','FAILED','CANCELLED'}:return dict(job)
    delay_index=0;refreshed=False
    while True:
        if job['state']=='NEW' or job.get('needs_price'):
            priced=transport('pricing',directory)
            if priced.get('state')!='PRICED':return priced
            price=priced.get('estimated_cost_usd')
            if not isinstance(price,(float,int)) or isinstance(price,bool) or not math.isfinite(price) or price<=0:raise WorkflowError('PRICE_NOT_VERIFIABLE')
            spent=_result(manifest=m)['spent_estimate_usd']-job['reserved_usd'];config=read_json(directory/'config.json')
            if price+spent>m['authorization']['max_cost_usd']+1e-10 or price>config['max_cost_usd']:return {'state':'BLOCKED','block_reason':'COST_CAP_EXCEEDED'}
            job.update(reserved_usd=price,state='PRICED',needs_price=False)
            atomic_json(directory/'reservation.json',{'reserved_usd':price});_save(path,m)
        response=transport('execute',directory)
        state=response.get('state')
        if state=='BLOCKED' and response.get('block_reason')=='PRICE_STALE' and not refreshed and not job.get('request_id') and not (directory/'submission.claim').exists():
            job['needs_price']=True;_save(path,m);refreshed=True;continue
        if state=='KEY_SETUP_REQUIRED':return response
        job.update({k:response[k] for k in ('state','request_id','raw_path','raw_sha256') if response.get(k) is not None});_save(path,m)
        if state not in PENDING:return response
        if not job.get('request_id'):raise WorkflowError('TRANSPORT_RESPONSE_INVALID')
        remaining=deadline-time.monotonic()
        delay=[2,5,10][min(delay_index,2)]
        if remaining<=0 or delay>remaining:return response
        time.sleep(delay);delay_index+=1

def _finish_sheet_assembly_failure(path, m, attempt):
    code = m['block_reason']
    filename = path.parent / f'attempt-{attempt["index"]:02d}' / f'technical-diagnosis-{len(attempt["diagnoses"]):03d}.json'
    source = attempt['jobs'].get('cleanup', attempt['jobs']['primary'])
    expected = {'code': code, 'source_sha256': sha_file(_verified_raw(source))}
    if not attempt['diagnoses'] or attempt['diagnoses'][-1] != expected or filename.read_bytes() != encoded(expected):
        raise WorkflowError('TECHNICAL_REVIEW_TAMPERED')
    evidence = f'{filename}#sha256={sha_file(filename)}'
    defect = 'technical_sheet:' + code
    task_ledger.record_review(m['request']['task_ref']['task_manifest'], m['run_id'],
                              attempt['attempt_id'], 'reject', [defect], evidence)
    _release_cleanup(path, m, attempt, evidence)
    if code in TECHNICAL and len(m['attempts']) < m['authorization']['max_generation_attempts']:
        feedback = ASSEMBLY_FEEDBACK.format(code=code)
        _new_attempt(path, m, feedback, dict(defect=defect, plan=feedback, evidence=evidence))
        return None
    return _result('TECHNICAL_REJECTED', path, m, code, technical_review_evidence=evidence)


def _drive(path,m,transport,poll_seconds,*,allow_manus_submit=False,allow_local_alpha=False):
    _reconcile_reviews(path,m)
    if m['state']=='GUIDE_REJECTED':return _result(m['state'],path,m)
    if m['state'] in ASSEMBLED:_verify_visual_state(m);return _result(m['state'],path,m)
    terminal = _terminal_primary(path, m)
    if terminal:
        return terminal
    reviewer = _raw_reviewer(m)
    if reviewer and m['attempts']:
        current = m['attempts'][-1]
        if 'raw_preview' in current or 'sheet_preview' in current:
            receipt = reviewer.receipt(m, current)
            if receipt and receipt[2]:
                return _finish_raw_review(path, m, current, receipt)
            if not receipt:
                return _save(path, m, motion_review.REQUIRED)
            if 'raw_review_sha256' not in current:
                _finish_raw_review(path, m, current, receipt)
    if m['state']=='SUBMISSION_STATUS_UNKNOWN' and not _managed(m):return _result(m['state'],path,m,m.get('block_reason'),False)
    if m['state']=='TECHNICAL_REJECTED' and m.get('block_reason') in CYCLE_REJECTIONS:
        _verified_raw(m['attempts'][-1]['jobs']['primary'])
        return _result('TECHNICAL_REJECTED',path,m,m['block_reason'])
    if m['state'] == 'TECHNICAL_REJECTED' and sheet_review.applies(m):
        closed = _finish_sheet_assembly_failure(path, m, m['attempts'][-1])
        if closed is not None:
            return closed
    deadline=time.monotonic()+poll_seconds
    while True:
        a=m['attempts'][-1] if m['attempts'] else _new_attempt(path,m,None);q=m['request'];source=Path(m['source']['path'])
        recovering=False
        if _managed(m):
            task=_task_state(path,m);ref=q['task_ref'];operation=task['operations'].get(a['attempt_id']+':primary')
            recovering=bool(operation and (operation['submission_started'] or operation.get('provider_request_id')))
            if not recovering:task_ledger.check_history_context(ref['task_manifest'],ref['target_id'],_generation_descriptor(q,m['source']['sha256']))
        if q['route']=='video':
            resolve_ffmpeg(q['ffmpeg_exe'])
            if recovering:
                source=Path(a['prepared']['path'])  # Existing bytes were validated by _load; recovery does not prepare new artwork.
            else:
                directory = path.parent/f'attempt-{a["index"]:02d}'
                if q.get('view_guides'):
                    guides.verify_snapshots(path.parent, q)
                    source = path.parent/'view-start.png'
                    if 'end' in q['view_guides']:
                        a['prepared_end'] = prepare_source(path.parent/'view-end.png',directory/'prepared-end.png',pixel_art=q['pixel_art'])
                a['prepared'] = prepare_source(source,directory/'prepared-source.png',pixel_art=q['pixel_art'])
                source = Path(a['prepared']['path'])
                _save(path,m)
        if 'manus' in q:
            response=manus_video.primary(path,m,a,deadline,allow_manus_submit)
            primary=a['jobs']['primary']
        else:
            primary=_job(path,m,a,'primary',source);response=_run_job(path,m,primary,transport,deadline)
        if response.get('state')!='DOWNLOADED':return _terminal_primary(path,m) or _job_result(path,m,response)
        raw=_verified_raw(primary)
        if q.get('guide_generation') == 'single_pose_v1':
            _release_cleanup(path,m,a,f'{raw}#sha256={sha_file(raw)};single_pose_review')
            return _save(path,m,'GUIDE_IMAGE_READY')
        profiled = motion_review.applies(m)
        if profiled and not a.get('raw_preview'):
            motion_review.prepare(m, a, raw)
            return _save(path, m, motion_review.REQUIRED)
        if profiled:
            motion_review.receipt(m, a, require_pass=True)
        if 'manus' in q and not a.get('local_alpha_authorized'):
            if not (allow_local_alpha or m['authorization'].get('allow_local_alpha')):
                return _save(path,m,'MANUS_LOCAL_ALPHA_REQUIRED','LOCAL_ALPHA_PERMISSION_REQUIRED')
            a['local_alpha_authorized']=True
            _save(path,m)
        if q['route']=='video' and recovering and a.get('sampling'):
            raw=Path(a['sampling']['grid_path'])  # Validated existing sampling; recover a known cleanup before new local work.
        elif q['route']=='video':
            if _managed(m):task_ledger.check_history_context(ref['task_manifest'],ref['target_id'])
            try:
                indices = a['raw_candidate']['indices'] if profiled else None
                sampling=sample_video(raw,path.parent/f'attempt-{a["index"]:02d}'/'sampling',**motion_review.options(q,indices))
                if profiled and sampling['selection'] != motion_review.candidate(m, a)[1]:
                    raise WorkflowError('RAW_SELECTION_TAMPERED')
            except VideoError as error:
                if error.code not in CYCLE_REJECTIONS:
                    raise
                a['diagnoses'].append({'code':error.code,'source_sha256':sha_file(raw)})
                if _managed(m):
                    diagnostic=path.parent/f'attempt-{a["index"]:02d}'/'cycle-rejection.json'
                    new_or_identical(diagnostic,encoded(dict(schema='sprite_technical_cycle_rejection_v1',run_id=m['run_id'],attempt_id=a['attempt_id'],code=error.code,raw_sha256=sha_file(raw))))
                    _release_cleanup(path,m,a,f'{diagnostic}#sha256={sha_file(diagnostic)}')
                    _reconcile_reviews(path,m)
                return _save(path,m,'TECHNICAL_REJECTED',error.code)
            a['sampling']=sampling;raw=Path(sampling['grid_path']);_save(path,m)
        if 'manus' in q:
            try:
                raw,projection_grid=manus_video.clean_grid(path,m,a)
                _save(path,m)
            except WorkflowError as error:
                return _save(path,m,'TECHNICAL_REJECTED',error.code)
        while True:
            if 'cleanup' in a['jobs']:
                if 'manus' in q:raise WorkflowError('MANUS_SCOPE_INVALID')
                response=_run_job(path,m,a['jobs']['cleanup'],transport,deadline)
                if response.get('state')!='DOWNLOADED':return _job_result(path,m,response)
                raw=Path(a['jobs']['cleanup']['raw_path'])
            if _managed(m):task_ledger.check_history_context(ref['task_manifest'],ref['target_id'])
            try:
                projection = {}
                if q.get('video_scale_policy') == VIDEO_SCALE_POLICY:
                    projection['source_video_grid'] = projection_grid if 'manus' in q else Path(a['sampling']['grid_path'])
                assembled=assemble_sheet(raw,path.parent/f'attempt-{a["index"]:02d}'/'artifacts',frame_count=q['frames'],columns=q['columns'],rows=q['rows'],canvas=tuple(q['canvas']),frame_ms=q['frame_ms'],loop=q['loop'],pixel_art=q['pixel_art'],grounded=q['grounded'],**projection)
            except SheetImageError as e:
                if e.code=='ALPHA_REQUIRED' and 'cleanup' not in a['jobs'] and 'manus' not in q:
                    if sheet_review.applies(m):
                        if 'sheet_preview' not in a:
                            sheet_review.prepare(m, a, raw)
                            return _save(path, m, sheet_review.REQUIRED)
                        sheet_review.receipt(m, a, require_cleanup=True)
                    _job(path,m,a,'cleanup',raw);continue
                diagnosis = {'code': e.code, 'source_sha256': sha_file(raw)}
                if not a['diagnoses'] or a['diagnoses'][-1] != diagnosis:
                    a['diagnoses'].append(diagnosis)
                if _managed(m):
                    diagnostic=path.parent/f'attempt-{a["index"]:02d}'/f'technical-diagnosis-{len(a["diagnoses"]):03d}.json'
                    new_or_identical(diagnostic,encoded(diagnosis))
                _save(path, m, 'TECHNICAL_REJECTED', e.code)
                if sheet_review.applies(m):
                    closed = _finish_sheet_assembly_failure(path, m, a)
                    if closed is not None:
                        return closed
                    break
                if _managed(m):
                    _release_cleanup(path, m, a, f'{diagnostic}#sha256={sha_file(diagnostic)}')
                if e.code in TECHNICAL and not profiled and len(m['attempts'])<m['authorization']['max_generation_attempts']:
                    _new_attempt(path, m, ASSEMBLY_FEEDBACK.format(code=e.code));break
                return _result('TECHNICAL_REJECTED',path,m,e.code)
            m['artifact_paths']=assembled['artifact_paths'];files=[]
            for value in m['artifact_paths'].values():files.extend(value if isinstance(value,list) else [value])
            if a.get('sampling'):files.extend([a['sampling']['selection_path'],a['sampling']['grid_path'],*a['sampling']['frame_paths']])
            m['artifact_hashes']={f:sha_file(f) for f in files};m['consistency']=assembled['qa']['consistency']
            if _managed(m):
                _release_cleanup(path,m,a,f'{m["artifact_paths"]["qa_report"]}#sha256={sha_file(m["artifact_paths"]["qa_report"])};assembled_alpha_verified;artifact_set={_review_target(m)}')
            return _save(path,m,READY)


def _terminal_primary(path, m):
    """Close a known failed primary without polling it or spending its deferred cleanup."""
    if not _managed(m) or not m['attempts'] or m.get('derivation'):
        return None
    attempt = m['attempts'][-1]
    job = attempt['jobs'].get('primary')
    if not job:
        return None
    task = _task_state(path, m)
    primary = task['operations'].get(job['operation_id'])
    if not primary or not primary['outcomes'] or not primary.get('provider_request_id'):
        return None
    outcome = primary['outcomes'][-1]
    state = {'failed':'FAILED', 'cancelled':'CANCELLED', 'rejected':'REMOTE_REJECTED'}.get(outcome['status'])
    if not state:
        return None
    known = primary['provider_request_id']
    state_path = Path(job['path']) / 'job-state.json'
    durable = read_json(state_path)
    evidence = f'{state_path}#sha256={sha_file(state_path)}'
    if (primary['kind'] != 'provider_animation' or not primary['submission_started']
            or primary['status'] != 'committed' or outcome['provider_request_id'] != known
            or outcome['evidence'] != evidence or job.get('request_id') not in (None, known)
            or durable.get('request_id') != known or durable.get('state') != state
            or durable.get('config_sha256') != primary['execution_binding']['config_sha256']):
        raise WorkflowError('TASK_CONTEXT_CONFLICT')
    cleanup = task['operations'].get(attempt['attempt_id'] + ':cleanup')
    if cleanup and cleanup['status'] == 'held':
        directory = state_path.parent.parent / 'cleanup'
        if (cleanup['kind'] != 'alpha_edge_cleanup' or cleanup['attempt_key'] != primary['attempt_key']
                or cleanup.get('deferred_config', {}).get('primary_operation_id') != primary['operation_id']
                or cleanup['submission_started'] or cleanup.get('provider_request_id') or cleanup['outcomes']
                or 'cleanup' in attempt['jobs'] or directory.exists() or directory.is_symlink()):
            raise WorkflowError('TASK_CONTEXT_CONFLICT')
        _release_cleanup(path, m, attempt, evidence)
    if job['state'] != state or job.get('request_id') != known or m['state'] != state:
        job.update(state=state, request_id=known)
        return _save(path, m, state, durable.get('block_reason'))
    return _result(state, path, m, m.get('block_reason'))


def _release_cleanup(path,m,a,evidence):
    task=_task_state(path,m);operation=task['operations'].get(a['attempt_id']+':cleanup')
    if operation and operation['status']=='held' and not operation['submission_started']:
        task_ledger.release_unsubmitted(m['request']['task_ref']['task_manifest'],operation['operation_id'],evidence)
        _mirror_reservations(path,m,a,_task_state(path,m))


def _finish_raw_review(path, m, a, receipt):
    report_path, digest, defects = receipt
    a['raw_review_sha256'] = digest
    if not defects:
        if sheet_review.applies(m):
            report = read_json(report_path)
            if report['decision'] == 'needs_cleanup':
                a['sheet_followup'] = _obscured_checks(report)
                return _save(path, m, sheet_review.UNCERTAIN)
        return _save(path, m, motion_review.APPROVED)
    if _managed(m):
        evidence = f'{report_path}#sha256={digest}'
        task_ledger.record_review(m['request']['task_ref']['task_manifest'], m['run_id'],
                                  a['attempt_id'], 'reject', defects, evidence)
        _release_cleanup(path, m, a, evidence)
    return _save(path, m, motion_review.REJECTED, defects[0])


def _edit_raw(manifest_path, *, indices=None, stride_contacts=None, review_file=None):
    path = Path(manifest_path).expanduser().resolve()
    m = None
    try:
        _load(path)
        with run_lock(path.parent):
            path, m = _load(path)
            reviewer = _raw_reviewer(m)
            if reviewer is None or m['state'] not in {motion_review.REQUIRED, motion_review.APPROVED, motion_review.REJECTED, sheet_review.UNCERTAIN}:
                raise WorkflowError('RAW_REVIEW_NOT_PENDING')
            a = m['attempts'][-1]
            raw = _verified_raw(a['jobs']['primary'])
            existing = reviewer.receipt(m, a)
            if review_file is not None:
                report = read_json(review_file)
                if existing and report != read_json(existing[0]):
                    raise WorkflowError('RAW_REVIEW_CLOSED')
                reviewer.write_receipt(m, a, report)
                return _finish_raw_review(path, m, a, reviewer.receipt(m, a))
            if reviewer is sheet_review:
                raise WorkflowError('FRAME_SELECTION_REQUIRES_VIDEO')
            if existing:
                raise WorkflowError('RAW_REVIEW_CLOSED')
            if indices is None and stride_contacts is None:
                raise WorkflowError('FRAME_INDICES_INVALID')
            motion_review.prepare(m, a, raw, indices, stride_contacts=stride_contacts)
            return _save(path, m, motion_review.REQUIRED)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return _result(path=path, manifest=m, reason=getattr(error, 'code', 'RAW_REVIEW_INVALID'))


def select_frames(manifest_path, indices=None, *, stride_contacts=None):
    return _edit_raw(manifest_path, indices=indices, stride_contacts=stride_contacts)


def review_raw(manifest_path, review_file):
    return _edit_raw(manifest_path, review_file=review_file)

def _job_result(path,m,response):
    state=response.get('state','BLOCKED');reason=response.get('block_reason');retry=response.get('retry_safe',False)
    if state in PENDING:state='PENDING';retry=bool(response.get('request_id'))
    return _save(path,m,state,reason,retry)

def _create_run(prepared,poll,transport,*,defer_start=False):
    path=None;m=None
    try:
        run_id=uuid.uuid4().hex;root=prepared['workspace']/run_id;root.mkdir(parents=True);source=root/'source.png';new_or_identical(source,prepared['payload'])
        for role, payload in prepared.get('view_inputs', {}).items():
            new_or_identical(root/('view-'+role+'.png'), payload)
        if 'background_map_snapshot' in prepared:
            from background_provider import MAP_SNAPSHOT
            new_or_identical(root / MAP_SNAPSHOT, prepared['background_map_snapshot'])
        scope={'run_id':run_id,'source':{'path':str(source),'sha256':sha_file(source),'original_path':str(prepared['source'])},'request':prepared['request'],'authorization':prepared['authorization']}
        new_or_identical(root/'scope.json',encoded(scope));new_or_identical(root/'scope.sha256',(scope_sha(scope)+'\n').encode())
        m={'schema_version':3,'mode':'whole_sheet',**scope,'authorization_scope_sha256':scope_sha(scope),'attempts':[],'estimates':{'type':'conservative_operational_reservations','provider_billing_guarantee':False},'state':'INITIALIZED','artifact_paths':{},'defaults_notice':f"{prepared['request']['frames']} frame(s), {prepared['request']['frame_ms']} ms per frame, {prepared['request']['canvas'][0]} x {prepared['request']['canvas'][1]} canvas."}
        path=root/'run-manifest.json'
        with run_lock(root):
            atomic_json(path,m)
            try:
                if _managed(m):_task_state(path,m,recover_bind=True)
                if defer_start:
                    return _result('INITIALIZED',path,m)
                return _drive(path,m,transport or _transport,poll)
            except Exception as error:
                code=getattr(error,'code','WORKFLOW_INTERRUPTED')
                if code=='RUN_LOCKED' or read_json(path)!=m:
                    raise
                state='RUNTIME_REQUIRED' if code in {'RUNTIME_REQUIRED','NODE_RUNTIME_REQUIRED'} else 'BLOCKED'
                return _save(path,m,state,code,code=='WORKFLOW_INTERRUPTED')
    except Exception as e:
        code=getattr(e,'code','WORKFLOW_INTERRUPTED');state='RUNTIME_REQUIRED' if code in {'RUNTIME_REQUIRED','NODE_RUNTIME_REQUIRED'} else 'BLOCKED'
        return _result(state,path,m,code,code=='WORKFLOW_INTERRUPTED')


def _generate_legacy(options:dict,*,transport=None)->dict:
    try:
        if options.get('max_cost_usd') is None:
            options = options | {'max_cost_usd':0.50}
        poll=_poll(options.get('poll_seconds',45));prepared,missing=_options(options)
        if missing:return _result('NEEDS_INPUT',missing_fields=missing)
        if (prepared['request'].get('camera_view_policy') or prepared['request'].get('guide_generation') or
                prepared['request'].get('continuity_policy') or 'video_model' in prepared['request']):
            raise WorkflowError('TASK_CONTEXT_REQUIRED')
        return _create_run(prepared,poll,transport)
    except Exception as error:return _result('RUNTIME_REQUIRED' if getattr(error,'code',None)=='RUNTIME_REQUIRED' else 'BLOCKED',reason=getattr(error,'code','WORKFLOW_INTERRUPTED'))


def _select_video(prepared, task, transport):
    """Choose with the unspent shared balance, before opening a paid attempt."""
    request = prepared['request']
    if request.get('continuity_policy') and 'video_model' not in request:
        response = (transport or _transport)('video-rates', None)
        if response.get('state') != 'PRICED':
            return _result(response['state'], reason=response.get('block_reason'), task_snapshot=task,
                           retry=response.get('retry_safe', False), next_action='reopen_same_target')
        balance = min(Decimal(task['available_estimate_usd']), Decimal(str(prepared['authorization']['max_cost_usd'])))
        request['video_model'] = video_models.ranked_model(response.get('rates'), balance)
    return None


def _open_profiled_run(prepared, target_id, poll, transport):
    task_path = Path(prepared['request']['task_ref']['task_manifest'])
    directory = task_path.parent/'view-locks'/scope_sha(target_id)
    directory.mkdir(parents=True,exist_ok=True)
    try:
        with run_lock(directory):
            task = task_ledger.inspect_task(task_path)
            for bound in task['runs'].values():
                if bound['target_id'] != target_id or bound.get('parent_run_id'):
                    continue
                existing_path, existing = _load(bound['manifest_path'])
                comparable = dict(prepared['request'])
                if comparable.get('continuity_policy') and 'video_model' not in comparable and 'video_model' in existing['request']:
                    comparable['video_model'] = existing['request']['video_model']
                if comparable.get('view_guides') and existing['request'].get('view_guides'):
                    wanted = dict(comparable['view_guides'])
                    for role in ('start','end'):
                        if role in wanted and 'equals_original_pixels' not in existing['request']['view_guides'].get(role, {}):
                            wanted[role] = {k:v for k,v in wanted[role].items() if k!='equals_original_pixels'}
                    comparable['view_guides'] = wanted
                if existing['request'] != comparable or existing['authorization'] != prepared['authorization']:
                    return _result(path=existing_path,manifest=existing,reason='EXISTING_VIEW_RUN_SCOPE_MISMATCH')
                return inspect(existing_path)
            unavailable = _select_video(prepared, task, transport)
            if unavailable:
                return unavailable
            task_ledger.check_history_context(task_path, target_id, _generation_descriptor(
                prepared['request'], hashlib.sha256(prepared['payload']).hexdigest()))
            initialized = _create_run(prepared,poll,transport,defer_start=True)
    except WorkflowError as err:
        if err.code != 'RUN_LOCKED':
            raise
        return _result('PENDING',reason='VIEW_TARGET_BUSY',retry=True,next_action='reopen_same_target')
    if initialized['state'] != 'INITIALIZED':
        return initialized
    return resume(initialized['run_manifest'],transport=transport,poll_seconds=poll)


def _reopen_before_profile_upgrade(options):
    """Resolve an older bound request before applying source requirements for new videos."""
    if not options.get('task_manifest'):
        return None
    task = task_ledger.inspect_task(options['task_manifest'])
    for bound in task['runs'].values():
        if bound.get('parent_run_id') or options.get('target_id') not in (None, bound['target_id']):
            continue
        path = Path(bound['manifest_path'])
        stored = read_json(path)
        prior = stored.get('request', {})
        if stored.get('mode') != 'whole_sheet' or prior.get('continuity_policy') or prior.get('route') not in ('sheet','video'):
            continue
        previous_options = options | dict(strategy=prior.get('strategy','auto'), require_appearance=False)
        if (prior.get('action') == 'attack' and options.get('frame_ms') is None
                and not _TIMING.search(options.get('request_text') or '')):
            previous_options['frame_ms'] = prior['frame_ms']
        if options.get('max_cost_usd') is None:
            previous_options['max_cost_usd'] = stored['authorization']['max_cost_usd']
        prepared, missing = _options(previous_options)
        if missing:
            return _result('NEEDS_INPUT', missing_fields=missing)
        request = prepared['request']
        original = hashlib.sha256(prepared['payload']).hexdigest()
        target = task['targets'][bound['target_id']]
        if (target['source_sha256'], target['action'], target['orientation']) != (original, request['action'], request['orientation']):
            continue
        _target(task, request, original, bound['target_id'])
        request['task_ref'] = prior['task_ref']
        if prior.get('sheet_review_policy'):
            request['sheet_review_policy'] = prior['sheet_review_policy']
        if 'video_scale_policy' not in prior:
            request.pop('video_scale_policy', None)
        if request != prior or prepared['authorization'] != stored['authorization']:
            return _result(path=path, manifest=stored, reason='EXISTING_RUN_SCOPE_MISMATCH')
        return inspect(path)
    return None


def generate(options:dict,*,transport=None)->dict:
    intent = _intent(options)
    if intent == 'QUOTE':
        return quote(options, transport=transport)
    if intent:
        return _result(intent, next_action='plan_locally')
    if _provider(options) not in ('manus','fal'):
        return _result(reason='PROVIDER_REQUIRED')
    validated_task=None
    try:
        if options.get('request_text'):
            proposed = plan_request(options['request_text'], options.get('source_orientation'),
                                    frames=options.get('frames'), frame_ms=options.get('frame_ms'),
                                    strategy=options.get('strategy') or 'continuity')
            if proposed['state'] != 'CLIPS_PLANNED' or len(proposed['clips']) > 1:
                return proposed
        if _provider(options) == 'manus':
            return manus_video.generate(options)
        implicit = not options.get('strategy') and not options.get('video_model')
        options = dict(options)
        if implicit:
            previous = _reopen_before_profile_upgrade(options)
            if previous:
                return previous
        if not options.get('strategy'):
            if options.get('action') == 'view_guide':
                options['strategy'] = 'auto'
            else:
                options['strategy'] = 'video' if options.get('video_model') else 'continuity'
        poll=_poll(options.get('poll_seconds',45));prepared,missing=_options(options)
        if missing == ['subject.appearance']:
            return _result('NEEDS_SOURCE_REVIEW', missing_fields=missing)
        if missing:return _result('NEEDS_INPUT',missing_fields=missing)
        if not options.get('task_manifest'):raise WorkflowError('TASK_CONTEXT_REQUIRED')
        task_path=str(Path(options['task_manifest']).expanduser().resolve());task=task_ledger.inspect_task(task_path)
        target=_target(task,prepared['request'],hashlib.sha256(prepared['payload']).hexdigest(),options.get('target_id'))
        if not {'provider_animation','alpha_edge_cleanup'}.issubset(task['authorization']['allowed_operations']):raise WorkflowError('OPERATION_NOT_AUTHORIZED')
        validated_task=task
        request = prepared['request']
        # The first intent can precede the strategy event. Reopen that run instead
        # of consuming a second slot while the caller is discovering its manifest.
        for bound in task['runs'].values():
            if bound['target_id'] == target['target_id'] and not bound.get('parent_run_id'):
                existing = Path(bound['manifest_path'])
                if existing.is_file() and 'pending_attempt' in read_json(existing):
                    return inspect(existing)
        if options.get('max_cost_usd') is None:
            prepared['authorization']['max_cost_usd'] = float(task['cap_usd'])
        if implicit and task.get('runs'):
            for bound in task['runs'].values():
                if bound['target_id'] != target['target_id'] or bound.get('parent_run_id'):
                    continue
                stored = read_json(Path(bound['manifest_path']))
                prior = stored.get('request', {})
                if stored.get('mode') == 'whole_sheet' and prior.get('route') in ('sheet','video'):
                    if options.get('max_cost_usd') is None:
                        prepared['authorization']['max_cost_usd'] = stored['authorization']['max_cost_usd']
                    break
        if prepared.get('missing_views'):
            return _result('NEEDS_VIEW_GUIDES', task_snapshot=task, missing_views=prepared['missing_views'],
                           original_sha256=target['source_sha256'], next_action='prepare_and_review_only_missing_views')
        descriptor = None if request.get('continuity_policy') and 'video_model' not in request else _generation_descriptor(request,target['source_sha256'])
        task_ledger.check_history_context(task_path,target['target_id'],descriptor)
        needs_observations = request.get('continuity_policy') or (
            request['strategy'] in {'auto','video'} and action_profiles.supports_profile(request['action'], request['orientation'])
            and 'other_anatomy' not in request)
        if needs_observations and 'motion_profile' not in request:
            return _result('NEEDS_SOURCE_REVIEW', task_snapshot=task,
                           source_path=str(prepared['source']), source_sha256=hashlib.sha256(prepared['payload']).hexdigest())
        prepared['request']['task_ref']=dict(schema='sprite_task_ref_v1',task_id=task['task_id'],task_manifest=task_path,authorization_sha256=task['authorization_sha256'],target_id=target['target_id'])
        if request.get('guide_generation') or request.get('view_guides') or request.get('continuity_policy'):
            return _open_profiled_run(prepared,target['target_id'],poll,transport)
        if request['route'] == 'sheet' and not request.get('guide_generation'):
            request['sheet_review_policy'] = sheet_review.POLICY
        if request.get('sheet_review_policy') or request.get('motion_profile') and request['route'] == 'video':
            descriptor = _generation_descriptor(request, target['source_sha256'])
            for strategy in task['strategies'].values():
                if strategy['target_id'] != target['target_id'] or strategy['effective_descriptor'] != task_ledger.generation_mechanism(descriptor):
                    continue
                previous = task['attempts'][strategy['attempt_keys'][-1]]
                if previous.get('raw_review_policy'):
                    path, run = _load(task['runs'][previous['run_id']]['manifest_path'])
                    # A transparent sheet without a pre-cleanup review keeps its established attempt rules.
                    if request['route'] == 'sheet' and 'sheet_preview' not in run['attempts'][-1] and run['state'] in ASSEMBLED:
                        continue
                    # Reopening across the camera-calibration upgrade preserves a prior scope and its spend.
                    comparable = request if 'video_scale_policy' in run['request'] else {
                        key: value for key, value in request.items() if key != 'video_scale_policy'}
                    if run['request'] == comparable:
                        if run['authorization'] != prepared['authorization']:
                            return _result(path=path, manifest=run, reason='EXISTING_RUN_AUTHORIZATION_MISMATCH')
                        return inspect(path)
                    if request['route'] == 'sheet' and run['state'] in (sheet_review.REQUIRED, sheet_review.APPROVED, sheet_review.UNCERTAIN):
                        return _result(path=path, manifest=run, reason='EXISTING_SHEET_REVIEW_PENDING',
                                       next_action='inspect_existing_sheet', pending_state=run['state'])
                    if request['route'] == 'sheet' and run['state'] in ('PENDING', 'SUBMISSION_STATUS_UNKNOWN'):
                        return _result(path=path, manifest=run, reason='EXISTING_SHEET_ATTEMPT_PENDING',
                                       next_action='inspect_existing_sheet', pending_state=run['state'])
        return _create_run(prepared,poll,transport)
    except Exception as error:return _result('RUNTIME_REQUIRED' if getattr(error,'code',None)=='RUNTIME_REQUIRED' else 'BLOCKED',reason=getattr(error,'code','WORKFLOW_INTERRUPTED'),task_snapshot=validated_task)

def _restricted_run(manifest_path, transport, **options):
    intent = _intent(options)
    if intent == 'QUOTE':
        try:
            _, manifest, _ = _read_scope(Path(manifest_path).expanduser().resolve())
            request = manifest['request']
            if 'manus' in request:
                return manus_video.quote()
            return quote(dict(strategy=request['route'], video_model=request.get('video_model'),
                              task_manifest=request.get('task_ref',{}).get('task_manifest')), transport=transport)
        except (OSError, ValueError, KeyError, TypeError):
            return _result('QUOTE_PENDING', reason='PRICE_NOT_VERIFIABLE')
    if intent:
        return _result(intent, next_action='plan_locally')
    return None


def resume(manifest_path,*,transport=None,poll_seconds=45,request_text=None,local_only=False,allow_local_alpha=False)->dict:
    restricted = _restricted_run(manifest_path, transport, request_text=request_text, local_only=local_only)
    if restricted:
        return restricted
    path=Path(manifest_path).expanduser().resolve();m=None
    try:
        poll=_poll(poll_seconds)
        path,m,_=_read_scope(path)  # Read-only until we own the run, including recovery of a missing bind.
        if m['request'].get('route')=='regional_video_inpaint_v1' and not m.get('derivation'):
            raise WorkflowError('REGIONAL_DRIVER_REQUIRED')
        if m['request'].get('route')=='endpoint_cycle_v1' and not m.get('derivation'):
            raise WorkflowError('ENDPOINT_DRIVER_REQUIRED')
        with run_lock(path.parent):
            path,m=_load(path,recover_bind=True,allow_reservation_lag=True,allow_pending=True)
            if 'pending_attempt' in m:
                _commit_attempt(path, m, recovering=True)
            _repair_reservation_mirrors(path,m)
            if allow_local_alpha and 'manus' in m['request']:
                return _drive(path,m,None,poll,allow_local_alpha=True)
            return _drive(path,m,transport or _transport,poll)
    except Exception as e:
        code=getattr(e,'code','WORKFLOW_INTERRUPTED')
        # Do not mutate outside the lock, particularly after scope/tamper failures.
        return _result('RUNTIME_REQUIRED' if code=='RUNTIME_REQUIRED' else 'BLOCKED',path,m,code,code=='WORKFLOW_INTERRUPTED')

def revise(manifest_path,feedback,*,transport=None,poll_seconds=45,correction=None,request_text=None,local_only=False):
    restricted = _restricted_run(manifest_path, transport, request_text=request_text, description=feedback,
                                 local_only=local_only)
    if restricted:
        return restricted
    path=Path(manifest_path).expanduser().resolve();m=None
    try:
        if not isinstance(feedback,str) or not 1<=len(feedback.strip())<=2000:raise WorkflowError('FEEDBACK_REQUIRED')
        poll=_poll(poll_seconds)
        path,m,_=_read_scope(path)
        if 'manus' in m['request']:
            return _result(path=path, manifest=m, reason='MANUS_NEW_AUTHORIZATION_REQUIRED')
        if m['request'].get('route')=='regional_video_inpaint_v1' and not m.get('derivation'):
            raise WorkflowError('REGIONAL_DRIVER_REQUIRED')
        if m['request'].get('route')=='endpoint_cycle_v1' and not m.get('derivation'):
            raise WorkflowError('ENDPOINT_DRIVER_REQUIRED')
        with run_lock(path.parent):
            path,m=_load(path,allow_pending=True)
            if m.get('derivation'):raise WorkflowError('LOCAL_DERIVATION_REVISION_REQUIRED')
            if 'pending_attempt' not in m:
                _reconcile_reviews(path,m)
                _terminal_primary(path, m)
            if m['state']=='SUBMISSION_STATUS_UNKNOWN':return _result(m['state'],path,m,m.get('block_reason'))
            if m['state'] not in ASSEMBLED|{motion_review.REJECTED,'GUIDE_REJECTED','TECHNICAL_REJECTED','REMOTE_REJECTED','FAILED','CANCELLED'}:raise WorkflowError('REVISION_REQUIRES_FINISHED_ATTEMPT')
            if m['state']=='GUIDE_REJECTED':
                proof=_guide_evidence(m,m['attempts'][-1])
                if (not isinstance(correction,dict) or not isinstance(correction.get('plan'),str)
                        or not correction['plan'].strip() or correction!=dict(proof,plan=correction['plan'])):
                    raise WorkflowError('TASK_CORRECTION_REQUIRED')
                if correction['plan'].strip() not in feedback:
                    feedback+='\nCorrection plan: '+correction['plan'].strip()
            if m['state'] == motion_review.REJECTED:
                rejected = _raw_reviewer(m).receipt(m, m['attempts'][-1])
                if not rejected or not rejected[2]:
                    raise WorkflowError('RAW_REVIEW_INVALID')
                if (not isinstance(correction,dict) or correction.get('defect') not in rejected[2]
                        or correction.get('evidence') != f'{rejected[0]}#sha256={rejected[1]}'):
                    raise WorkflowError('TASK_CORRECTION_REQUIRED')
                if not isinstance(correction.get('plan'),str) or not correction['plan'].strip():
                    raise WorkflowError('TASK_CORRECTION_REQUIRED')
                if correction['plan'].strip() not in feedback:
                    feedback += '\nCorrection plan: ' + correction['plan'].strip()
            if m['state'] in ASSEMBLED:_verify_visual_state(m)
            if 'pending_attempt' in m:
                intent = m['pending_attempt']
                if (intent['feedback'], intent['correction']) != (feedback.strip(), correction):
                    raise WorkflowError('ATTEMPT_LEDGER_TAMPERED')
                _commit_attempt(path, m, recovering=True)
            else:
                _new_attempt(path,m,feedback.strip(),correction)
            return _drive(path,m,transport or _transport,poll)
    except Exception as e:return _result(path=path,manifest=m,reason=getattr(e,'code','WORKFLOW_INTERRUPTED'))

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    gen=argparse.ArgumentParser(add_help=False)
    gen.add_argument('--source');gen.add_argument('--action');gen.add_argument('--orientation')
    gen.add_argument('--frames',type=int);gen.add_argument('--frame-ms',type=int);gen.add_argument('--canvas',default='source')
    gen.add_argument('--loop',choices=['auto','true','false'],default='auto')
    gen.add_argument('--max-cost-usd',type=float);gen.add_argument('--max-generation-attempts',type=int,default=2)
    gen.add_argument('--workspace-root');gen.add_argument('--description');gen.add_argument('--pixel-art',choices=['true','false'])
    gen.add_argument('--strategy',choices=['continuity','auto','sheet','video'],
                     help='New animations default to continuity. Explicit auto and video retain the original routing.')
    gen.add_argument('--video-model',choices=[*video_models.ALIASES, *video_models.ALIASES.values()],
                     help='Pin one video endpoint when a specific model was requested.')
    gen.add_argument('--ffmpeg-exe');gen.add_argument('--cycle-start-seconds',type=float);gen.add_argument('--cycle-duration-seconds',type=float)
    gen.add_argument('--poll-seconds',type=float,default=45)
    gen.add_argument('--subject-file',help='Observed anatomy or layer, attachments and scale landmarks from the source PNG.')
    gen.add_argument('--provider', choices=['fal','manus'], default='fal')
    gen.add_argument('--manus-profile', help='Isolated credential profile, e.g. nicolas.')
    gen.add_argument('--manus-agent', choices=['standard','lite'])
    gen.add_argument('--manus-task', help='Stable identifier for the authorized set of actions.')
    gen.add_argument('--accept-variable-credits', action='store_true', help='Authorize a single Manus task with variable credit usage.')
    gen.add_argument('--manus-video', help='Existing MP4 for offline import, with no provider submission.')
    gen.add_argument('--allow-local-alpha', action='store_true', help='Apply existing permission for local background cleanup.')
    gen.add_argument('--task-manifest');gen.add_argument('--target-id')
    gen.add_argument('--local-only', action='store_true', help='Do not connect to FAL, even for prices.')
    gen.add_argument('--require-appearance', action='store_true', help='Require verified features and surface from the PNG.')
    gen.add_argument('--request',dest='request_text');gen.add_argument('--source-orientation')
    gen.add_argument('--start-orientation');gen.add_argument('--guide-library')
    gen.add_argument('--start-guide');gen.add_argument('--end-guide');gen.add_argument('--support')
    commands.add_parser('generate', parents=[gen])
    commands.add_parser('quote', parents=[gen], help='Read prices without uploading images or reserving a budget.')
    planner=commands.add_parser('plan');planner.add_argument('--request', required=True)
    planner.add_argument('--strategy',choices=['continuity','auto','sheet','video'])
    planner.add_argument('--source-orientation');planner.add_argument('--frames',type=int);planner.add_argument('--frame-ms',type=int)
    denial=commands.add_parser('reject-guide')
    for flag in ('run-manifest','attempt-id','guide-sha256','reason'):
        denial.add_argument('--'+flag,required=True)
    denial.add_argument('--guide-library')
    for name in ['resume','inspect','revise']:
        sub=commands.add_parser(name);sub.add_argument('--run-manifest',required=True)
        if name=='resume':sub.add_argument('--allow-local-alpha',action='store_true')
        if name!='inspect':
            sub.add_argument('--poll-seconds',type=float,default=45)
            sub.add_argument('--request',dest='request_text')
            sub.add_argument('--local-only',action='store_true')
        if name=='revise':sub.add_argument('--feedback',required=True);sub.add_argument('--correction-file')
    review_parser=commands.add_parser('review');review_parser.add_argument('--run-manifest',required=True);review_parser.add_argument('--review-file',required=True)
    raw_parser=commands.add_parser('review-raw');raw_parser.add_argument('--run-manifest',required=True);raw_parser.add_argument('--review-file',required=True)
    selection_parser=commands.add_parser('select-frames');selection_parser.add_argument('--run-manifest',required=True)
    selection = selection_parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--indices',type=int,nargs='+')
    selection.add_argument('--stride-contacts',type=int,nargs=3,metavar=('FIRST','OPPOSITE','RETURN'),
                           help='Observed source indices for one walk or run stride, from one loaded contact to its next occurrence.')
    export_parser=commands.add_parser('export');export_parser.add_argument('--run-manifest',required=True);export_parser.add_argument('--output-dir',required=True)
    options=vars(parser.parse_args(argv));command=options.pop('command')
    if command=='reject-guide':
        result=reject_guide(options['run_manifest'],options['attempt_id'],options['guide_sha256'],
                            options['reason'],guide_library=options.get('guide_library'))
        if result['state']=='GUIDE_REJECTED':
            print(json.dumps(result,ensure_ascii=False))
            return 0
    elif command=='generate':result=generate(options)
    elif command=='quote':result=quote(options)
    elif command=='plan':result=plan_request(options['request'], options['source_orientation'], frames=options['frames'], frame_ms=options['frame_ms'],strategy=options.get('strategy'))
    elif command=='inspect':result=inspect(options['run_manifest'])
    elif command=='resume':result=resume(options['run_manifest'],poll_seconds=options['poll_seconds'],
                                         request_text=options['request_text'],local_only=options['local_only'],
                                         allow_local_alpha=options['allow_local_alpha'])
    elif command=='review':result=record_visual_review(options['run_manifest'],options['review_file'])
    elif command=='review-raw':result=review_raw(options['run_manifest'],options['review_file'])
    elif command=='select-frames':result=select_frames(options['run_manifest'],options['indices'],stride_contacts=options['stride_contacts'])
    elif command=='export':result=export_artifacts(options['run_manifest'],options['output_dir'])
    else:result=revise(options['run_manifest'],options['feedback'],poll_seconds=options['poll_seconds'],
                       request_text=options['request_text'],local_only=options['local_only'],
                       correction=read_json(options['correction_file']) if options.get('correction_file') else None)
    print(json.dumps(result,ensure_ascii=False));return 0 if result['state'] in {READY,DELIVERABLE,'QUOTED','LOCAL_ONLY','GENERATION_SUPPRESSED','PENDING','MANUS_WAITING','MANUS_LOCAL_ALPHA_REQUIRED','NEEDS_INPUT','NEEDS_SOURCE_REVIEW','NEEDS_VIEW_GUIDES','CLIPS_PLANNED','GUIDE_IMAGE_READY',motion_review.REQUIRED,motion_review.APPROVED,sheet_review.UNCERTAIN} else 2
if __name__=='__main__':raise SystemExit(main())
