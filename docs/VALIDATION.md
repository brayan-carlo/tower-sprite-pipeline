# Publication validation

## 22 December 2026 character update

The Windows release check used Python 3.12, NumPy 2.3.5, Pillow 13.0.0, SciPy 1.18.1, ModernGL 5.13.0, FFmpeg 7.1 and Node.js 24. The scope was the new features and selected regression suites.

| Check | Result |
| --- | --- |
| Public tests | 1,034 Python tests passed out of 1,038 selected. Two optional artwork checks passed separately with a local fixture. Two filesystem checks remained skipped because the account could not create symlinks. Both Node suites passed all 175 tests. |
| Local 3D | The motion commands produced 62 walk, 94 punch, 127 strike and 97 fall samples. The [walk demo](../examples/README.md#eight-direction-3d-walk) exports eight PNG and JSON pairs with the same pivot, 16 poses per view and the original heel events. The combined GIF shows the right shoulder in orange. |
| Manus | Twelve offline tests covered credential isolation, simulated API calls, duplicate submission protection, video import, masking, alignment and export. A separate local replay of an existing MP4 matched the reference sheet, eight individual PNGs and timed GIF byte for byte. No paid task was submitted during the release check. |
| Earlier examples | The four approved sprite clips passed the gallery check. Their original art and timing remain unchanged. |

The 3D demonstration uses procedural geometry driven by the public skeleton. Adapting a detailed character in Blender, checking that character in the target game and obtaining visual approval are separate steps. Provider tests cannot establish a future price, a daily credit split or a guaranteed video model.

## 20 December 2026 map layers

The map and installation suites passed 113 and 3 tests respectively. The lunar example reproduced the same 11 files as the earlier build. Its isolation checks compare bare ground, the hidden railing, the hidden beacon, both hidden together and the restored view. [Run the example](LIVING-MAPS.md).

The repair tests cover misplaced pixels, incomplete controls, animation, centered sprite expansion, changed inputs and original Unity asset identifiers. The patch writer reopens the archive and compares the payloads. Import and Play mode still need verification in the destination Unity project.

## 13 December 2026 review

The installed and public copies share the new runtime checks. The inventory covers 247 skill files and 19 gallery files. The public distribution keeps the gallery links and portable fixture handling. Private QA artwork and internal planning notes stay outside the checkout.

| Check | Evidence |
| --- | --- |
| Recovery and spending | 18 targeted checks passed for contention, interruption, terminal cleanup, exact identifiers and the 5 MiB journal limit. The provider was simulated. |
| Request routing | Replayed 51 planning examples and 13 workflow requests. The local-only cases made no provider calls. Quote-only used GET and created no job or reservation. |
| Transport | 174 Node tests passed offline. Python integration tests exercise the real SDK with a simulated network. |
| GIF and pixels | The same 40 cases passed on Pillow 10.4.0 and 13.0.0. Eight synthetic comparisons matched across versions. |
| Delivery | Changed frames, review bytes, destination data, native order or alignment proofs block export or sequence verification. |
| Depth and visibility | The defective 32-pixel pose blocked export. Map-coordinate ordering passed at 50, 100 and 256 pixels per unit. Missing fauna and incorrect loop counters failed validation. |

For a focused check from the root of a development clone, run the following in PowerShell with the test dependencies available.

```powershell
python -B -m unittest discover -s scripts -p "test_skill_installation.py"
python -B -m unittest discover -s scripts -p "test_sprite_request_policy.py"
python -B -m unittest discover -s scripts -p "test_managed_run_recovery.py"
python -B -m unittest discover -s scripts -p "test_task_integrity.py"
python -B examples/build.py --check
```

For broader coverage use the discovery and Node commands below. The checks cover process termination on a local filesystem. They do not establish power-loss durability or a provider invoice. Visual verification in the Unity Editor remains pending. Follow the [Play mode checks](../references/unity-turrets.md#verificar-la-entrega) before accepting a scene.

## 11 December 2026 reliability corrections

The six corrections cover shared Node/Python manifest locking, abandoned-lock recovery, atomic budget event publication, directional turret occlusion, local GIF palette preservation and Unity patrol support when mirrored. The public copy preserves its existing gallery references and optional-fixture handling. The corrected runtime and regression files match the reviewed installed skill.

Offline checks use Python 3.12.16, Pillow 13.0.0, NumPy 2.3.5, Node.js 24.24.0, FFmpeg 7.1, external PyYAML 6.0.4 and the pinned `@fal-ai/client` 1.10.1. Python and Node network guards block external requests. SDK tests exercise the real client with simulated `fetch`, including network failure, HTTP 503, redirects and interrupted response bodies. No paid generation is part of these checks.

The regression cases include real process termination, concurrent Node/Python access, live and abandoned locks, legacy PID-only locks, competing recovery, release with a wrong token, interrupted event publication and recovery of a lagging ledger head. The 32-pixel occlusion defect is rejected by both review and export; the correctly placed track passes. GIF cases cover grayscale and local palettes, transparency, timing, loop metadata and disposal methods 1, 2 and 3. C# tests execute centered and offset support points, an initially flipped sprite and repeated direction changes.

| Check on the public checkout | Result |
| --- | --- |
| Complete Python discovery, 77 modules | 1,595 tests: 1,585 passed, 10 skipped, no failures or errors. The three partitions matched independent discovery with no duplicate IDs. |
| Node transport suites | 173 passed, no skips or failures. |
| GIF importer on Pillow 10.4.0 and 13.0.0 | All 11 GIF import cases passed on each version. The 13.0.0 cases are included in full Python discovery. |
| Public gallery rebuild | All four examples passed with their native dimensions, eight poses, cadence and playback mode. |

Four Python skips require Windows symlink privileges. Two require official Unity tools or references; the remaining four need the original ogre artwork (one), private wolf artwork (two) or a recorded provider response (one). These optional inputs are separate from the automated support-point checks. The installed development copy has a different fixture inventory; these counts apply to the public checkout.

### Reproduce the corrections

Keep test dependencies in an external environment. Set `TOWER_SPRITE_PYTHON_EXE` to its Python executable when Node cannot discover the required interpreter. `TOWER_SPRITE_TEST_SDK_ROOT` points to the external directory containing `node_modules/@fal-ai/client` at the pinned version. Install PyYAML in that environment to include Unity YAML checks. Run `test_local_gif_palettes` and `test_local_animation_import` in separate Pillow 10.4.0 and 13.0.0 environments; the decoder adapter uses an internal Pillow method.

```sh
python -B -m unittest discover -v -s scripts -p "test_*.py"
node --test scripts/test_fal_sheet_transport.mjs scripts/test_fal_sheet_task_transport.mjs
python -B examples/build.py --check
```

For bounded memory, Python discovery can be partitioned by whole module across separate processes. The combined test IDs must match unrestricted discovery exactly, with no duplicate cases. These commands use test transports; provider credentials are unnecessary.

### Remaining engine acceptance

Visual validation in the Unity Editor is pending for these corrections. Import a generated test package into an isolated 2D project and inspect the enemy's support point in both directions. With an offset support, verify local X changes from `0.15` to `-0.15`, while Y/Z and the world support position stay stable. Repeat with a centered support, start with `flipX` enabled and reverse direction repeatedly. Preserve the target Transform and patrol route. Automated C# execution is recorded separately from an observed Editor Play pass.

Interruption guarantees were checked against process death. They do not establish power-loss durability on systems that cannot complete directory synchronization.

## Earlier 11 December 2026 update

This update adds turret articulation, eight-direction tracking, directional ambient tracks, native Unity export and managed video continuity checks. Publication checks run from an isolated checkout on Windows, with provider calls replaced by test transports and outbound network guards. No paid generation is part of publication verification.

The runtime uses Python 3.12.16, Pillow 13.0.0, NumPy 2.3.5, Node.js 24.24.0 and FFmpeg 7.1. The legacy SDK remains pinned to `@fal-ai/client` 1.10.1 through the lockfile. Python dependency ranges match the installed skill: Pillow >=10.4 and NumPy >=1.26.4. The four public gallery examples also rebuild in a separate environment with Pillow 12.3.0. These checks do not cover every version admitted by those ranges.

Python test modules are run serially in separate processes to keep memory bounded. Each module is selected through `python -B -m unittest discover -v -s scripts -p <test_module.py>`. Both Node transport modules use `node --test --test-concurrency=1`. PyYAML, the official Unity 2022.3.62f2 YAML tool and UnityEngine reference, and the Windows CLR compiler enable the optional Unity checks in this environment.

| Publication check | Result |
| --- | --- |
| Complete Python discovery, 72 modules | 1551 tests: 1545 passed, 6 skipped, zero failures or errors |
| Node transport suites, 2 modules | 169 tests: 169 passed, 0 skipped, zero failures |
| Public gallery rebuild | Four examples passed with their native dimensions, eight poses each, original cadence and playback mode. |
| Packaging and documentation | Skill frontmatter, Python/JavaScript syntax, relative documentation targets, staged-file review and Git whitespace checks passed. |

Skipped Python cases by module: `test_endpoint_cycle_contract` (1), `test_hybrid_piece_reconstruction` (1), `test_native_exports` (2), `test_sheet_review` (2). Historical November figures remain in their own sections.

The initial copy exposed two missing-private-art errors in `test_sheet_review`. Restoring the existing public fixture override and optional guards resolved them; the complete 17-case module was rerun. The recorded-response opt-in test and optional FFmpeg handling were also retained from the public baseline. No assertion was relaxed and no private art was added. The two wolf-artwork cases additionally passed with their original image supplied through the environment override; they remain optional in a clean public checkout.

### Acceptance boundaries

Unity serialization, archive integrity and C# checks do not establish an observed Editor Play pass. Import the generated package into a separate 2D project, open its demo scene, run **Tools → Tower Sprite Pipeline → Verificar demo de torretas**, and inspect aiming, release, reload, depth and ambient tracks at game scale. This remains the next engine acceptance step.

Archived provider schemas, recorded receipts and private artwork are optional inputs to older tests. Their absence is reported as skips. The original 512 × 832 ogre master is not distributed: the local 10 December development QA still found the left-contact upper-arm joint beyond its configured reconstruction radius. That artistic case remains unresolved; a skipped public fixture does not count as its approval.

The public media already in the repository is preserved. New local turret deliveries and run histories are separate from this code update. The public skill retains the existing installation layout at the repository root.

## Earlier publication

The 30 November 2026 publication was exercised on Windows. The gallery and planner run locally. No FAL request or recharge was made for these checks.

## Animated map checks on Windows

The lunar outpost rebuilt on Windows with Python 3.12.14, Pillow 12.3.0, NumPy 2.5.5 and FFmpeg. The 256 × 144 GIF decoded to 100 frames of 80 ms, and all frames matched the published preview. Only 49 beacon pixels changed during the cycle. A sample actor disappeared behind a solid part of the railing, remained visible through a gap and crossed in front when its foot position passed the railing’s ground line. The four original sprite previews also rebuilt and their 32 poses matched their sheets.

The map regression suite passed 92 tests. It covers currents, wind, luminous species, depth, encounters, export and provider accounting using simulated responses. Run it from the repository root with the Python dependencies and FFmpeg installed. Node.js 22 or newer is used by the provider tests. [Rebuild the map](LIVING-MAPS.md)

```sh
python -B -m unittest discover -s scripts -p "test_background_*.py"
python -B examples/build.py --check
```

The figures below describe the tagged November release.

| Check | Result |
| --- | --- |
| Selected Python regression suite, 33 modules | 749 tests, 723 passed, 26 skipped, zero failures or errors |
| Two Node transport suites | 162 tests, 161 passed, one skipped, zero failures |
| Gallery | Four approved native GIFs matched the selected deliveries. All 32 native sheet cells matched the individual lossless PNGs. Rebuilt game previews preserved the sampled RGBA pixels, transparency, per-frame durations and loop settings. |
| CLI planning | A qualified lateral run, a standalone attack, a rear walk, a three-quarter view, a walk–turn–attack chain and an explicit 6 × 80 ms override were exercised. A frontal run returned `NEEDS_INPUT`. |
| Local GIF import | An independently authored fixture exercised `ingest`, `prepare` and `render`. The eight imported frames preserved the original 920 ms timeline. Four selected frames exported at 100 ms each and remained pending visual review. |
| Package | Source and gallery hashes, relative documentation links, Python and Node syntax, skill frontmatter, gallery rebuild and a 56-test Python smoke suite were checked against a clean Git tree. |

The 56 smoke tests overlap the 749 selected tests. The Node suites use simulated transports. The publication harness kept provider credentials out of the test environments and used an outbound network guard. PyYAML was installed separately for the skill frontmatter validator.

## Reproduce the gallery and smoke tests

The November smoke run used Python 3.12 and Pillow 12.3.0. The following commands assume a shell at the repository root with that environment active. In PowerShell set the module path first.

```powershell
$env:PYTHONPATH = (Resolve-Path scripts).Path
python -B examples/build.py --check
python -B -m unittest test_generic_sprite_contract test_view_profiles test_sprite_sequence
python -B scripts/generic_sprite_workflow.py plan --request "correr de manera salvaje hacia la derecha" --frames 6 --frame-ms 80
node --test scripts/test_fal_sheet_transport.mjs scripts/test_fal_sheet_task_transport.mjs
```

The gallery check reopens the actual files. To extract the PNGs and regenerate the GIF previews, use `python -B examples/build.py --output rebuilt-gallery` with new output directories. [Inputs and expected results](../examples/README.md)

## Reproduce the selected Python suite

The larger run used Python 3.12.14 from the Codex primary Windows runtime, its bundled Pillow 13.0.0, Node 24.22.1 and FFmpeg 7.1. The separate local gallery and 56-test smoke checks also passed in a venv with the repository's Pillow 12.3.0 pin. The experimental Seedream raster tests bind to the primary interpreter and decoder. Set `$pythonExe` to that interpreter to reproduce the full selection. Set `TOWER_SPRITE_FFMPEG_EXE`, `TOWER_SPRITE_NODE_EXE` and `TOWER_SPRITE_NODE` to the actual local executables when needed.

```powershell
$env:PYTHONPATH = (Resolve-Path scripts).Path
$env:TOWER_SPRITE_PYTHON = $pythonExe
$modules = @(
    'test_action_video_workflow', 'test_directional_workflow', 'test_endpoint_cycle_contract',
    'test_generic_sprite_contract', 'test_generic_sprite_images', 'test_local_animation_import',
    'test_local_rigid_edit_review', 'test_managed_quote_markdown', 'test_native_alignment',
    'test_native_arm_motion', 'test_native_articulated_review', 'test_native_articulation',
    'test_native_components', 'test_native_exports', 'test_native_geometry',
    'test_native_motion', 'test_native_sheet_images', 'test_opaque_sheet_review',
    'test_sheet_gif', 'test_sheet_images', 'test_sheet_review',
    'test_sheet_task_workflow', 'test_sheet_video', 'test_sheet_workflow',
    'test_sprite_action_profiles', 'test_sprite_alignment', 'test_sprite_alignment_workflow',
    'test_sprite_sequence', 'test_sprite_task_bridge', 'test_sprite_task_ledger',
    'test_sprite_view_ledger', 'test_video_grounding', 'test_view_profiles'
)
& $pythonExe -B -m unittest -v @modules
```

## Coverage boundaries

The 26 Python skips cover 21 cases that need archived provider schemas or a recorded response, two private wolf scale-drift fixtures, two Windows symlink cases and one private historical ledger replay. The Node skip needs a recorded provider response. Optional fixture variables used by those tests include `TOWER_SPRITE_ENDPOINT_SCHEMA_DIR`, `TOWER_SPRITE_NO_MEDIA_FIXTURE`, `TOWER_SPRITE_WOLF_SCALE_FIXTURE` and `TOWER_SPRITE_PRIVATE_HISTORY_DIR`.

Unrestricted discovery in the ordinary venv also reaches older transport, reconstruction and evidence-replay tests. A diagnostic run reproduced requirements for the pinned decoder, an explicit `TOWER_SPRITE_PYTHON_EXE`, an external legacy run manifest and the original ogre master. That run did not pass. The figures above refer to the specified public selection. A fresh paid provider generation, Linux/macOS, fresh Codex UI discovery and game-engine integration remain unverified for this release.
