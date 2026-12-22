# Coverage and known limits

## 3D and Manus coverage

| Route | What you can reproduce | What still needs your input |
| --- | --- | --- |
| [Local 3D design](INSTALL.md#local-3d-character-design) | Generate walk, punch, sword and kneeling fall tracks. Render the example walk in eight directions. | A custom character needs fitted geometry, a suitable rig, materials and a renderer. Check its face and proportions at the target camera. |
| [Manus API v2](INSTALL.md#manus-api-v2) | Select a named credential, request a private video, resume it and inspect the reported usage. | Video generation requires account access and variable-credit approval. Daily and monthly balances must be checked separately. |
| [Manus MP4](../references/manus-video.md#mp4-existente-y-revisión-común) | Reuse a clip offline with its PNG, review phases, remove gray with permission and align the body horizontally. | Check small enclosed gaps and highlights on contrasting backgrounds. Confirm appearance in the target game. |

## Earlier coverage

The December 13 update covers price-only requests, per-action timing, source appearance checks, interrupted attempts and export integrity. New Unity packages rank depth by the map's support heights. Python and runtime tests cover the ordering. Visual confirmation in Unity Play mode is pending.

The 11 December 2026 update adds articulated turrets, directional ambient tracks, Unity export and video continuity review to the existing character and map workflows. The evidence below distinguishes what the tools support from what someone has actually seen in motion.

| Area | Evidence in this release | Open question |
| --- | --- | --- |
| Walk and attack | The planner and tests cover both sides, front, back and four three-quarter views. A single request creates one clip. | Every new character and angle needs a visual review. |
| Run | The planner preserves details such as “de manera salvaje” and accepts left and right. Asking for a frontal run returns `NEEDS_INPUT`. | A depth-running profile and broader equipped-run trials remain open. |
| Walking turns and chains | Eight side-to-depth or depth-to-side transitions, two compatible guide poses, clip timing and local composition are covered by tests. | A seamless join for a particular character still depends on the two poses around the join. |
| Raw motion and opaque sheets | The workflow records evidence before paid cleanup. Existing video can be sampled again. Artifact-bound reviews check the selected phases and landmarks. | A numeric signal alone cannot establish handedness, impact or a convincing gait. |
| Local repairs | There are workflows for rigid equipment and bounded appearance repairs. Review compares protected pixels, source style and the existing motion. | A flattened grip, hidden limb or foreshortened weapon can require an angle-specific reference. |
| Gallery | Four reviewed MIT clips ship with their exact native GIFs and lossless sheets. The two walks include their source PNGs and right-facing guides. The game-size previews rebuild offline. | They demonstrate the exporter. A provider success rate needs separate trials. |

## Animated map coverage

The map workflow accepts a still PNG or JPEG and a reviewed recipe. It supports downstream paths, shared wind with material-specific responses, luminous species, depth-sorted foregrounds and optional wildlife encounters. The lunar outpost demonstrates a pulsing beacon and a foreground railing. Each new scene still needs review of its masks, directions and loop at game size. [Runnable example](LIVING-MAPS.md) · [Environment and encounters](../references/environmental-coherence.md)

## What has been seen in motion

Turret development pilots cover eight-direction tracking, release and reload with independent ammunition. A liquid-and-fabric correction was reviewed in decoded idle and combat GIFs, with fixed supports and a shared wind clock. Python regression tests, C# compilation and execution, Unity archive checks and a reconstruction from exported assets were exercised. Observed Editor Play remains pending. Each new design still requires its own articulation, occlusion and game-scale review; these pilots do not establish a universal first-request quality rate. [Turret acceptance checks](../references/animated-turrets.md) · [Unity validation](../references/unity-turrets.md)

The earlier four-character exercise recorded 11 approved deliveries out of 12. The golem run was the unresolved case in that exercise. Later development reviews included the zombie's side walk and turn, front walk and attack, plus the back-walk loop and the wolf's frontal bite as game-size review cases. These observations describe individual clips. The gallery publishes the two approved right walks, the zombie's frontal sword attack with its local face correction, and the wolf's frontal bite. Other development assets and run history stay outside the public copy.

Record user acceptance separately from a technical review. To decide whether a route improves quality or cost, include unresolved attempts, the same source and timing for both arms, and verified charges separately from reserved budget. No general first-attempt success rate or cost per approved delivery has been established. [Comparison protocol](../references/lateral-action-review.md) · [Next evaluations](../ROADMAP.md)

## Route and runtime details

The default managed FAL workflow uses a five-second source-conditioned video, selected within the shared task balance from the configured model preference. It records continuity observations for every adjacent selected pair before cleanup. Front, back and three-quarter motion still needs a reviewed angle-specific guide, and walking turns bind two guides. Explicit strategies and existing jobs retain their contracts. Pricing and transport tests use simulated responses; a fresh provider generation is a separate check. [Workflow](../references/generic-sprite-sheet-workflow.md) · [Guides and sequences](../references/directional-views.md)

A technical pass leaves an export pending visual review. Play loops across the seam at game size and attacks through recovery. Observed Unity Play, a new paid generation and fresh Linux/macOS installation remain outside the checks for this update. The earlier macOS gallery check is recorded separately in the installation guide. Legacy reconstruction and provider-specific experiments have additional inputs and runtime requirements. [Validation](VALIDATION.md)
