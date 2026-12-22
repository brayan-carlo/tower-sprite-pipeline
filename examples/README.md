# Reviewed sprite gallery

Four approved deliveries are included here with the maintainer's authorization under the [MIT license](../LICENSE). The two walking characters were created for this skill's action pilot. The attack examples are the reviewed frontal zombie and wolf exports. All four native GIFs are byte-for-byte copies of the selected deliveries. The native PNG sheets preserve the lossless frames.

| Clip | Playback | What to watch |
| --- | --- | --- |
| [Quarry Guardian walking right](quarry-guardian/approved.gif) · [sheet](quarry-guardian/sprite-sheet.png) | 1254 × 1254, 8 × 100 ms, loop | The copper-braced right hand keeps the hammer. The free left wrist swings behind the body and reappears across frames 8–1. The corrected iron head measures 159.5 px to the nearest tenth in each native frame on the recorded axis perpendicular to the handle. |
| [Copperback Boar walking right](copperback-boar/approved.gif) · [sheet](copperback-boar/sprite-sheet.png) | 860 × 768, 8 × 100 ms, loop | The four hooves alternate support. At frame 7 the front hooves briefly overlap, then separate in 8. The wider canvas keeps the tail and snout in frame. |
| [Zombie's frontal sword strike](zombie-sword/approved.gif) · [sheet](zombie-sword/sprite-sheet.png) | 1254 × 1254, 8 × 150 ms, one play | Follow the sword over the hood in frame 4, down through the strike and back to guard. This is the locally corrected face and hood with the open jaw and irregular teeth. |
| [Wolf's frontal bite](wolf-bite/approved.gif) · [sheet](wolf-bite/sprite-sheet.png) | 216 × 231, 8 × 150 ms, one play | The jaw is open in 5, shuts in 6 and starts to recover in 7. The amber eyes are retained in the approved GIF palette. |

The [English](../README.md) and [Spanish](../README.es.md) project pages play the four previews. To replay a one-shot attack, reopen its GIF.

## Source images and guides

| Walk | Original isolated PNG | Right-facing guide used in the trial |
| --- | --- | --- |
| Quarry Guardian | [Original](quarry-guardian/source.png) | [Guide with the original hammer head](quarry-guardian/guide-right.png) |
| Copperback Boar | [Original](copperback-boar/source.png) | [Guide used by both trial arms](copperback-boar/guide-right.png) |

The starting artwork faces left. The guides show the requested right-facing view. Keep those files distinct when comparing hands, equipment scale, or anatomical landmarks.

## Layered map example

The lunar outpost includes a still image, editable layer sources, a recipe and an eight-second GIF. Run its map renderer from the repository root. [Watch the map](../assets/examples/puesto-lunar/ambiente.gif) · [Rebuild the loop and game layers](../docs/LIVING-MAPS.md)

## Reproduce the examples locally

From the repository root, use Python 3.12 and the Pillow version in [requirements.txt](../requirements.txt).

```sh
python -m pip install -r requirements.txt
python -B examples/build.py --check
python -B examples/build.py --output rebuilt-gallery
```

The check verifies each master file's SHA-256 and compares all 32 cells of the native sheets with the pixel hashes of the reviewed individual PNGs. It rebuilds each game-size GIF from the approved GIF, decodes it again and compares the exact visible colors, transparency, timing and loop behavior. The preview is 256 px tall or the original height, whichever is smaller. Both inputs are necessary because the GIF has an indexed palette and the native PNG frames retain full color.

The output command writes eight lossless PNG frames and a `game.gif` for each clip in new directories. The checked-in [clip manifest](clips.json) carries dimensions, cadence and hashes. The [rebuild script](build.py) and all media work offline. This reproduces the delivered poses and playback. A new FAL motion generation from a source PNG is a separate, nondeterministic trial.

## Plan a new request

```sh
python -B scripts/generic_sprite_workflow.py plan --request "caminar hacia la derecha"
python -B scripts/generic_sprite_workflow.py plan --request "ataque frontal con espada"
python -B scripts/generic_sprite_workflow.py plan --request "correr de manera salvaje hacia la derecha" --frames 6 --frame-ms 80
```

In Codex, attach your PNG and state the action, direction and timing in your message. On the CLI, the two numeric flags above override the defaults. See the [installation and usage guide](../docs/INSTALL.md) for provider-backed work.

## Eight-direction 3D walk

![Eight simultaneous views of a walking articulated figure](walk-3d.gif)

From the repository root with NumPy and Pillow installed, use a new output path for each run.

```shell
python -B scripts/humanoid_actions.py walk walk.npz --profile assets/examples/humanoid-3d/guerrero-v31.json
python -B examples/walk_3d.py walk.npz walk-sheets
```

The first command writes 62 samples at 60 Hz. The second renders a simple articulated figure with an orthographic camera and a depth buffer. It writes eight transparent PNG sheets, eight JSON timing files and a combined `walk.gif` preview. The ground markers appear only in the preview. Use the JSON ticks in a game to retain the original clock. GIFs have a coarser time base.

Read the preview from left to right. The first row shows south, southwest, west and northwest. The second shows north, northeast, east and southeast. The Spanish direction codes use O for west. Check the orange right shoulder in front and rear views, then compare the two heel strikes in `walk-SO.json` at ticks 0 and 31.

The [example renderer](walk_3d.py) uses the [sheet exporter](../scripts/humanoid_sheets.py) with 16 samples per view. A custom renderer must accept the same camera, scale and pivot. The public walk driver derives from [Quaternius Animated Human, CC0](../assets/examples/humanoid-3d/License.txt). The figure is original example geometry. It is separate from the four reviewed art deliveries above.
