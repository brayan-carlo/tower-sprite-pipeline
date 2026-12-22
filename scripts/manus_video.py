"""Source-conditioned Manus video for the common v3 motion and alignment workflow."""
import hashlib
import io
import json
from pathlib import Path
import re
import time

from PIL import Image
import manus_api
from sheet_workflow_state import (WorkflowError, checked_bytes, encoded, new_or_identical,
                                  read_json, run_lock, scope_sha, sha_file)

CREDIT_NOTICE = "variable_credits_no_hard_cap"
MODEL = "manus-agent-video-v2"


def usage_source(manifest):
    """The local alignment adds no billable job. Keep the original task's observed usage."""
    if manifest.get("derivation"):
        snapshot = Path(manifest["source"]["path"]).parent / "derivation" / "parent-manifest.json"
        try:
            if sha_file(snapshot) != manifest["derivation"]["files"]["parent-manifest.json"]:
                return {}
            manifest = read_json(snapshot)
        except (OSError, WorkflowError, KeyError):
            return {}
    return (manifest.get("attempts") or [{}])[-1].get("jobs", {}).get("primary", {})


def quote():
    import generic_sprite_workflow as workflow
    return workflow._result("QUOTE_PENDING", reason="MANUS_PRICE_NOT_VERIFIABLE",
                            provider="manus", pricing=CREDIT_NOTICE, next_action="review_variable_credits")


def _prompt(request, action):
    ending = ("Use end.png as the last pose." if "end" in request.get("view_guides", {}) else
              "Return to start.png for a seamless loop." if request["loop"] else "Keep the intended final pose.")
    return (
        "Use the attached start.png for exactly one five-second image-to-video generation "
        "with MiniMax H3 at 768p. Return the original MP4 as one downloadable attachment. "
        "No audio, extra generations, retries, purchases, passes, external accounts, or postproduction. "
        "If unavailable, stop. Use only the provided images. Keep the square camera area unchanged. "
        "For widescreen extend only the neutral #6E6E6E background. No floor, cast shadow, text or zoom. "
        "Keep the body centered horizontally with natural vertical motion, all extremities, equipment "
        "and attachments inside the square. Preserve the exact drawing style, color clusters and proportions. "
        + ending + "\n" + action
    )


def _item(value, error):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", value):
        raise WorkflowError(error)
    return value


def _settings(options, prepared):
    video = options.get("manus_video")
    if video:
        path = Path(video).expanduser().resolve(strict=True)
        if not path.is_file() or path.stat().st_size > manus_api.MAX_VIDEO:
            raise WorkflowError("MANUS_MP4_INVALID")
        data = manus_api.checked_video(path.read_bytes())
        return dict(mode="import", video_sha256=hashlib.sha256(data).hexdigest()), data
    name = manus_api.profile_name(options.get("manus_profile") or "default")
    task = _item(options.get("manus_task"), "MANUS_TASK_REQUIRED")
    q = prepared["request"]
    target = options.get("target_id") or scope_sha([hashlib.sha256(prepared["payload"]).hexdigest(),
                                                   q["action"], q["orientation"], q.get("start_orientation")])
    agent = options.get("manus_agent") or "standard"
    if agent not in ("standard", "lite"):
        raise WorkflowError("MANUS_AGENT_INVALID")
    return dict(mode="api", profile=name, task=task, target=_item(target, "MANUS_TARGET_INVALID"),
                agent=agent, cost_basis=CREDIT_NOTICE), None


def generate(options):
    """One sealed target per authorized action. Repeating generate reopens the existing run."""
    import generic_sprite_workflow as workflow
    manifest = None
    try:
        if (options.get("task_manifest") or options.get("strategy") not in (None, "continuity", "video")
                or options.get("video_model") or options.get("action") == "view_guide"):
            raise WorkflowError("MANUS_VIDEO_SCOPE_REQUIRED")
        if options.get("max_cost_usd") is not None and not options.get("manus_video"):
            raise WorkflowError("MANUS_HARD_CAP_UNAVAILABLE")
        poll = workflow._poll(options.get("poll_seconds", 45))
        prepared, missing = workflow._options(dict(options, strategy="continuity", require_appearance=True,
                                                    max_cost_usd=0, max_generation_attempts=1))
        if missing:
            state = "NEEDS_SOURCE_REVIEW" if missing == ["subject.appearance"] else "NEEDS_INPUT"
            return workflow._result(state, missing_fields=missing)
        if prepared.get("missing_views"):
            return workflow._result("NEEDS_VIEW_GUIDES", missing_views=prepared["missing_views"],
                                    next_action="prepare_and_review_only_missing_views")
        q = prepared["request"]
        if not q.get("motion_profile") or q["route"] != "video":
            raise WorkflowError("MANUS_VIDEO_SCOPE_REQUIRED")
        settings, data = _settings(options, prepared)
        q["manus"] = settings
        prepared["authorization"]["source"] = "manus_" + settings["mode"]
        prepared["authorization"]["allow_local_alpha"] = options.get("allow_local_alpha") is True
        if data is None:
            if options.get("accept_variable_credits") is not True:
                return workflow._result("BLOCKED", reason="MANUS_CREDIT_APPROVAL_REQUIRED", pricing=CREDIT_NOTICE)
            # Separate account, credit unit and permissions from any FAL dollar ledger.
            root = prepared["workspace"] / "manus-tasks" / scope_sha(settings["task"])
            root.mkdir(parents=True, exist_ok=True)
            if root.resolve() != root:
                raise WorkflowError("WORKSPACE_NOT_ALLOWED")
            with run_lock(root):
                new_or_identical(root / "scope.json", encoded(dict(task=settings["task"], profile=settings["profile"])))
                entry = root / (scope_sha(settings["target"]) + ".json")
                if entry.exists():
                    binding = read_json(entry)
                    manifest, prior, _ = workflow._read_scope(binding["run_manifest"])
                    if (prior["authorization_scope_sha256"] != binding["scope_sha256"]
                            or prior["source"]["sha256"] != hashlib.sha256(prepared["payload"]).hexdigest()
                            or prior["request"] != q):
                        raise WorkflowError("MANUS_TARGET_CONFLICT")
                else:
                    manus_api.get_key(settings["profile"])
                    result = workflow._create_run(prepared, 0, None, defer_start=True)
                    if result["state"] != "INITIALIZED":
                        return result
                    manifest = Path(result["run_manifest"])
                    new_or_identical(entry, encoded(dict(run_manifest=str(manifest),
                        scope_sha256=read_json(manifest)["authorization_scope_sha256"])))
        else:
            result = workflow._create_run(prepared, 0, None, defer_start=True)
            if result["state"] != "INITIALIZED":
                return result
            manifest = Path(result["run_manifest"])
            new_or_identical(manifest.parent / "input.mp4", data)
        with run_lock(manifest.parent):
            path, m = workflow._load(manifest)
            return workflow._drive(path, m, None, poll, allow_manus_submit=True,
                                   allow_local_alpha=options.get("allow_local_alpha") is True)
    except (OSError, ValueError, KeyError, TypeError) as error:
        code = getattr(error, "code", "MANUS_WORKFLOW_BLOCKED")
        return workflow._result("KEY_SETUP_REQUIRED" if code == "MANUS_API_KEY_MISSING" else "BLOCKED",
                                path=manifest, reason=code)


def _config(m, a):
    import generic_sprite_workflow as workflow
    q = m["request"]
    action = workflow._prompt(q, None)
    if a["prompt"] != action:
        raise WorkflowError("JOB_CONFIG_TAMPERED")
    refs = [a["prepared"]]
    if "prepared_end" in a:
        refs.append(a["prepared_end"])
    return dict(schema_version=3, model=MODEL, provider=q["manus"], max_cost_usd=0,
                authorization=dict(request_authorized=True, scope_sha256=m["authorization_scope_sha256"]),
                input=dict(prompt=_prompt(q, action),
                           images=[dict(path=r["path"], sha256=r["sha256"]) for r in refs]))


def _receipt(directory, job):
    receipt = read_json(directory / "task-id.json")
    if (receipt.get("config") != job["config_sha256"] or not isinstance(receipt.get("id"), str)
            or not manus_api.IDENTIFIER.fullmatch(receipt["id"])
            or job.get("request_id") not in (None, receipt["id"])):
        raise WorkflowError("MANUS_TASK_MISMATCH")
    return receipt


def _submit(client, config, directory, job):
    binding = dict(config=job["config_sha256"], owner=client.owner())
    images = [(name, checked_bytes(rec["path"], rec["sha256"])) for name, rec in
              zip(("start.png", "end.png"), config["input"]["images"])]
    if (directory / "submission.claim").exists():
        raise WorkflowError("SUBMISSION_STATUS_UNKNOWN")
    new_or_identical(directory / "submission.claim", encoded(binding))
    try:
        task_id = client.create(config["provider"]["agent"], config["input"]["prompt"], images)
        new_or_identical(directory / "task-id.json", encoded(dict(binding, id=task_id)))
    except Exception as error:
        # A timeout may follow a successful create. Never infer failure and resubmit.
        return dict(state="SUBMISSION_STATUS_UNKNOWN", block_reason=getattr(error, "code", "MANUS_CREATE_INTERRUPTED"))
    return None


def _fetch(settings, config, job, directory, deadline, allow_submit):
    if settings["mode"] == "import":
        return checked_bytes(directory.parents[1] / "input.mp4", settings["video_sha256"])
    task_file = directory / "task-id.json"
    if not task_file.exists() and (directory / "submission.claim").exists():
        return dict(state="SUBMISSION_STATUS_UNKNOWN", block_reason="MANUS_CREATE_INTERRUPTED")
    if not task_file.exists() and not allow_submit:
        raise WorkflowError("MANUS_AUTHORIZED_GENERATE_REQUIRED")
    client = manus_api.Client(settings["profile"])
    if not task_file.exists():
        failed = _submit(client, config, directory, job)
        if failed:
            return failed
    else:
        if client.owner() != _receipt(directory, job)["owner"]:
            raise WorkflowError("MANUS_ACCOUNT_MISMATCH")
    task_id = _receipt(directory, job)["id"]
    job["request_id"] = task_id
    while True:
        status, credits = client.status(task_id)
        if credits is not None:
            job["credit_usage"] = credits
        if status == "stopped":
            return client.video(task_id)
        if status == "waiting":
            return dict(state="MANUS_WAITING", block_reason="MANUS_USER_INPUT_REQUIRED")
        if status != "running":
            return dict(state="FAILED", block_reason="MANUS_TASK_FAILED")
        if time.monotonic() + 5 > deadline:
            return dict(state="IN_PROGRESS", request_id=task_id)
        time.sleep(5)


def primary(path, m, a, deadline, allow_submit):
    import generic_sprite_workflow as workflow
    workflow._verify_prepared(m, a)
    config = _config(m, a)
    directory = path.parent / "attempt-01" / "primary"
    directory.mkdir(exist_ok=True)
    digest = scope_sha(config)
    new_or_identical(directory / "config.json", encoded(config))
    new_or_identical(directory / "config.sha256", (digest + "\n").encode())
    job = a["jobs"].setdefault("primary", dict(path=str(directory), config_sha256=digest, reserved_usd=0,
                                             request_id=None, state="NEW"))
    if job["state"] in ("DOWNLOADED", "FAILED", "SUBMISSION_STATUS_UNKNOWN"):
        return job
    workflow._save(path, m)
    try:
        result = _fetch(m["request"]["manus"], config, job, directory, deadline, allow_submit)
        if isinstance(result, bytes):
            raw = directory / "raw.mp4"
            new_or_identical(raw, manus_api.checked_video(result))
            result = dict(state="DOWNLOADED", raw_path=str(raw), raw_sha256=sha_file(raw))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        code = getattr(error, "code", "MANUS_RESPONSE_INVALID")
        result = dict(state="KEY_SETUP_REQUIRED" if code == "MANUS_API_KEY_MISSING" else "BLOCKED",
                      block_reason=code, retry_safe=bool(job["request_id"]))
    job.pop("block_reason", None)
    job.pop("retry_safe", None)
    job.update(result)
    workflow._save(path, m)
    return result


def check_run(m):
    """Require a genuine reviewed selection and a bound receipt before alignment/export."""
    import generic_sprite_workflow as workflow
    q = m["request"]
    settings = q["manus"]
    if (q["route"] != "video" or not q.get("motion_profile") or q.get("grounded") is not False
            or q.get("continuity_policy") != workflow.video_models.CONTINUITY
            or not q.get("alignment_policy") or workflow._managed(m) or len(m["attempts"]) > 1
            or m["authorization"]["max_generation_attempts"] != 1 or settings["mode"] not in ("api", "import")):
        raise WorkflowError("MANUS_SCOPE_INVALID")
    if not m["attempts"]:
        if m["state"] != "INITIALIZED":
            raise WorkflowError("MANUS_SCOPE_INVALID")
        return
    a = m["attempts"][0]
    if set(a["jobs"]) - {"primary"}:
        raise WorkflowError("MANUS_SCOPE_INVALID")
    if m["state"] in workflow.ASSEMBLED and not (a.get("sampling") and a.get("matte") and a.get("raw_review_sha256")):
        raise WorkflowError("RAW_APPROVAL_REQUIRED")
    if not a["jobs"]:
        if m["state"] in workflow.ASSEMBLED or a.get("sampling"):
            raise WorkflowError("MANUS_SCOPE_INVALID")
        return
    workflow._verify_prepared(m, a)
    job = a["jobs"]["primary"]
    directory = Path(job["path"])
    if job["config_sha256"] != scope_sha(_config(m, a)):
        raise WorkflowError("JOB_CONFIG_TAMPERED")
    if settings["mode"] == "api" and (job.get("request_id") or job["state"] == "DOWNLOADED"):
        receipt = _receipt(directory, job)
        if (receipt["id"] != job["request_id"] or read_json(directory / "submission.claim") !=
                dict(config=job["config_sha256"], owner=receipt["owner"])):
            raise WorkflowError("MANUS_TASK_MISMATCH")
    if (a.get("raw_preview") or a.get("sampling")) and job["state"] != "DOWNLOADED":
        raise WorkflowError("RAW_TAMPERED")
    if job["state"] == "DOWNLOADED":
        if (Path(job["raw_path"]) != directory / "raw.mp4"
                or settings.get("video_sha256", job["raw_sha256"]) != job["raw_sha256"]):
            raise WorkflowError("RAW_TAMPERED")
    if a.get("sampling"):
        workflow._verify_sampling(m, a)
    if a.get("matte"):
        if a.get("local_alpha_authorized") is not True or set(a["matte"]) != {"square.png", "alpha.png"}:
            raise WorkflowError("MANUS_ALPHA_TAMPERED")
        for name, digest in a["matte"].items():
            if sha_file(directory.parent / name) != digest:
                raise WorkflowError("MANUS_ALPHA_TAMPERED")


def _interior_alpha(pose, regions):
    """Clear only enclosed gray components identified in this pose's signed-off review."""
    from sequential_reconstruction import CHROMA_RGB_DISTANCE_MAX
    error = "MANUS_INTERIOR_REVIEW_INVALID"
    if not isinstance(regions, list) or not regions:
        raise WorkflowError(error)
    alpha = pose.getchannel("A")
    for region in regions:
        if not isinstance(region, dict):
            raise WorkflowError(error)
        seed, count, bounds = (region.get(key) for key in ("seed", "pixels", "bounds"))
        if (not isinstance(seed, list) or len(seed) != 2
                or not isinstance(bounds, list) or len(bounds) != 4
                or any(type(v) is not int for v in seed + bounds + [count])
                or not 0 < count <= pose.width * pose.height
                or not isinstance(region.get("notes"), str) or not region["notes"].strip()):
            raise WorkflowError(error)
        pending, group = [tuple(seed)], set()
        while pending:
            x, y = point = pending.pop()
            if point in group or not (0 <= x < pose.width and 0 <= y < pose.height):
                continue
            if (alpha.getpixel(point) != 255 or
                    sum((v - 110) ** 2 for v in pose.getpixel(point)[:3]) > CHROMA_RGB_DISTANCE_MAX ** 2):
                continue
            if x in (0, pose.width - 1) or y in (0, pose.height - 1) or len(group) >= count:
                raise WorkflowError(error)
            group.add(point)
            pending.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
        if len(group) != count:
            raise WorkflowError(error)
        xs, ys = zip(*group)
        if [min(xs), min(ys), max(xs) + 1, max(ys) + 1] != bounds:
            raise WorkflowError(error)
        for point in group:
            alpha.putpixel(point, 0)
    result = pose.copy()
    result.putalpha(alpha)
    return result


def clean_grid(path, m, a):
    """Use one camera window for the full clip. Reject any crop that would cut visible pixels."""
    from action_video_review import receipt
    from local_animation_import import AnimationImportError, _matte
    from sheet_video import png_bytes
    if a.get("local_alpha_authorized") is not True:
        raise WorkflowError("LOCAL_ALPHA_PERMISSION_REQUIRED")
    review_path, digest, _ = receipt(m, a, require_pass=True)
    marks = json.loads(checked_bytes(review_path, digest)).get("interior_gray", {})
    expected = {str(i + 1) for i in range(len(a["sampling"]["frame_paths"]))}
    if not isinstance(marks, dict) or set(marks) - expected:
        raise WorkflowError("MANUS_INTERIOR_REVIEW_INVALID")
    q = m["request"]
    folder = path.parent / "attempt-01"
    gray = alpha = None
    for idx, (frame, digest) in enumerate(zip(a["sampling"]["frame_paths"], a["sampling"]["selection"]["frame_sha256"])):
        with Image.open(io.BytesIO(checked_bytes(frame, digest))) as source:
            try:
                pose, _ = _matte(source.convert("RGBA"))
            except AnimationImportError:
                raise WorkflowError("MANUS_MATTE_REVIEW_REQUIRED") from None
            side = min(pose.size)
            x, y = (pose.width - side) // 2, (pose.height - side) // 2
            box = (x, y, x + side, y + side)
            left, top, right, bottom = pose.getchannel("A").getbbox()
            if left <= x or top <= y or right >= x + side or bottom >= y + side:
                raise WorkflowError("CELL_CLIPPED")
            if gray is None:
                size = (side * q["columns"], side * q["rows"])
                gray = Image.new("RGB", size, (110, 110, 110))
                alpha = Image.new("RGBA", size)
            origin = ((idx % q["columns"]) * side, (idx // q["columns"]) * side)
            gray.paste(source.crop(box), origin)
            cell = pose.crop(box)
            if str(idx + 1) in marks:
                cell = _interior_alpha(cell, marks[str(idx + 1)])
            alpha.paste(cell, origin)
    for name, image in (("square.png", gray), ("alpha.png", alpha)):
        new_or_identical(folder / name, png_bytes(image))
    a["matte"] = {name: sha_file(folder / name) for name in ("square.png", "alpha.png")}
    return folder / "alpha.png", folder / "square.png"
