# Generic sprite sheet workflow (v3)

For a requested Manus video, follow [Manus API or offline MP4](manus-video.md) for acquisition, authorization and credits. The FAL pricing, model selection and hosted cleanup steps below are specific to FAL. Reuse the same source profile, directional guides, raw review, body alignment, visual review and export for both providers.

For a front, rear or three-quarter walk/attack, a walking turn, or a multi-clip request, use [directional views and sequences](directional-views.md) for camera wording, the reviewed guide registry, default timing and local composition.

Use this reference for a new animation request built from one supplied isolated PNG. The facade owns backend selection, pricing, durable state, bounded retries, cleanup, frame selection and assembly.

## Conversation contract

Resolve the request from the current conversation in this shape:

1. Identify the single supplied source image. Reuse an explicit recent source; ask which image only when the source is absent or ambiguous.
2. Reuse any action, orientation, dimensions, timing, loop preference, cost cap and authorization already stated in the current request context.
3. Ask one compact question containing only the missing action and/or orientation. Do not ask for fields that have defaults.
4. Once source, action and orientation are known, explain the effective defaults briefly and proceed under the existing task authorization. Resolve the shared ledger using [task-budget-and-corrections.md](task-budget-and-corrections.md); this is agent bookkeeping. If no verified v3 manifest exists, the first facade command is `generate` with that actual task context.

Defaults are 8 frames at 150 ms per frame for a new attack and 100 ms for a walk, run or turn, the source image dimensions as each frame's canvas, pixel-art handling and a horizontal sprite-sheet delivery. Walk, run, idle and fly loop by default. Other actions play once. A new task has US$2 in total unless another cap was authorized. The usual generation limit is two attempts, subject to the remaining balance.

### Check the current request before spending

On `resume` or `revise`, pass the user's new conditions through `--request` or the Python keyword `request_text`. A quote for an existing run uses the stored route and model without advancing the run. Use `--local-only` or `local_only=True` to prevent all FAL traffic. A planning-only request cannot start a generation.

A local-only instruction such as “sin FAL” prevents all provider traffic. “No generes” or “without spending” permits local planning. For “solo cotizá” or “just get a quote”, use `quote` or Python `quote(options)`. It needs no image. Include an existing task to report the remaining estimate. A quote uses pricing GETs only. It never uploads, reserves funds, opens a job or authorizes a subsequent action. `QUOTED` reports the estimated primary cost, possible cleanup and total in USD. `fits_budget` uses the smaller applicable budget. `QUOTE_PENDING` means the price is unverified.

```powershell
& $pythonExe -B scripts/generic_sprite_workflow.py quote --request "Caminá hacia el oeste, solo cotizá" --task-manifest $taskManifest
& $pythonExe -B scripts/generic_sprite_workflow.py quote --request "Walk west, quote only"
& $pythonExe -B scripts/generic_sprite_workflow.py plan --request "Camina en 6 cuadros de 80 ms y ataca en 4 cuadros de 120 ms" --source-orientation right
& $pythonExe -B scripts/generic_sprite_workflow.py plan --request "Walk and attack in eight directions"
```

The first sequence lasts 960 ms. The last command plans 16 independent clips. Generate each authorized clip separately after checking the view guides. Explicit frame count and frame delay options take priority over prose. Reuse existing manifests with their original timing.

The normal supported ranges are 2–16 frames, 20–1000 ms in 10 ms increments, 16–4096 pixels per canvas dimension, and at most 64 million output pixels. The facade takes the effective cap from the shared ledger. Apply an explicitly requested lower run limit with `--max-cost-usd`. An existing run retains its sealed local limit. If the full reservation exceeds the available amount, retain the reported refusal and earlier exposure. A higher total for an existing task requires explicit authorization for that task and amount. [Increasing the same task's budget](task-budget-and-corrections.md#increasing-the-same-tasks-budget)

Do not request a guide, run ID, request JSON, runtime path, provider/backend selection, frame count, timing, canvas, loop choice, or budget when the corresponding value is already known or has a documented default. A request to perform the operation is its authorization within the stated/default cap. Price refresh, known-ID resume and an in-scope bounded revision do not create another approval gate.

## Model selection for new motion

For a new animation, omitting `--strategy` selects `continuity`. The facade reads current account prices and selects the first preset whose five seconds of video, one extra reserved second and one possible cleanup fit both the remaining task balance and the run cap. The order is Kling 4 at 720p SDR, Kling 3 Pro with audio off, then Kling 2.6 Pro with audio off. Before submission the facade quotes and reserves the exact job again. Model selection is automatic. Record the model used and judge the actual frames before making a quality comparison. [Kling 4](https://fal.ai/models/kling/v4/image-to-video/llms.txt) · [Kling 3 Pro](https://fal.ai/models/fal-ai/kling-video/v3/pro/image-to-video/llms.txt) · [Kling 2.6 Pro](https://fal.ai/models/fal-ai/kling-video/v2.6/pro/image-to-video/llms.txt)

A request for a particular model can pin `--strategy continuity --video-model` with `kling-4`, `kling-3-pro`, `kling-2.6-pro` or `h3`. Use `--strategy auto` explicitly to retain the prior routing. It selects H3 for lateral walks and for walks, attacks and turns conditioned on reviewed views. The other combinations use a Nano Banana 2 Edit sheet. Explicit `--strategy video` without a model keeps H3. Single-pose guides use Nano. Reopen a historical manifest using its stored strategy. An explicit native or local-only request follows its corresponding native workflow.

Generate the movement as one clip from the same reviewed reference. For a turn, provide its reviewed starting and ending views. For a loop, anchor the closing pose to the start. For an open action, allow its intended final pose. Select all output frames from that clip, keeping the original PNG for scale and appearance checks.

Use the source observations appropriate to the subject's anatomy. For a moth flying left, the agent can save the following observations from a matching PNG as the JSON passed to `--subject-file`. Replace them with the features actually visible in the supplied source.

```json
{
  "anatomy": "other",
  "description": "Four marked wings join the thorax behind two pale antennae. The lower eyespot remains visible as the near forewing rises.",
  "scale_anchors": ["width of the head between the eyes", "distance between the forewing roots"],
  "appearance": {
    "features": "A dark angular rim encloses the near wing's pale eyespot.",
    "surface": "Blue-gray scales form low-contrast two-pixel clusters with cream highlights."
  }
}
```

Keep the full action wording when preparing the shared target and clip. For example, `correr de manera salvaje` requests a run loop and `ataque descendente con espada` requests one descending strike. Use the specific contact and equipment checks for supported lateral actions. [Lateral action review](lateral-action-review.md)

All new v3 scopes preserve the cells' shared origin and one common scale (`grounded=false`) and seal `alignment_policy=body_x_preserve_y_v1`. This retains body motion and foot heights before the separate body-X alignment. Follow [body-alignment.md](body-alignment.md) to annotate the body, create an X-only derivative and verify it before PASS/export. Weapons and tails must not determine the center. Existing manifests and resumes retain their stored request; old normalization cannot regain erased bounce. Provider anatomy/camera/gait defects still require visual rejection or a justified correction.

## Runtime discovery

Run the facade with Python 3.12-compatible `Pillow`; use Node 22 or newer for its native-fetch transport. The video route also requires external FFmpeg. Discover available runtimes on the user's machine and pass `--ffmpeg-exe` only when discovery does not already find the correct binary. Dependency discovery and selection are agent tasks; do not make the user choose executables. Do not install a dependency inside the active skill directory.

Direct Node transport also needs Python for the shared OS-backed lock helper;
set `TOWER_SPRITE_PYTHON_EXE` to the resolved absolute interpreter when needed.
The facade supplies its interpreter. `.job-state.lock` and `.download.lock`
record an owner and unique token, and can recover historical PID-only locks
only when the OS confirms that owner has terminated. Active or unverifiable
owners retain `STATE_LOCKED` / `DOWNLOAD_IN_PROGRESS`. Persistent `.gate` files
serialize ownership changes and should remain in place. Neither age nor lock
recovery clears `submission.claim`: an uncertain submit still needs its durable
request ID to continue through GET, with no new POST.

Use Python with `-B` and set `PYTHONDONTWRITEBYTECODE=1`. Run the examples from the skill root. Set the variables from the source, the managed task and the manifest returned by the command.

```powershell
& $pythonExe -B scripts/generic_sprite_workflow.py generate --source $sourcePath --action fly --orientation left --require-appearance --subject-file $subjectFile --task-manifest $taskManifest --target-id $targetId
& $pythonExe -B scripts/generic_sprite_workflow.py resume --run-manifest $runManifest --poll-seconds 45
& $pythonExe -B scripts/generic_sprite_workflow.py inspect --run-manifest $runManifest
& $pythonExe -B scripts/generic_sprite_workflow.py revise --run-manifest $runManifest --feedback 'La pierna cercana debe avanzar en el contacto opuesto.' --correction-file $correctionFile --poll-seconds 45
```

The public commands are `plan`, `quote`, `generate`, `resume`, `inspect`, `revise`, `select-frames`, `review-raw`, `review` and `export`. `inspect` is read-only. New public generation requires `--task-manifest`. Supply `--target-id` when the task contains multiple compatible targets. Use the command's `--help` for timing, canvas, strategy, budget and cycle overrides. See [lateral action review](lateral-action-review.md) for `--subject-file` and phase selection. Managed revision uses the structured correction in the shared-budget reference. Legacy feedback-only revisions retain their original contract.

The skill always passes `--require-appearance` for new paid motion profiles. Inspect the PNG at native size before supplying these observations. If you cannot verify them, stop at `NEEDS_SOURCE_REVIEW`. Older CLI and Python clients may omit the switch and receive `SOURCE_APPEARANCE_MISSING` for an incomplete profile. Existing approvals remain unchanged.

The facade obtains `FAL_KEY` from the current Process environment, then from the Windows User environment. For a new target with its source observations ready, call `generate` using the shared task. If the key is missing during model selection, price discovery returns `KEY_SETUP_REQUIRED` with `FAL_KEY_MISSING` before a run is sealed. A run already sealed for a specific model can return the same state with a real `run_manifest`.

Preserve a returned manifest path only after observing it in the facade result. Direct the user to Windows **Edit environment variables for your account** to create or update the User variable named `FAL_KEY` and paste the value only into that protected field. After setup, use `resume` with a verified returned path or repeat `generate` for the same target when price discovery stopped before a run existed.

## Durable states and next action

The facade returns `state`, `run_manifest`, `artifact_paths`, `delivery_allowed`, `delivery_artifact_paths`, `artifact_set_sha256`, `consistency`, `spent_estimate_usd`, `next_action`, `retry_safe`, `block_reason`, and `defaults_notice` (plus `missing_fields` for `NEEDS_INPUT`). Managed results also carry authoritative `task_budget` and review eligibility from the live task. `artifact_paths` are inspection evidence; only `delivery_artifact_paths` after review/export are delivery candidates. Follow the state and `delivery_allowed` rather than inventing a command:

| State | Agent action |
|---|---|
| `NEEDS_INPUT` | Ask only the listed missing source/action/orientation fields. No run or cost exists. |
| `KEY_SETUP_REQUIRED` | After secure key setup, use `resume` with the returned manifest if present. If price discovery stopped before sealing it, repeat `generate` with the same task, target and inputs. |
| `PENDING` with recorded ID | Use `resume` on the same manifest. For that pending job, continuation uses the recorded ID through GET and never resubmits that job. After download, the authorized workflow may still create its required cleanup or bounded technical attempt within the same cap. |
| `SUBMISSION_STATUS_UNKNOWN` | Preserve manifest, marker and reservation. For a managed run, same-manifest resume may reconcile a late durable Node ID through the protected transport; it cannot submit anew. Without a recoverable ID it remains UNKNOWN. Never create a replacement or revise to bypass it; historical contracts stay unchanged. |
| `TECHNICAL_REJECTED` with a cycle diagnosis | Inspect the retained raw evidence. Use `revise` only with concrete visual/cycle feedback and only within the existing cap and attempt count. |
| `BLOCKED` / `COST_CAP_EXCEEDED` or `TASK_BUDGET_EXCEEDED` | Preserve the refusal and existing exposure. Resolve the actual missing context, corruption or budget issue; never assume every BLOCKED state is a price problem or create a new task/run to bypass it. |
| `READY_FOR_VISUAL_REVIEW` | Artifacts exist for inspection, but delivery/export is blocked. Inspect all frames and record an agent review. Existing v3 runs without a review are also gated. |
| `NEEDS_SOURCE_REVIEW` | Inspect the supplied PNG, then use the same generation parameters and task with the agent's subject file. This happens before pricing or creating a run. |
| `RAW_REVIEW_REQUIRED` | For continuity clips inspect the raw video, selected PNGs and every adjacent pair before cleanup. Record the observations with `review-raw`. A different selection from the same clip is available through `select-frames`. For an opaque sheet inspect its source PNG, original sheet and timed cell preview. [Reviewing adjacent frames](lateral-action-review.md#reviewing-adjacent-frames) |
| `RAW_APPROVED` | Use `resume` on this manifest to continue the authorized cleanup and assembly. Final visual review and alignment still apply. |
| `RAW_CLEANUP_NEEDED` | The background obscures a named observation. Use `resume` for the already authorized cleanup, then recheck the listed cells on the final decoded frames. |
| `RAW_REJECTED` | Cleanup is released if unsubmitted. Use the exact recorded defect and a concrete correction within the shared limit. Repeating the same raw defect closes that strategy. |
| `VISUAL_REJECTED` | A recorded visual check failed. Keep evidence; do not deliver as completed. `resume` stays offline and rejected. Correct/revise only within current authorization and attempt limits. |
| `READY_FOR_DELIVERY` | Artifact-bound agent review passed. `export` verifies files and review offline, then copies the reviewed artifacts. User/Unity acceptance is still separate. |

For an HTTP rejection during submission, look for the numeric `submit_http_status` in the operation's `job-state.json`. On historical records that lack the field, report only the status class supported by the evidence. A job with a submission marker and no recoverable request ID retains its reservation and stays closed to resubmission. Verify billing separately using a provider receipt.

The revisable cycle diagnoses are `CYCLE_UNRELIABLE_ZERO_MOTION`, `CYCLE_UNRELIABLE_TOO_SHORT`, and `CYCLE_UNRELIABLE_FLAT_SCORES`. A bounded `revise` preserves the finished attempt and changes the prompt using explicit feedback. Pending work and unknown submissions are never revision candidates. Do not describe `BLOCKED`, runtime failure, or tamper detection as a visual correction opportunity.

## Reviewing an opaque sheet

If background removal yields `CELL_CLIPPED` after an approved video, compare the cleaned alpha and RGB at the reported cell edge with the same coordinates in the sampled video. A partially transparent remnant of the gray background can reach the cell border and enlarge the camera projection bounds. Inspect both partitioning and source-scale projection before deciding on a repair. Record the affected cells and preserve the approved motion. A local matte correction requires the existing cleanup authorization and a check of all decoded frames, including preservation of opaque pixels.

For a new managed sheet, assembly pauses before a cleanup request when the primary PNG lacks usable transparency. Open `raw_review.raw_path` at native resolution and play `raw_review.preview_path`. Cells are numbered from 1 in reading order. Compare the body landmarks with the source across every cell. Follow the supports, impact or other requested action, direction, framing and any attachments. Play the last-to-first transition for a loop. A painted checkerboard is part of the primary image.

Submit the observations through the existing command:

```powershell
& $pythonExe -B scripts/generic_sprite_workflow.py review-raw --run-manifest $manifest --review-file $observations
```

Copy the current `raw_review.target_sha256`. Populate `checks` using the IDs returned by `inspect`; each finding has `status`, `frames` and `notes`. A `pass` covers all required checks and lets the authorized cleanup proceed on `resume`. A `reject` identifies at least one visible defect. For example, if the wolf's torso grows in cell 8, cite the comparable landmarks in cells 7, 8 and 1 under `stable_scale`. Rejection releases the unused cleanup reservation. The review belongs to that attempt and those sheet pixels.

Use `decision: needs_cleanup` when separating the background can reveal a specific obscured feature. Mark that check `obscured`, name the affected cells and give a concrete `cleanup_reason`. When only part of the inspected set is ambiguous, put the inspected cells in `frames` and the affected subset in `obscured_frames`. A limb hidden behind the torso remains hidden after exterior background removal. Record that limitation when it prevents a required finding. Before passing a cleaned or subsequently aligned delivery, fill `sheet_recheck` with the IDs from `sheet_followup`. For each confirmed ID include `status: pass`, `frames` covering the affected cells and a fresh `notes` observation on the decoded output. If a defect becomes visible, record the final rejection. Transparent sheets continue directly to their ordinary assembly and visual review.

Reopen the existing manifest when a primary is pending or its sheet is awaiting review. A change of prompt on the same target can be applied in a directed revision after a confirmed rejection. A defect found while assembling a cleaned sheet is recorded against that attempt as `technical_sheet:<code>`, with the diagnosis and source hash.

## Cost meaning

For managed runs, use `task_budget` from the shared ledger, including held cleanup reservations. `spent_estimate_usd` is the run's share of that estimate. The task cap governs which jobs the facade can submit. For a new Kling clip the transport archives the current authenticated fal account price for the selected endpoint in USD per second. It verifies that price evidence again before submission. Actual charges require invoice evidence. The remaining balance determines whether another attempt can fit.

## Visual review and delivery

`READY_FOR_VISUAL_REVIEW` means the expected paths and hashes for the sheet, frame PNGs, contact image, preview GIF and QA report passed technical verification. It is not a deliverable result yet. Inspect the actual source and output and record concrete findings for:

- character identity, silhouette, palette and clothing continuity;
- requested orientation and full-body framing;
- clipping, background transparency, halos or added objects;
- distinct phases and, for walking/running, opposite leg contacts and weight transfer;
- loop continuity or a natural one-shot start and finish, as applicable.

Cycle selection measures image repetition; it does not prove contact alternation, gait quality, identity preservation or artistic quality. A confirmed size/proportion drift, wrong orientation, clipping, broken action or broken loop fails review. Show such artifacts only as rejected diagnostic evidence, not as the completed animation with a disclaimer. Cosmetic findings may pass only when the requested animation and consistency remain intact. Label user acceptance and Unity UAT only after those events occur; agent review is separate.

### Record review, then export

For a policy-bearing scope, first complete the offline derivation in [body-alignment.md](body-alignment.md). Use its new artifact target for review and add the required `body_alignment` object to the standard report below. An unaligned new scope remains inspectable and rejectable, but cannot pass/export. A local derivative's zero additional reservation does not reset the original task's spending.

The agent performs review; do not turn it into another user permission gate. `inspect` supplies `artifact_set_sha256` and fresh `consistency` measurements without changing files or spending money. An area ratio above 1.25 or below 0.80 versus peer frames is a scrutiny signal, not proof of anatomical scale drift. Width/height alone cannot distinguish a jump, crouch or foreshortening from a resize. No flags also requires visual review. Compare at least two stable anatomical anchors in comparable views and the last-to-first transition.

Write an external UTF-8 JSON review file with this structure, filling every note from actual inspection and copying the exact target digest returned by `inspect`:

```json
{
  "artifact_set_sha256": "COPY_THE_VERIFIED_TARGET_DIGEST",
  "decision": "reject",
  "checks": {
    "identity": {"status": "pass", "notes": "Describe the observed identity continuity."},
    "scale": {"status": "fail", "notes": "Describe the observed size/proportion defect and affected frames."},
    "orientation": {"status": "pass", "notes": "Describe the observed direction in all frames."},
    "framing": {"status": "pass", "notes": "Describe full-body margins and any clipping."},
    "background": {"status": "pass", "notes": "Describe transparency and edge quality."},
    "motion": {"status": "pass", "notes": "Describe the actual action phases and contacts."},
    "loop": {"status": "fail", "notes": "Describe the last-to-first discontinuity; for one-shots inspect start/end."}
  },
  "scale_anchors": [
    {"name": "head", "notes": "Describe skull/muzzle dimensions in comparable poses."},
    {"name": "torso", "notes": "Describe torso mass and its relation to the limbs."}
  ],
  "flagged_frame_findings": [
    {"frame": 8, "notes": "Describe whether the flag is legitimate pose change or an actual defect."}
  ]
}
```

Use the actual flagged frame numbers; use an empty list when none. Names of anatomical anchors adapt to the character. A pass requires all seven checks to pass, at least two distinct named anchors, and a finding for every flagged frame. A reject requires at least one failed check. Notes are agent evidence, not a mathematical guarantee of anatomy. The CLI validates completeness and binds the review to the run, attempt and exact artifact hashes; changing/revising artifacts invalidates prior approval.

When a particular failed check concerns exclusively X position or alpha residue, use the optional strict `repairable_defects` contract in [task-budget-and-corrections.md](task-budget-and-corrections.md). Classification applies only to that check; retain every other failure. Do not classify a framing/background check that mixes repairable and nonrepairable defects, attest to facts contradicted by other findings, or edit a prior terminal rejection. A later validated reject can revoke a managed PASS; keep all receipts. A managed delivery also needs effective PASS with no unresolved inherited defects; artifact snapshots alone cannot override those live review gates.

```powershell
& $pythonExe -B scripts/generic_sprite_workflow.py review --run-manifest $runManifest --review-file $reviewFile
& $pythonExe -B scripts/generic_sprite_workflow.py export --run-manifest $runManifest --output-dir $deliveryDir
```

`review` and `export` are offline. A recorded reject returns `VISUAL_REJECTED` and exit code 2; the rejection was persisted. A confirmed rejection cannot become a pass on the same unchanged attempt: correct the assets in a new authorized revision. `export` requires `READY_FOR_DELIVERY`, verifies the review and files again, and rejects output conflicts. Do not bypass a rejection by copying or assembling a different set outside this gate. Corrective transformations also need a fresh artifact-bound review before final delivery.

## Managed regional video repair

Use `scripts/regional_video_workflow.py` through its Python API for the closed
`regional_video_inpaint_v1` / `vace81_24_720_v1` profile. `prepare` accepts the real
task, target, provenance, media and reviewed preflight documents, plus explicit
output root, prompts and FFmpeg path. It validates imported historical evidence,
canonical PNG padding, provider preparation, decoded 81-frame CFR video and
binary mask, RGB24 hashes, source ordinals and inverse geometry. The files in the
run are immutable snapshots; original historical evidence is rechecked live.

`quote` obtains the primary execution quote and cleanup planning quote before
`begin_attempt(max_attempts=1)` or the joint reservation. `record_gate` archives an
explicit `input_ready` report without sending anything; `run` requires its PASS
and both verified receipts. It stops at `REGIONAL_RAW_REVIEW_REQUIRED` after the
primary RAW and never grants an automatic artistic PASS. Use the same manifest
with `resume` after recording `raw_ready` for the exact RAW, probe, selection,
native grid and physical `result-transform.json` hash. The required RAW checks
are identity, anatomy, scale, material, orientation, framewise_motion, mask_scope,
exterior, crop_background and loop_selection. A hold/reject blocks cleanup.

The exact selected native ordinals form a 4-by-2 grid; cleanup runs on that grid.
Only then are eight RGBA cells split and transformed with one common NEAREST
factor derived from observed output width, followed by the declared background
crop. Subject pixels outside the crop block assembly. No union-alpha sizing,
retiming, automatic cycle search or per-pose scale adjustment occurs. Continue
with existing `align_manifest`, `record_visual_review` and `export_artifacts`.
Alignment fixes horizontal homologous BODY center while preserving natural Y.
A new artifact-bound visual review is required after alignment. Generic
`resume`/`revise` return `REGIONAL_DRIVER_REQUIRED` for the regional parent.

`inspect` is read-only. Durable Node ID recovery uses the same operation; a
marker without ID remains UNKNOWN. The bridge rechecks physical evidence before
the ledger marker, writes only the ledger during `before-submit`, and reconciles
Python mirrors after transport returns. Input reports and numeric checks do not
approve anatomy, occlusion, crop background or the output's artistic quality.
