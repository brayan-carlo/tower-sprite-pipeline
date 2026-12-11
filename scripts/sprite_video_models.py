"""Fal presets used by the managed five-second image-to-video workflow."""
from decimal import Decimal, localcontext

from sheet_workflow_state import WorkflowError


H3 = 'minimax/h3-max/image-to-video'
KLING_4 = 'kling/v4/image-to-video'
KLING_3 = 'fal-ai/kling-video/v3/pro/image-to-video'
KLING_26 = 'fal-ai/kling-video/v2.6/pro/image-to-video'
PREFERENCE = (KLING_4, KLING_3, KLING_26)
KLING_MODELS = frozenset(PREFERENCE)
ALIASES = {'kling-4': KLING_4, 'kling-3-pro': KLING_3, 'kling-2.6-pro': KLING_26, 'h3': H3}
CLEANUP = 'fal-ai/ideogram/remove-background'
CONTINUITY = 'adjacent_selected_v1'


def video_model(request):
    model = request.get('video_model', H3)
    if not isinstance(model, str) or (model != H3 and model not in KLING_MODELS):
        raise WorkflowError('VIDEO_MODEL_UNSUPPORTED')
    return model


def model_id(value):
    if not isinstance(value, str):
        raise WorkflowError('VIDEO_MODEL_UNSUPPORTED')
    return video_model({'video_model': ALIASES.get(value, value)})


def ranked_model(rates, balance):
    """Rank by preset preference only after reserving enough for video and cleanup."""
    from sprite_task_ledger import _money

    if not isinstance(rates, dict) or CLEANUP not in rates or not KLING_MODELS.intersection(rates):
        raise WorkflowError('PRICE_NOT_VERIFIABLE')
    with localcontext() as ctx:
        ctx.prec = 512
        cleanup = Decimal(_money(rates[CLEANUP], True))
        for model in PREFERENCE:
            if model in rates and Decimal(_money(rates[model], True)) * 6 + cleanup <= balance:
                return model
    raise WorkflowError('TASK_BUDGET_EXCEEDED')
