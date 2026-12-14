# Manual ChatGPT GIF import

Use this route for an explicit manual ChatGPT animation or offline provider comparison. For generation, confirm that GIF creation is available through the user's plan surface. If this chat cannot produce a downloadable animated GIF under those terms, prepare the original PNG and the exact prompt for the user's ChatGPT Images session. Ask for the original download at its default speed. Stop on a quota limit. Use Python/Pillow for authorized local processing and external FFmpeg only for a retained video. No provider calls or budget ledger mutations belong to this route.

Run the following with the resolved Python interpreter from the skill directory. All outputs go into new folders outside the game project.

```text
python -B scripts/local_animation_import.py ingest CHATGPT.gif INTAKE
python -B scripts/local_animation_import.py prepare INTAKE/intake.json OPENAI_PREPARED --frames 8
python -B scripts/local_animation_import.py sample-video RETAINED.mp4 SAMPLING --frames 8 --loop --ffmpeg FFMPEG
python -B scripts/local_animation_import.py prepare SAMPLING/video-poses.json FAL_PREPARED --frames 8
python -B scripts/local_animation_import.py render PREPARED/prepared.json DERIVATIVE --source ORIGINAL.png --settings SETTINGS.json
```

Omit `--loop` on video sampling for a one-shot. Check the selected video times against the intended strike or cycle before comparing. For a documented explicit window, pass both `--cycle-start-seconds` and `--cycle-duration-seconds`. Preserve the retained video and any earlier approved delivery. Only reprocess local copies or write separate derivatives. If a stage must be changed, use a new output folder and keep its predecessor as evidence.

Intake requires a decodable GIF with at least two distinct visible frames and positive native delays. It keeps the exact GIF bytes, composited PNGs, per-frame delays, loop extension and hashes. It records manual provenance as declared. Motion, action, phase, identity, provider provenance and visual quality still require review. Compare motion using the native timeline, separately from sprites shown at the requested game cadence.

The importer uses its own `GifImageFile` adapter to retain global and local palettes, including an initial identity-gray palette followed by colored frames. It preserves transparency and disposal methods 1, 2 and 3 without changing Pillow's global decoder registration or loading policy. The import and common preparation path are tested with external Pillow 10.4.0 and 13.0.0 environments. A small known GIF checks the private palette hook before intake; `GIF_DECODER_UNSUPPORTED` requires a compatible external runtime and produces no intake files. File, canvas, frame-count and cumulative pixel limits still apply.

The importer checks the block lengths, pending image controls, frame data and trailer before publishing. Preparation and rendering recheck the per-frame delays, total and loop extension against the original bytes. Keep the original intake available. New GIF preparations use `local_comparison_prepared_v2` with `gif_evidence`. Video preparations keep v1.

For a historical GIF preparation in v1, provide the original `intake.json` path as `intake_path` in the rendering settings. Missing evidence returns `GIF_INTAKE_REQUIRED`. If the intake is lost, import the retained original and prepare it in a new directory. Never rewrite an accepted comparison.

Previously imported frames are immutable evidence. If an older intake lost colors, import the original GIF into a new folder and compare both results; a conflicting existing intake returns `OUTPUT_CONFLICT` instead of replacing it.

Preparation uses existing alpha or the same edge-connected #6E6E6E matte recovery for both sources. It samples actual GIF poses on the native timeline without synthesizing or repeating a pose. It rejects insufficient distinct poses, unsupported backgrounds and suspected clipping. Visually check the matte and internal cutouts on both dark and light backgrounds. The gray key may be close to a real character color.

For each render the agent supplies the settings. Bind `source_sha256` to the same original PNG for the pair and `prepared_sha256` to its respective prepared JSON. Use common `canvas` as [width, height], `frame_ms`, `loop` and `pixel_art`. Use the same `scale_anchor_name` and `anchor_name` in the pair. Record `source_scale_points` and `frame_scale_points` as corresponding endpoint pairs in the original and first prepared pose. Record `body_anchors` as one [x, y] anatomical point per prepared pose. Avoid equipment, tail and moving extremities when selecting the body anchor. Check a second anatomical length and the equipment dimensions over all poses. One source-relative factor applies to every pose of a given source. Both outputs must fit the same canvas. The reused alignment moves X only after isotropic calibration and preserves relative Y.

Rendering uses the shared PNG, sheet, GIF and QA codecs. It rejects a game preview that would extend the GIF's native duration. Keep and disclose any faster game cadence and preserve native timing for motion review. The output is a comparison candidate. Its QA marks delivery unavailable. Review both exact artifact sets separately against the original, including head, torso and equipment scale, anatomy, identity, contacts, motion, action, direction, loop or recovery, transparency, edge contamination and clipping. Archive verdicts and their artifact hashes outside the historical ledger. Production approval, export and Unity verification are separate gates.
