# Reusable humanoid walk in 3D

For the fitted character, its rest mesh, texture charts and automated comparisons, see [3D model V2](humanoid-model-v2.md). Apply fit corrections in rest space and retain the walk matrices. Before reusing a changed model, verify the support vertices, both feet and the full turn.

For the action library, one-shot Blender actions, health events or sprite sheets see [Local 3D actions](humanoid-actions.md). The cyclic solver below is specific to walking.

Use this local tool for a **plantigrade biped walking on level ground** when the user requests an articulated 3D walk. The supplied cycle starts at left heel contact. Preserve approved clips, models and archives as controls. Use a separate directory. Write a new action for motion edits. Retain the exact existing action for material edits. Keep provider, Unity and existing sprite workflows unchanged.

## Start with a body profile

From the skill root, use Python with NumPy and a local Blender installation. Blender 4.5.18 was tested. The two commands take fresh output paths.

```powershell
$sample = 'assets/examples/humanoid-3d'
python scripts/humanoid_3d.py "$sample/paso_base.npz" "$sample/compacto.json" compact-walk.npz
blender --background --factory-startup --python-exit-code 2 --python scripts/humanoid_blender.py -- compact-walk.npz compact-walk.blend
python scripts/test_humanoid_3d.py -v
```

The CLI creates an editable, unskinned armature in a new file. The rest pose has the arms down. The action is keyed cyclically and includes a closure key outside the playback range. The script reopens the file and checks every joint origin against the requested motion. For another humanoid, copy [a profile](../assets/examples/humanoid-3d/compacto.json), measure that character, and set the profile values before binding the skin. The [warrior](../assets/examples/humanoid-3d/guerrero.json) retains the arm style of the source walk. The [tall example](../assets/examples/humanoid-3d/alto.json) mirrors the arm style and swaps the dominant load.

All distances are in centimetres. The anatomical basis uses +X toward the subject's left, −Y forward, +Z up. Use right-handed rotation matrices and homogeneous column vectors. Each sample contains a 4 × 4 transform per anatomical frame. Keep object scale at one. Convert the DCC's bone axes and units once in the adapter.

| Profile entry | How to measure or choose it |
| --- | --- |
| `thigh`, `shin`, `hip` | Hip to knee, knee to ankle, and half the distance between the hip joints |
| `ankle`, `heel`, `ball`, `toe` | Ankle height above sole, distance back to heel, distance forward to ball, distance from ball to toe tip |
| `sacrum`, `waist`, `chest` | Vertical offsets from pelvis to lumbar, lumbar to chest and chest to neck base |
| `neck_forward`, `head_forward`, `neck` | Forward offset of neck base from chest, forward offset of skull from neck, and vertical offset to skull |
| `sternum`, `shoulder_height`, `clavicle` | Half-width at inner clavicle, height from chest origin, and clavicle length |
| `arm`, `forearm` | Shoulder to elbow and elbow to wrist |
| `arms` | `symmetric` averages opposite arm tracks after mirroring and shifting by half a period. `source` preserves their handedness. `mirror` swaps sides |
| `left_load`, `right_load` | Relative equipment resistance from 0 to 2. Tune from the hand and prop arcs. These artistic gains have no mass units |
| `left_clearance`, `right_clearance` | Maximum extra shoulder abduction in degrees near hip gear. Start at zero, then inspect intersections |
| `transfer`, `recovery`, `stabilization` | Weight shift and swing gains from 0 to 2, and head compensation from 0 to 1 |
| `knee_min`, `knee_max`, `elbow_min`, `elbow_max` | Flexion range in degrees, with the elbow range applied to the hinge before carrying angle and forearm twist |
| `front_reach` | Optional gain from 0 to 1.25 for forward heel placement, with zero preserving previous walks |
| `coordination` | Defaults to `auto` for new walks. Use `preserve` only to replay an existing control without changing its movement |

The [V3.1 example](../assets/examples/humanoid-3d/guerrero-v31.json) sets `front_reach` to 1. Heel strike moves forward by 6.8% of leg length. The foot rolls around the heel and the swing descends into the contact. The projection of the supporting foot moves forward throughout stance, so the trailing leg also extends less far behind the pelvis. Stride distance and cadence stay unchanged. Near touchdown, the solver smooths knee flexion and adjusts pelvis height within the available leg reach. Check both sides before using a new profile. A foot that brakes late or a knee that snaps at contact requires another pass.

When comparing different heads, finish one model's renders before switching GL contexts. Test the resulting sheets against fresh renders with one active mesh. Compare geometry, skin weights and pigments outside the face, then render both heads on the same motion to check the rest of the pose.

## Appearance changes on an existing walk

Use the original PNG to measure the bone ramp, distribution of bright patches and shadows under the hood. Compare the original angle, opposite profile, front and both contacts at sprite size before publishing. A brightness difference on a shared crop includes shape and occlusion differences. Record the crop and the threshold and keep visual approval separate.

Anchor pixel clusters to UVs or rest positions. Use distinct material slots on the skull and jaw so other bones using the same source material are unaffected. Bake details from local surface relief and paint the hood shadow into the chosen lighting setup. Check other angles for banding, disappearing teeth and shading that sticks to the camera. Preserve the original materials elsewhere and use a depth pass to handle occluders.

For unchanged movement, reopen both scenes and run `check_motion(control, candidate)` from [humanoid_material_check.py](../scripts/humanoid_material_check.py) on the same bone order, including subframes and the seam. Run `check_material_frame(before, after, visible)` on each decoded lossless RGBA pair with an independent boolean visibility mask from the material ID pass. Expect zero outside changes, identical alpha and at least one changed pixel over the visible angles. A hidden face can yield an unchanged frame. Test the checks with `python scripts/test_humanoid_material_check.py -v`.

## Reshaping a face on a locked walk

For requested geometry edits, preserve the original rig, bind transforms, timing and all surfaces outside the specified parts. Compare the orbit rim at the nose and temple, both dental arches, the contour under the chin and the hinge in the same orthographic pose. Verify the opposing profiles before rendering the whole action. Use secondary guides to check depth. A reference overlay must preserve the original framing without stretching individual features.

A new silhouette can expose parts of the collar, hood or background. Re-render those surfaces using the edited mesh and the same lighting. Inspect the union of the original and updated depth-tested regions, including areas vacated by the earlier mesh. Compare lossless decoded frames with `check_geometry_frame(before, after, old_visible, new_visible)` in [humanoid_material_check.py](../scripts/humanoid_material_check.py). Both masks must come independently from geometry. Pass `outline=True` only for an actual one-pixel stroke. Report alpha differences and verify that the exterior remains unchanged. Keep the material-only test for paint changes. A reduction in brightness error or an increase in dark-mask overlap measures one aspect of one view. Keep artistic approval separate.

## Movement and retargeting

The [sample driver](../assets/examples/humanoid-3d/paso_base.npz) derives from the approved 62-frame natural walk, based on the local Quaternius Animated Human walk ([original license](../assets/examples/humanoid-3d/License.txt)). The driver stores 17 global tracks defined in `INPUT`, `source` as a JSON body, `stride` in cm per cycle and `fps`. It has no drawings or service credentials. New drivers must share the same in-place phase convention, heel/ball/toe pivots, flat floor, and alternating contacts half a cycle apart. Use an even number of samples without duplicating the first frame. Align a different motion to this contact schedule before use.

The solver retargets foot pivots to the new sole, blends support during double contact and caps pelvis height by reachable leg length. An analytical two-link solve aligns both knee axes. The chest stays rigid. The shoulder girdle, forearm rotation and head use a periodic spring response. Estimated support and damping are animation controls. No force plate data, measured muscle forces or dynamic collision avoidance are assumed. Apply the root advance once, along −Y, at `stride * fps / frame_count` cm/s. Keep the camera and body scale constant for visual comparisons.

The generated archive contains 33 world tracks, the target profile, stride, fps, a left support fraction, and left/right knee and elbow hinge angles. Each side includes guides for knee orientation, patella, radius, scapula, heel and toe tip. They can drive diagnostics or a custom secondary rig.

For an existing model, map the semantic names to its real deform bones and supply rest matrices in the anatomical frame. The helper `skinning(world, rest, mapping)` produces global skin matrices. For each accessory, preserve its animated parent-relative transform. A rigid sword grip must follow the hand and a strapped shield must follow its forearm. An existing rig with custom axes, constraints, extra bones or unusual pivots needs its own adapter. Use `humanoid_blender.bake(rig, name, tracks)` on a **copy** of a unit-scale, unconstrained deform armature. Supply one global skin matrix per bone and sample. The caller sets fps, playback range and saves the copy. Keep equipment and secondary-motion rules outside the shared solver.

## Automatic weight transfer and shoulders

Run the regular walk command once. New level walks use [the coordination solver](../scripts/humanoid_balance.py) by default. The two existing Guerrero profiles explicitly retain their previous motion. For a new character start with an unlocked profile. For a requested movement revision, use a separate copy with `coordination` set to `auto`. Never run this pass over a paint edit, a locked action, an attack, a fall or a previously coordinated output.

```powershell
python -B scripts/humanoid_actions.py walk ogre-walk.npz --profile assets/examples/humanoid-3d/ogro.json
python -B scripts/test_humanoid_balance.py -v
```

The [ogre profile](../assets/examples/humanoid-3d/ogro.json) selects its original fitted V1 control automatically. The output contains the V1.2 motion with 28 skin transforms and the original bind pose. It reproduces V1.1 weight transfer and applies the cervical adjustment once. For a similar fitted character, give `walk_control` relative to its profile and map each accessory to its anatomical parent in `attachments`. Use a local in-place walking control with the same anatomy, contact schedule, bind, bone order, events and travel as the fitted character. Keep the editable mesh, textures and renderer in the character's delivery. The reference armature alone cannot render the character. For a new body without a fitted control the same command uses the base driver. Do not assume it carries an ogre's proportions or gear.

The solver estimates a lateral path from stance width, leg length, timing and the two support intervals. It settles the pelvis as the front foot accepts weight, limits lift by ankle reach, solves both knees and adjusts torso roll and rotation. Each clavicle moves relative to the rigid chest. The arm, elbow and wrist respond with load-dependent delay. This is a kinematic estimate for art direction. The shared solver has no mesh collision data.

1. Read the printed and embedded `walk_review`. Frame numbers start at 1. Compare the pelvis crossing of its mean lateral position against the end of each double support. This reference retains the offset from unequal loads. Compare shoulder jerk (root mean square of the third position difference in m/s³, wrapped at the loop) **and** forward travel. Look for a late crossing, increased jerk or a shoulder that has stopped swinging. The report flags these for review. Measurements alone cannot establish naturalness.
2. Inspect both left and right contacts, weight acceptance, passing and release, and the seam at normal and half speed. In a straight-on view mark the two shoulder sockets, hip sockets and pelvis centre. Check the shoulder on the stance side settles relative to the rising hip. Inspect the head and equipment at game size. On the fitted ogre compare frames 5, 17, 36 and 48 with V1. These numbers belong to this control only.
3. If a check fails, correct the profile, contacts or fitted clearance on the unmodified source and repeat before presenting the result. Check the evaluated mesh, including half frames, against the floor and the ipsilateral arm and leg. Preserve foot transforms, joint lengths, accessory attachment, travel, cadence and original control. Report unresolved limits separately from the user's visual approval.

## Head stabilization

The regular walk path checks lateral head travel after solving the pelvis and thorax. No extra prompt or switch is required. `walk_review.headBalance` compares the head joint immediately before and after this pass. Read `beforeCm`, `afterCm`, `pelvisCm`, `maxCorrectionDeg`, `maxVerticalChangeCm` and `neckLengthErrorCm`. These are anatomical measurements in the model's coordinates. A view in pixels depends on the camera.

The solver isolates the once-per-stride component shared with the pelvis. It reduces excessive side travel through a bounded neck rotation and a small delayed response, preserving the mean viewing direction, nod and rigid neck length. The correction is limited to 10° for this animation model. This is an artistic limit. A quiet head, unrelated lateral gesture or zero `stabilization` gain skips this pass. `coordination: preserve` retains the existing control. Use the original driver once per new version.

For a head-only revision, hold the existing transfer and shoulder controls fixed. Verify the body matrices, foot contacts, timing and travel against the preceding clip. Preserve the local motion of head attachments. Check a fixed close-up, the front view and the game camera at the two lateral extremes, the rebound and the last-to-first transition. Look for a fixed gaze, broken neck, excessive counter-rotation or new jitter. Confirm that the rest of the image is unchanged outside the projected head, beard and neck bounds. When reusing colour buffers, first verify the unchanged mesh, shader, camera, scale, timing and body motion. Redraw everything uncovered by the head using the actual 3D scene.

On the fitted ogre, V1.1 had 20.06 cm peak-to-peak head displacement against 23.10 cm pelvis travel. V1.2 yielded 12.24 cm head displacement with the same pelvis track. Review frames 15 and 47 of V1.1 alongside the entire V1.2 cycle. These values are specific to this model. Run `python -B scripts/test_humanoid_balance.py -v` to check multiple body shapes, cadence, phase, attachments and the protected controls.

## Broad humanoids with heavy bracers

The [ogre walk V1](../assets/examples/humanoid-3d/ogro-marcha-v1.npz) is a local movement control. It contains the adjusted anatomical tracks and the 28 deformation tracks for the fitted ogre, with no mesh or texture. Use it with `humanoid_blender.py` for a reference armature. For the matching model, use `skin` in `order` with the supplied bind matrices. The source drawing, fitted model and editable calibration remain in the ogre delivery. This trial used 62 samples at 50 Hz, with heel contacts at ticks 0 and 31. Preserve the clip's own clock.

1. Fit the stance to the boot and hip widths. Move heel, ball and tip consistently and solve both knees again after adjusting the pelvis.
2. Check both passages of each hand past the hip. Inspect the bracer and fingers against the thigh and calf on the evaluated mesh, including half frames. The ogre needed more clearance near samples 16 and 48, counted from zero. Rotate the chain at the shoulder while preserving elbow flexion and segment lengths. Fit the clearance curve separately for a new body.
3. A single view leaves occluded surfaces undefined. Map visible features from the original onto real volumes. Use a second UV chart at grazing angles or where the forearm used to cover the thigh. Inspect separated limbs, the lower edge of the garment and the face during a full cycle. Identify inferred surfaces when presenting the result.
4. Check the provenance of archived comparisons. A pose guide has no inherent playback rate. Identify any imposed cadence, preserve the untouched strip, and show a separate local fallback clip at its own rate. Compare equal pose counts as well as the full walk before attributing differences to movement.

## Review

1. Inspect opposite contacts, passing poses and trailing heel recovery in front, profile and game camera. Inspect the hood, jaw, shoulder joints, knee armour, and grip at native size.
2. Check the animated mesh after reopening the Blender file. Test segment lengths, hinge axes, heel braking, sole contact and closure across two cycles including subframes. Test the guard, blade and shield against hip gear as well as limbs. Compare positions and prop trajectories at the same cadence and record affected frames.
3. Keep real-time and phase-matched playback separate. Preserve the original archived GIF duration and hashes. Check each camera and the decoded outputs. A passing technical test cannot establish the user's visual preference.
4. Refit and inspect each new skin. This template covers a level walk. Digitigrade legs, quadrupeds, uneven terrain and additional actions need their own contact and joint rules.

## Rigid weapons in a 3D attack

Read the PNG and inspect the actual mesh, its local coordinates and its parent joint. The pose of a sword or tool on the walk describes the carry. For the attack choose its active surface explicitly. A sword cut uses one sharpened edge, a thrust uses the tip, a hammer uses its striking face and a passive shield stays on its attachment. Ambiguous or missing equipment stays unidentified until the model or creator resolves its purpose. Never classify a weapon from the silhouette or filename alone.

Use [the sample profile](../assets/examples/humanoid-3d/equipo-guerrero.json) and [the local checker](../scripts/humanoid_weapon.py) for rigid equipment. Record one entry per item with bone, parent, anatomical side, role and contact station. In the example, the sword in Mano.D has two symmetric tapered edges, the distal vertex ring lies 42 cm from the grip and +X is the chosen edge. Recalibrate the axes, active sign, section and distances for each asset. The profile uses centimetres and right-handed transforms with column vectors. For a tip or face, specify the actual point and the leading direction in the weapon frame. Explain when a custom surface needs its own test.

1. Run Weapon.from_json(profile, bone), check the named parent in the rig, and pass the prop vertices transformed into its rest bone frame to verify_mesh. Confirm the blade tip and the wide and thin axes through a measured section. Validate the offset from the holding hand over the complete action, including subframes.
2. Use the character's actual forward travel once. Supply measure with the prop's world matrices and the true sample rate. At the active point, project velocity onto the cross section to distinguish edge travel from broadside motion. Lengthwise draw is allowed. Require positive speed toward the intended edge during the cut. A reversed edge and a static hold cannot pass as a correctly aimed cut. The angle is undefined at zero transverse speed.
3. Drive rotation through the torso, shoulder, elbow hinge and forearm. Keep a consistent grip. Inspect elbow flexion, lateral hinge motion, wrist deviation, the hand silhouette, shield clearance, planted feet, blade acceleration and continuous braking. Track the centre of the pelvis relative to the front foot as a visual clue. Do not report force, pressure or a hit on a target from kinematic data alone.
4. Compare the original and replacement at equal size, frame and speed. Include both the frontal and side cameras, normal playback and a slow view of the active window. Keep the edge test separate from visual approval. Run `python scripts/test_humanoid_weapon.py -v` for the synthetic cases.
