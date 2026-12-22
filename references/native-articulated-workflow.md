# Native biped walk or planted attack with local articulation

Use for an explicit native/no-fal request for one isolated biped PNG, walk or planted attack, left or right, with authorization covering local motion construction. Permission limited to alpha cleanup or X-only centering does not cover articulation. The agent handles construction and review from PNG + action + direction + duration; do not ask the user for layers, a recipe, landmark coordinates, manifests or a prepared sheet. Keep an explicit fal request on fal. Attacks with stepping, flight or quadruped anatomy and other views are outside this profile.

This route combines observed native image-tool output, source art and local layer articulation. It is not an offline generative model or a one-command PNG animation detector. Preserving fal as an option does not authorize a service call. Use the built-in image tool for missing artwork; use no image API/CLI fallback without explicit authorization.

## Plan and prepare the art

Inspect the source at its actual size, alpha and full equipment extent. Follow [native-motion-review.md](native-motion-review.md). Identify persistent near/far limbs, visible scale landmarks, grip/prop relationships and occluded joints. Keep the original intact and work in an external task directory. Do not introduce a biped into the quadruped `native_sprite_workflow.py` profile.

Use eight poses: contact, down, passing, up, opposite contact, opposite down, opposite passing, opposite up. Validate opposite contacts and passing poses before filling intermediates. Repeated half-cycles, missing alternation or broken joints require correction. Do not infer action quality from a guide, a sine curve or a successful render.

For a planted attack use eight poses: ready, anticipation, load, strike, follow-through, recovery, recovery, settled. Both actual soles remain planted. Validate the raised/load and strike poses before filling the recovery. There is one strike; 8→1 is a comparison of settled state and initial scale, not an instruction to replay the attack. Retain one-shot playback. These labels do not prove a convincing attack: inspect the trajectory, joints, silhouette and timing.

For a heavy whole-body strike, those key poses must show a connected progression through leg loading, pelvis/torso response, shoulder, arm and fist or held weapon, followed by deceleration and recovery. Planted soles do not require a frozen torso or knees. Compare the requested motion and any supplied quality reference at the same timing; reject an isolated arm swing when it does not convey the requested body participation and weight. If the current layers cannot express that action, change the construction or choose another route within existing authorization before polishing edges or filling intermediates. A native-only request still excludes paid fallback. Fixed segment lengths and clean joints establish construction integrity, not the quality of the attack.

The profile supports a shared canvas of 16..2048 px per dimension and RGBA PNG inputs up to 4096 px per dimension / 8 million pixels. Preserve source anatomical scale when selecting the canvas; expand transparent margins or report a size limitation instead of silently shrinking individual frames. Timing is one interval of 20..1000 ms, in multiples of 10 ms, for all eight frames. Total duration is eight times that interval. Default to 100 ms / 0.8 s only when duration is unspecified. If the requested duration cannot be represented exactly, resolve that timing difference explicitly before promising exact duration.

When new art is needed, use native imagegen with the inspected source and a concrete pose/repair prompt. Ask for real alpha and preserve it when provided. Apply existing user authorization only to the operations it covers: extraction, matte cleanup, overlap repairs and articulation are distinct operations. Do not expand an edge-only permission to motion construction. Inspect the actual output before cutting; a key color must not erase similarly colored character pixels. Preserve raw outputs and rejected versions.

Before each image-tool call, record its exact prompt, source/reference file hashes and started status in the task's generation ledger. Once a result is observed, record its actual path/hash and observed result status. An unknown result remains pending; do not resubmit or fabricate a completed output. These are image-service observations, separate from local build attempts. The local build never submits a provider job or charges for generation.

Prepare fixed RGBA ownership layers with overlap at joints throughout their angular range. Keep blade/guard/grip rigid and attached to the hand; articulate shoulder and elbow when the observed action needs it. Inspect restored cloak connections and adjacent equipment for doubled fragments. Leg near/far identity follows attachment, not current horizontal position. For a projected ground walk, solve foot pitch/contact, ankle and knee coherently, then inspect the actual soles and transfer of support.

### Planning a walk from a single PNG

When the original supplies enough detail for local construction, separate the supporting and swinging legs, torso, head and secondary cloth. Document reconstructed hidden surfaces. Advance the planted foot opposite the intended travel of the character. Account for the change from heel to toe as the sole rolls. Test poses 1, 3, 5 and 7 first.

Use [native_walk_ik.py](../scripts/native_walk_ik.py) for a two-segment leg at scale 1. Supply the hip, knee, ankle and shoe landmark in a common rest pose. If the shoe was cut from a different part of the image, translate its landmark to the leg's ankle first. In swing, target the ankle itself. A target beyond the reach of the leg calls for adjusting the stride or pelvis height.

```python
from native_walk_ik import solve_leg

pose = solve_leg(hip, knee, ankle, hip_target=pelvis_attachment,
                 foot_point=sole_landmark, foot_target=ground_target,
                 pitch=shoe_angle_degrees, facing=orientation)
```

Use the returned hip, knee and ankle as layer targets and the thigh, shin and foot angles as rotations from the original art. Subtract each crop's top-left offset from its original pivot to obtain the layer origin. Verify contact against the **visible sole pixels** in the composed frames. A mathematically reachable point can be occluded. Inspect disconnected pixels near moving boundaries for parts assigned to two layers. When correcting one cut, compare the rendered pixels outside that region across all eight frames.

### Check the leg in three-quarter view

The hooded zombie test held the bottom of each supporting boot within one pixel of its floor. The user still saw crooked feet, twisted legs and an uneven walk. The near boot showed its underside throughout the step. Check these points before treating a clean silhouette or a steady floor line as evidence of a usable walk.

1. Find a view of each boot bearing weight. Trace the toe, heel, opening and ankle. A rotation in the image plane cannot hide a visible underside. When the original shows one raised sole, a matching planted toe and cuff from the same character can supply the other view. Document reconstructed leather, hidden heel and shadow. Preserve a separate near and far leg through the crossing.
2. Use the default side-view solve for motion parallel to the image. For a fixed oblique view with negligible vertical foreshortening, supply a single `stride_projection` in (0, 1] to `solve_leg`. Estimate the horizontal fraction of forward travel for this camera and record the assumption. Use full segment lengths in the walking plane. Projected segments can be shorter than their artwork. Anchor the thigh at the knee and the shin at the ankle when the belt and kneecap can cover the surplus. Inspect overlaps at peak bend. Avoid double projection of already shortened reference lengths.
3. Track the hip, kneecap, ankle, toe and heel in order across both steps and the loop seam. Compare `sole_pitch(heel, toe, facing=orientation)` with the same landmarks on a planted boot. Positive means toe up. Distinguish predicted points from visible marks. The toe stays ahead of the heel, the ankle follows the opening and the knee follows the line of travel. During loading check heel roll, flat stance, then toe release. Check horizontal movement of the active contact against intended travel as well as its height. Review both feet enlarged and the whole figure at game size.
4. Compare the revised keys with the previous cycle at identical timing and scale. For a timing study, evaluate intermediate joint poses along the same loop at constant total duration. Check the original keys again and inspect the new overlaps. Keep timing studies separate from the eight-frame profile and its approval process. Record the user's assessment of motion separately from the clarity of the artwork.

### Compare an oblique walk with a reference GIF

The second zombie test still fell short of the user's reference after the flat foot correction. For an articulated motion study with an existing GIF, preserve its bytes, decode its real frame delays and note which heel strikes first. Match that event by a whole-frame phase shift in the comparison only. Keep both panels at one scale, with a fixed crop and the original timing. Review the eight poses first. Compare a denser cycle separately, with the same duration and identical original keys.

Use [native_walk_kinematics.py](../scripts/native_walk_kinematics.py) when the sole needs to turn in depth. Work in forward, down and lateral coordinates. This example uses illustrative art units.

```python
from native_walk_kinematics import knee_in_space, sole_in_space, view

hip = (5, -95, 8)
foot = sole_in_space(18, 0, 12, yaw=-10, heel=-7, toe=24,
                     height=16, pitch=15, lift=0)
knee = knee_in_space(hip, foot["ankle"], 48, 40)
points = {name: view(p[:2], p[2], heading=45, elevation=4)
          for name, p in dict(hip=hip, knee=knee, **foot).items()}
```

- Move the flat-ankle origin along the ground at the intended speed. Keep foot yaw fixed under load. Roll from positive pitch on the heel through zero to negative pitch on the toe. Change yaw during swing. Render the shoe from the same pitch, yaw, dimensions and projected ankle. Check the visible cuff and sole on the decoded frames.
- If the foot turns out while the knee still faces straight ahead, try `knee_in_space(hip, foot["ankle"], 48, 40, swivel=-12)` for the example above. The optional angle rotates the knee around the hip-to-ankle axis while preserving both segment lengths. Negative angles open toward positive lateral, matching the yaw sign convention for a vertical leg. Author the amount from the kneecap and instep in each view. Foot yaw and knee swivel can differ. Preserve the original solve with the default zero.
- At toe-off and landing, match the incoming and outgoing ground velocities. During swing, a change of pitch through zero can create a kink if clearance always follows the lower of the two ends. Inspect the ankle path between keys, round that transition in the airborne interval, then verify the loaded contact and foot clearance independently. Also check that the exposed sole, cuff and heel remain readable in the rendered crossing at full speed and half speed. Recheck unchanged regions against the prior PNGs and the decoded GIFs.
- Check both the world contact and the projected sole. In the zombie study the loaded point stayed on its plane, yet the lowest visible row varied by 18 px over the cycle. A lower camera reduced that spread to 1 px, matching the reference for this view. Calibrate from the actual reference, without shifting individual frames or assuming a universal ground tolerance. Measure the trailing toe separately at both transfers. Label the crop or mark the pixels, and skip measurements when the toe is hidden.
- Inspect the shoulder counterturn, hip shift, knee bend and delayed cloth together. Compare contact, crossing, release and recovery, including the last-to-first transition. Record which landmarks are observed, inferred or hidden. Review the full silhouette and an enlarged lower-body loop. Test continuity between keys and recheck the end of each periodic curve.
- Keep this study separate from managed generation. The helper supplies geometry only. A custom surface renderer, a sixteen-pose preview or a different contact schedule does not qualify as an eight-frame recipe. Preserve the existing attempt budget, workflow gates and approved control. Record the user's quality threshold and any remaining difference before considering promotion. Passing geometry checks alone cannot establish visual parity.

### Increase stride and recover the trailing leg

For a short step, measure the distance travelled between two contacts of the same heel. Keep the cycle duration, crop and scale fixed for comparison. Separately record the projected leading toe at contact, the trailing boot clearance after release and the frame where the feet cross. A larger gap between boots can come from the rear foot staying behind too long. Inspect the next step and both sides of the loop.

Use [native_stride.py](../scripts/native_stride.py) together with `sole_in_space` and `knee_in_space`.

1. Plan the new ground speed and the turning pelvis together. Sample `descent_for_reach(hip, ankle, thigh=thigh, shin=shin, min_bend=angle)` along each leg. The result is the extra downward travel needed to retain that bend. Revise the hip path in advance of the reach and solve both legs again. Keep the torso rigid. Never stretch a shin or clip an individual frame to make a longer step fit.
2. Keep the supporting toe planted while the heel rises. At release and strike use `ankle_boundary` with the same sole geometry, lane, pitch, pitch rate and forward speed used on the ground. The ankle velocity includes rotation around the loaded edge. Match both horizontal components when fitting the swing, scaling derivatives to the time unit of the spline. Start and end free lift and yaw changes with zero slope.
3. Fold the knee as the trailing heel rises, let the knee lead and unfold the shin as the foot passes under the body. Use `airborne_origin` to recover the sole track from the ankle, pitch and yaw on each airborne sample. Check clearance through zero pitch. Check position and velocity on both sides of every boundary, including the wrap. Keep each boot's palette tied to its leg even when it crosses the lateral origin.
4. Inspect the visible ankle, knee plate and cuff in slow motion and in a moving full-speed walk. Compare the same instant separately from each version's maximum reach. Report any early extension, pause or excess turn that survives. In the zombie study, checking only the fifth pose hid differences in the preceding and final poses. A projected distance on an occluded boot is unknown.

### Ease the leg into heel strike

An ankle can match the ground velocity at contact and still brake abruptly in the preceding frames. In the zombie V6 study, one of the two requested pre-contact poses was already in stance. Measure the timestamp of each pose and each heel strike before reshaping the motion. Keep the comparison clock, scale and original key order fixed. Do not disguise early contact by holding a single frame.

Use [native_landing.py](../scripts/native_landing.py) when the heel needs a gradual stop. Pick a point in late swing where the knee still leads. Use `cubic_state` to read position, velocity and acceleration inside a Hermite segment. Convert all derivatives to one clock. Include forward travel in the ankle motion and use `heel_state` to include the effects of changing pitch and yaw. For each horizontal heel component, call `settle` from that state to the intended contact point in ground coordinates. The quintic ends at rest with zero acceleration. Reconstruct the ankle from the rolling shoe. Match pitch, yaw and clearance to their stance curves separately and solve the knee again.

Sample in ground coordinates through the entire last swing interval. Check for an early stop, a second acceleration, overshoot, scraping and a final velocity spike. A polynomial with arbitrary incoming derivatives can fail these checks. Inspect the frame before, at and after both contacts in a moving shot. With a changing forward speed, use the same integrated distance for both feet, the root, the camera and the verification. Recheck the outgoing boot and the time shared between supports. Record any loss of clearance or overlap as well as the improvement at the requested poses. Compare silhouettes separately from computed joint speeds.

### Check the handoff between feet and how the joints fit together

If each foot plants correctly but the walk still looks mechanical, inspect the transfer at ground level. Mark heel contact, shared support, release of the trailing toe, receiving knee flexion and the rise over the loaded leg. Include the loop boundary. Check in a fixed view at the original cadence before comparing dense samples. An eight-pose loop can skip a whole exchange. A moving camera can hide slipping.

Use [native_weight_transfer.py](../scripts/native_weight_transfer.py) for an alternating walk with a known interval of double support. Give each leg the time elapsed since its heel strike and the time until the opposite heel lands, measured from that strike. Use the same period and overlap for both. In the zombie V5 study the two authored step durations were 417 and 383 ms with 52 ms of shared support at each change. Determine timings for each new character from the gesture and reference. Load fractions are animation controls. Do not report them as measured forces.

```python
from native_weight_transfer import hip_sockets, knee_frame, support_share

near = support_share(t - near_hit, step=near_step, overlap=shared, period=cycle)
far = support_share(t - far_hit, step=cycle-near_step, overlap=shared, period=cycle)
hip_a, hip_b = hip_sockets(center, width=width, yaw=yaw, drop=drop)
axis, bend, half_cos = knee_frame(hip, knee, ankle)
```

Anchor both leg solves to a single turning pelvis and check the distance between its sockets in 3D. Check complementary loads, ground contact under each nonzero share, and the world position of the loaded heel or toe over the *whole* stance. During double support the two feet have independent contact constraints. Test the timing of the pelvis and sternum against the actual knee bend on both legs. Track acceleration peaks and inspect the nearby frames. Preserve torso rigidity, the face and sole detail.

Inspect the isolated upper and lower legs before compositing. A shared metal rim on both pieces can show up twice when the knee bends. Give each visible plate a single owner, continue the underlying material into the socket, and orient the plate from the moving bones with a fixed local offset. Check actual rendered overlap under the thigh, knee, cuff and cloth in all poses, including the far leg. Inspect the shoulders and elbows during the opposite turn. Compare enlarged crops and real-time silhouettes with earlier work and the archived reference. Keep the artist's assessment separate from numerical checks.

### Check chest rigidity and the transfer of weight

When the torso looks like rippling paper, register copies of the decoded frames to a visible sternum landmark. Compare the lower sternum, both rib margins, shoulder sockets and belt through both supports. Check the original framing separately for the actual transfer of weight. In the zombie V3.4 study the lower sternum shifted about 20 px horizontally relative to the upper chest, compared with about 2 px in its archived reference. Mixing the pelvis turn into the middle of the ribs changed the two diagonals even with a stable face, connected silhouette and planted soles. These estimates describe that study only.

Use [native_rigid_torso.py](../scripts/native_rigid_torso.py) with a fixed rest surface in camera coordinates. Transform the sternum, ribs and both shoulder sockets with a single pose. Articulate the belt below the ribs, keep the collar transition on the cloth, and let only the loose parts lag. A change in apparent width during a turn can be valid. Keep depth for the rigid check.

```python
from native_rigid_torso import RigidTorso, check_rigid_landmarks

pose = RigidTorso(rest_pivot, chest_center, yaw=yaw, pitch=pitch, roll=roll)
xyz = pose.transform(rest_surface_xyz)
# Sample corresponding anchors again after any textile blending or layer mapping.
check_rigid_landmarks(rest_landmarks, rendered_landmarks_xyz)
```

Choose anchors across both sides and heights, including diagonals. Sample between keys and across the loop boundary. Check that the torso loads after heel contact and rises as the support leg passes underneath. Compare the weight shift, arm swing, head and cloak at the intended cadence, then inspect a chest close-up for seams or sliding texture. Preserve earlier leg and facial controls when testing the change. Record any inferred depth and observed differences from the reference. A geometry result or a high frame rate alone cannot certify realism or user acceptance.

### Correct a head or neck without changing the walk

If a user sees an unstable face, check a close-up with the head moving and a second view registered to the skull. Inspect the hood opening, jaw, collar overlap and shoulder movement. In the zombie V3.1 test, an independent jaw curve and a deformation across the face changed its proportions during the step. Preserve the source expression unless the motion calls for a change. For a translation-only correction, carry the skull, teeth and inner hood together at integer coordinates. Let the collar transition continuously into the moving shoulders. Inspect the result for stiffness at game scale.

Use [native_pose_stability.py](../scripts/native_pose_stability.py) on matching frames. Define a half-open correction rectangle containing the old and new silhouettes and the cloth transition before comparing. Use `check_local_change(before, after, box)` on RGBA PNGs and independently on decoded GIF frames. Reuse the prior palette if requantization changes unaffected pixels. For an unobstructed patch moved by integer translation, `check_translated_patch(reference, frame, source_box, (dx, dy))` checks every channel. Match alpha conventions first. For GIFs, use a decoded reference from the same palette. For intended rotation, expression changes or occlusion, inspect registered landmarks and visible contours instead. Keep all previous foot, torso and timing controls.

For a collar or another patch that should keep facing the camera, check the actual renderer triangles with `check_front_patch(source_xy, projected_xy)`. Use corresponding vertex order and matching axes. Test the sampled poses and the path between them, including the wrap. In the V3.2 zombie walk, three elements of the collar folded at pose 9 of 16 even though the face patch was stable and the silhouette stayed connected. A broader transition across both axes removed the fold. Keep this check local to the intended front surface. A true 3D surface turning away from the camera may legitimately reverse its projection.

## Recipe and source geometry

The agent writes a `native_articulated_layers_v1` recipe. All referenced files are bounded relative paths beneath the recipe directory, without `..`, symlinks or junctions, with exact SHA-256 values. Preserve the observed source and native input bytes. Do not relabel local composites as raw tool output.

Recipe fields:

- `schema`, `canvas: [width,height]`, `frame_ms`, `action: walk|attack`, `orientation: left|right`. Walk loops; attack is one-shot. The request is immutable within a run.
- `source: {path,sha256}`; `native_inputs`: 1..8 `{path,sha256,provenance}` records describing the actual observed input and local derivation.
- `assets`: 1..32 named `{path,sha256}` RGBA layers, total at most 64 million asset pixels.
- `frames`: eight ordered `{frame,layers}` records. Each layer is `{id,asset,origin:[x,y],target:[x,y],angle,scale}`. Angles are degrees. Positive rotation follows screen coordinates; origin maps to target. Alpha composition follows array order. Use the same unique instance ids, asset mapping and scale for every frame; targets, angles and draw order may vary. Scale must be finite, 0.1..4. Transformed alpha bounds must fit the shared canvas. The renderer does not automatically solve joints, identify anatomy or resize art.

A supplemental joint patch may declare `role: joint_overlap` and boolean `visible`. This role must remain fixed across all frames and its asset must be nonempty. Only this supplemental role may be hidden; body, limb and equipment layers remain present. Keep at least one primary layer. Use this for overlap pixels that would double the source alpha in a neutral pose, never to relabel a limb as optional. Inspect the patch contents, local alpha and all joint angles. Near-opaque source pixels need not have alpha 255; verify that selection actually contains the intended artwork. Missing artwork requires a real repair, not an empty patch or a falsely recorded success.

When only source pixels are used, `native_inputs` records the actual source file and describes source-only local construction. Never label a local composite as raw generated art or fabricate an image-service observation. A build is local and records `generation_claimed: false`.

Source geometry JSON contains `source_sha256`, two unique `anchors` (`name`, two visible `points`, specific `notes`), visible `body_anchor`, source-canvas `pivot`, nonnegative `uncertainty_pixels`, `held_items` (`id`, `notes`; empty only for an unarmed source), and `notes`. Points use top-left pixels. Landmark lengths must be at least 4 px and rounded pixels have alpha >=16. A pivot is an export coordinate, may be transparent and must be within its own canvas. Hidden joints are not visible landmarks.

## Build, inspect and recover

Run from this skill with the resolved Python/Pillow runtime and `-B`. The agent supplies the internal file arguments:

Resolve the real shared task through [task-budget-and-corrections.md](task-budget-and-corrections.md) before a new public build. It must cover `native_motion_construction` and the actual original source, action, orientation and requirements. `--task-manifest` is required; omit `--target-id` only when exactly one target is compatible. The ledger preserves costs, attempts and reviews across folders; do not create another task or use private `_build` to evade a limit. Historical scopes retain their stored contract.

```text
python -B scripts/native_articulated_workflow.py build --recipe <recipe.json> --source-geometry <source-geometry.json> --workspace-root <external-runs-directory> --task-manifest <actual-task.json> --target-id <actual-target-id> --max-attempts 2
python -B scripts/native_articulated_workflow.py inspect --run-manifest <returned-run-manifest>
```

Build snapshots declared inputs and writes eight exact RGBA frames, a horizontal sheet, GIF, contact sheet, source reference and geometry, component/QA/provenance data and a render report. New scopes seal `body_x_preserve_y_v1`, preserve all recipe Y coordinates and return `READY_FOR_VISUAL_REVIEW`, delivery false. The build's `generation_claimed: false` means this local invocation did not generate images through a service; native input provenance remains recorded separately. It is not a claim that the project used no native generator.

`ASSEMBLING` after interruption uses `resume --run-manifest <path>` to finish from its existing snapshot without regeneration. `TECHNICAL_REJECTED` and `INTEGRITY_REJECTED` are failed states, not export permissions. Preserve the returned run and evidence. Source, action, direction, duration and canvas are immutable within a run.

## Artifact-bound review

Inspect source, all eight frames, sheet, GIF, and light/dark edges at a common source-pixel scale. Compare identity, two stable anatomical dimensions, direction/view, margins, alpha, body-part ownership, opposite phases and every cyclic transition. Use requested and slower playback. Record observations as an agent review of frames/sequence/playback; do not claim human continuous observation or engine validation that did not occur.

The JSON report uses the current `artifact_set_sha256` from `inspect`, `decision: pass|reject`, and exactly seven `checks`: identity, scale, orientation, framing, background, motion, loop. Each check has `status: pass|fail` and specific `notes` of 10..4000 characters. Any confirmed failed check requires rejection. A pass additionally contains:

- Two distinct `scale_anchors` with `name` and observed `notes`, plus `flagged_frame_findings` (`frame`, `notes`) for every flagged frame; use `[]` when none are flagged.
- `geometry`: one output-canvas `pivot`, `first_support_limb: near|far`, eight ordered `frames` with `frame`, the two source-named `anchors` with current points/notes, visible `body_anchor`, `notes`, and `supports`. Supports is exactly `{near:{role,point},far:{role,point}}`. Both roles are `contact` at 1/5. First limb is `stance` at 2..4 and `swing` at 6..8; the other reverses. Swing point is null; contact/stance points are actual visible sole pixels. Their Y spread is at most 4 px per projected lane. Different lanes may differ in Y. This validates annotations, not physical weight-bearing.
- Anchor length deviation is bounded by max(4 source pixels, 20% of source length). Visible disproportion still fails inside that tolerance. Never move endpoints, equate silhouette heights or relax tolerances to force a pass. No art is rescaled during review.
- `components`: eight `{frame,image_pixel_sha256,component_decisions}` records from actual component reports. Explicitly preserve/remove every secondary component. A removal that changes pixels requires correction and rebuilding before approval.
- `motion.frames`: eight records with `frame`, `phase` (the eight phases above), specific `notes` and `equipment`. Each equipment record has a source-held-item `id`, `attachment: visible|occluded`, `rigidity: pass|fail`, and specific `notes`. Include every item exactly once. Explain occlusion without invented grip coordinates.
- `motion.transitions`: all eight ordered `{from,to,status,notes,equipment}` records, including 8→1. Each equipment record has `id,status,notes`. Describe support transfer and arm/prop continuity, including 4→5 and 7→8→1→2. Every status must pass for approval.
- `motion.playback`: requested interval then a strictly slower interval, each with `frame_ms,status,method,notes`. Method is `agent_frame_and_playback_review` or `human_continuous_review`, as actually performed. Describe rhythm/support/prop findings; presence of these fields alone is not proof of quality.

For `action: attack`, the same seven checks, two visible anatomical anchors, component decisions, equipment evidence and two playback reviews remain mandatory. Use these action-specific fields instead of walk evidence:

- `geometry.first_support_limb` is not required. Both near/far supports have `role: stance` and visible sole points in every frame. Each support's X and Y spread must be at most 4 px; a stepping attack needs another profile.
- `motion.frames` phases are exactly `ready`, `anticipation`, `load`, `strike`, `follow_through`, `recovery`, `recovery`, `settled`. Explain the single strike and subsequent return; do not insert a second strike to fill eight frames.
- Keep all eight ordered transition records. Describe 8→1 as settled-to-ready continuity and scale comparison; the exported GIF has no loop extension. The `loop` check covers this one-shot/settled behavior.
- Attack GIFs use a shared palette and binary transparency at alpha 128; PNG alpha stays intact. Inspect the decoded GIF on black, gray and white because thin features may need a separately traced correction. Existing walk GIF encoding is unchanged so prior manifests remain verifiable.

Validator tolerances are rejection bounds, not artistic acceptance thresholds. Retain stricter task-specific anatomical tolerances and distinguish visible landmarks from construction pivots. Occluded endpoints cannot be invented to satisfy review.

```text
python -B scripts/native_articulated_workflow.py review --run-manifest <path> --review-file <actual-review.json>
```

Reject needs the target and seven checks with at least one failure; extended pass evidence is not required. Incomplete pass evidence leaves the candidate unapproved. A rejected attempt cannot be reapproved; use corrected pixels and a new attempt. No numerical helper automatically grants artistic approval.

## Correction and verified delivery

```text
python -B scripts/native_articulated_workflow.py revise --run-manifest <path> --recipe <corrected-recipe.json> --feedback "Observed defect and actual correction." --correction-file <actual-correction.json>
python -B scripts/native_articulated_workflow.py export --run-manifest <path> --destination <external-final-directory>
python -B scripts/native_articulated_workflow.py recover-exports --run-manifest <path>
```

Revise snapshots the new recipe, atomically withdraws prior approval and starts the new local attempt before rendering. Exact previously rejected frame pixels are refused even when PNG encoding changes. Prior versions and registered export images remain evidence; owned approval receipts are revoked. Local correction does not itself authorize or submit another image-service call.

Managed revisions use the exact `defect`, `plan`, `evidence` correction contract from the shared-task reference. The build seals `--max-attempts` (default2, maximum3) for the shared strategy; another folder, prompt or recipe does not renew it. The returned `task_budget` retains earlier task exposure without a new provider reservation for local rendering. External image-tool costs remain separately unverified. Canonical native review receipts must reconcile with the live ledger; later validated rejection revokes eligibility for this attempt and its dependent child. `inspect` diagnoses without writing a review.

For new-policy scopes, complete native review pass returns `READY_FOR_ALIGNMENT`, delivery false. Follow [body-alignment.md](body-alignment.md) to create a separate X-only v3 child; retain the native parent's strict anatomy/support/components/equipment/transitions evidence and its live workspace. The child requires its own full/body review before v3 export. Never translate native recipe outputs in place or bypass native review with a generic pass.

The native direct export commands above apply only to historical policy-absent scopes. They require `READY_FOR_DELIVERY`, use verified source-run buffers, check destination conflicts and write approval receipts last. Historical delivery contains source/output canvas and pivots, normalized output pivot and scale1; use the same pixels-per-unit when comparing the source. New X-only derivatives preserve scale1 and document the common output canvas in their proof; engine import still requires verification. User acceptance and Unity validation remain pending until separately performed.

`qa.json` retains the immutable build-time diagnostics and unreviewed state. The final artistic decision and delivery permission are recorded in `visual-review.json` and `delivery.json`; do not rewrite build evidence to pretend it was already approved.

Registered exports are checked for changed artifacts/receipts. Recovery handles interrupted writes and revocations; conflicting foreign files are reported and preserved, with delivery blocked as appropriate. Do not delete or overwrite them to silence a conflict. Unregistered copies outside known destinations cannot be discovered or remotely revoked. This profile has no `adopt-export` command.

Deliver only the verified export and its concrete review findings. One accepted character/action proves viability for that case, not a general reliability percentage or that fal can be discarded. Keep the fal route available.

## Estudio previo sin intentos ni exportación

Antes de gastar un intento en una pose con cruces delicados, ejecutá `scripts/native_articulated_workflow.py preview --recipe RECETA --destination NUEVA --event-frame 4`. El evento es opcional y se numera desde 1. Conservá el SHA de la receta, la lámina sobre fondo medio, las poses y el archivo de observaciones. Anotá el primer cuadro problemático de cada cruce, apoyo y objeto. Al construir con la misma receta compará las celdas y revisá el movimiento completo por separado. Este estudio local no autoriza entregas.

Para equipo fino y paleta limitada usá `scripts/sprite_previews.py POSE01.png POSE02.png --out NUEVA --frame-ms 125 --size 64 64 --color-region 18 20 22 24`. Pasá la secuencia completa en orden. Agregá --loop únicamente para ciclos. Compará los dos APNG pequeños por área y vecino más cercano, con atención a líneas diagonales y alfa gradual. La región en coordenadas nativas excluye el borde derecho e inferior. Compará el error RGB medio local y global para median_cut y max_coverage tras decodificar. Si la región está vacía se omite su medida. Inspeccioná ambas opciones cuando mejorar el detalle penalice la piel o la tela. Los originales y el valor predeterminado quedan intactos.

La cadencia del juego sigue expresada en frame_ms. Para un GIF diagnóstico, `sprite_previews.gif_delays` redondea límites acumulados a 10 ms con empate hacia abajo y guarda gif_delays_ms. Ocho cuadros de 125 ms alternan 120 y 130 ms durante un segundo. El cuarto empieza a 375 ms en juego y 370 ms en el GIF. Conservá los tiempos de juego para los eventos. Los contratos históricos de entrega siguen usando sus propias restricciones.
