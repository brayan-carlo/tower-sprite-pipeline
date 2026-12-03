# Tower Sprite Pipeline

Turn a character PNG into a timed sprite sheet, or a still game map into a looping GIF with editable layers. The map workflow lets you direct wind and water and place actors behind foreground scenery. Character clips have a shared FAL budget and frame-by-frame review. You can rebuild the examples locally.

[Español](README.es.md) · [Installation](docs/INSTALL.md) · [Examples](examples/README.md) · [Coverage](docs/STATUS.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

## Help improve the animations

Animate sprites, make games or write Python? Play one clip and tell us which frames you would compare to check the weight of a step, a weapon grip or the impact of a bite. Ideas in English and Spanish are welcome. [Watch the GIFs](#reviewed-animations) · [Share an idea](https://github.com/brayan-carlo/tower-sprite-pipeline/discussions/3)

To contribute code or try an installation, pick an open task you can reproduce without FAL. [Open tasks](https://github.com/brayan-carlo/tower-sprite-pipeline/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) · [How to submit a change](CONTRIBUTING.md)

## Animate a game map

Start with a flat PNG or JPEG, or describe a new map in Codex. Mark the route of a river, choose the wind direction and decide where a character passes behind scenery. Wildlife encounters can play on their own clock. The export contains a looping GIF, transparent layers and a scene manifest with positions, timing and depth.

![An eight-second beacon loop at a lunar outpost](assets/examples/puesto-lunar/ambiente.gif)

Try the lunar outpost locally with Python, Pillow, NumPy and FFmpeg. The editable example includes a foreground railing you can test with a passing character. [Build the map](docs/LIVING-MAPS.md) · [Inspect the recipe](assets/examples/puesto-lunar/receta.json)

Watch three more eight-second map loops. [Mill canal](media/mapas-con-vida/canal-del-molino-con-vida.gif) · [Spore garden](media/mapas-con-vida/jardin-de-esporas-con-vida.gif) · [Lantern pass](media/mapas-con-vida/paso-de-las-linternas-con-vida.gif)

## Try it with a character

Attach your PNG in Codex and describe the action and view. Here are three requests you can try.

- “Run to the right with a wild stride, eight frames at 100 ms each.”
- “One frontal hammer strike. Keep the hammer in the right hand and show the recovery.”
- “Camina de perfil, gira hacia mí y ataca.” If the source clearly faces left, this produces a left walk, a walking turn and a frontal attack, with a continuous preview once the clips pass review.

| Request | Views in the planner | Default playback |
| --- | --- | --- |
| Walk | Left, right, front, back and four three-quarter views | 8 × 100 ms, loop |
| Run | Left or right | 8 × 100 ms, loop |
| Attack | Left, right, front, back and four three-quarter views | 8 × 150 ms, one play |
| Walking turn | Either side to front or back, and each reverse | 8 × 100 ms, one play |

A rear attack shows the character striking away from the camera. A single action produces one clip. Timing can be overridden. Character-specific quality still needs visual review in each requested view. [Directional workflow](references/directional-views.md) · [Coverage and limits](docs/STATUS.md)

## Reviewed animations

These are the actual reviewed game clips. The small previews use nearest-neighbor samples of the approved GIFs. Open the full-size GIF or the lossless PNG sheet to inspect the original pixels.

| Quarry Guardian · right walk | Copperback Boar · right walk |
| :---: | :---: |
| ![Guardian walking right with her hammer in her right hand](examples/quarry-guardian/game.gif) | ![Copper-backed boar walking right](examples/copperback-boar/game.gif) |
| [Full GIF](examples/quarry-guardian/approved.gif) · [PNG sheet](examples/quarry-guardian/sprite-sheet.png) | [Full GIF](examples/copperback-boar/approved.gif) · [PNG sheet](examples/copperback-boar/sprite-sheet.png) |

| Zombie · frontal sword attack | Wolf · frontal bite |
| :---: | :---: |
| ![Hooded zombie raising its sword and striking down](examples/zombie-sword/game.gif) | ![Wolf lunging toward the viewer and closing its jaws on frame six](examples/wolf-bite/game.gif) |
| [Full GIF](examples/zombie-sword/approved.gif) · [PNG sheet](examples/zombie-sword/sprite-sheet.png) | [Full GIF](examples/wolf-bite/approved.gif) · [PNG sheet](examples/wolf-bite/sprite-sheet.png) |

The walks loop through eight 100 ms frames. Each attack plays once through eight 150 ms frames. The gallery includes the two walk sources, the actual right-facing guides, exact approved GIFs and a local tool to extract all 32 lossless poses and reproduce the game-size previews. [Rebuild the gallery](examples/README.md) · [MIT license](LICENSE)

Run these commands from the repository root with Python and Pillow installed.

```sh
python -B examples/build.py --check
python -B scripts/generic_sprite_workflow.py plan --request "run right" --frames 6 --frame-ms 80
```

In the CLI, pass both numeric options when overriding count and cadence. In Codex, include them in your message. The planning command and gallery check work without a FAL account.

## Review before paying for the next step

1. Match the guide to the source PNG. Compare the original palette, edges, two stable body measurements and the anatomical hand holding each item.
2. Inspect the available video and the selected frames or opaque sheet before paid background removal. Resample an existing video if it already contains the missing contact or impact.
3. Play the export at game size. Check the last-to-first contact for a loop, or preparation, a single impact and recovery for an attack. An appearance repair preserves the approved movement outside the edited area.

Generating new motion through FAL requires current pricing and an authorized budget. Local planning, assembly and review can be run separately. [Setup and credentials](docs/INSTALL.md) · [Review workflow](references/lateral-action-review.md) · [Offline validation](docs/VALIDATION.md)
