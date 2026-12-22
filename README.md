# Tower Sprite Pipeline

Design and animate a 3D character locally, turn a PNG or video into a timed 2D sprite sheet, or build a layered map and an animated turret for Unity. For new video, choose **Manus API v2** or **FAL**. The local 3D example runs without an account.

[Español](README.es.md) · [3D design](#3d-character-design-and-animation) · [Manus](#animate-with-manus) · [Copyable prompts](#prompts-to-try-in-codex) · [Installation](docs/INSTALL.md) · [Examples](examples/README.md) · [Coverage](docs/STATUS.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

## 3D character design and animation

![The same 3D walk in eight directions. The orange shoulder stays on the character’s right.](examples/walk-3d.gif)

One walk, eight camera angles, 16 poses per direction. Follow the orange shoulder through the turn. Each view renders the same body and motion, so equipment stays on its original side. [Build this example offline](examples/README.md#eight-direction-3d-walk).

Design the silhouette, proportions, face and materials in a rest pose. Compare the fitted model from 16 angles before animating it. With a single drawing, hidden surfaces still need design work. The example includes a simple 3D figure and motion data. A detailed character needs a mesh fitted to its skeleton and a renderer for that mesh.

```text
Use $tower-sprite-pipeline to design a 3D humanoid from my references.
Show the front, back and both profiles before animation. Keep the original colors.
Then render the same walk in eight directions at one scale and pivot. Work locally.
```

[Modeling and turntable](references/humanoid-model-v2.md) · [Face and expression](references/humanoid-face-v21.md) · [Walk, punch, sword strike and kneeling death](references/humanoid-actions.md)

## Animate with Manus

Use a named API key profile to generate a clip without signing in to an embedded browser. You can also import a Manus MP4 with its original PNG and process it locally. [Configure a profile](docs/INSTALL.md#manus-api-v2) · [Generation, credit usage and MP4 import](references/manus-video.md)

| Starting point | What happens | Cost control |
| --- | --- | --- |
| PNG and Manus API | Manus receives the prepared images and prompt. The skill retrieves the video and reviews the motion. | Variable credits require explicit approval for each generation. |
| PNG and existing MP4 | Select poses, inspect the loop and remove the gray background locally with permission. | No new generation or API key. |
| PNG and FAL | The existing FAL workflow checks pricing and tracks the authorized budget. | FAL has its own dollar cap. |

Both video routes review identity, equipment, scale, contacts and timing. Center the torso horizontally while preserving vertical motion. Check the transparent sheet and the decoded GIF at game size before export.

```text
Use $tower-sprite-pipeline with my original PNG and existing Manus MP4.
Choose eight poses for a left-facing run. Remove the gray background locally.
Keep the torso centered in X, preserve the jump height and check the loop.
```

## Prompts to try in Codex

Paste a whole block into a Codex chat with the skill installed. For PNG animation, attach an isolated character. You can try the walks and hammer strike with the guardian from this repo. [Install the skill](docs/INSTALL.md#install-the-skill-in-codex) · [Guardian PNG](examples/quarry-guardian/source.png)

### Plan or check prices before generating

- “Walk and attack in eight directions. Plan only.” Expect 16 separate clips and the required views.
- “Walk west for 6 frames at 80 ms then attack for 4 frames at 120 ms.” The plan lasts 960 ms.
- “Walk left. Quote only.” Codex checks prices and any existing task balance without uploading an image or reserving funds.
- “Walk left, no FAL.” All work stays local, including planning.

For paid motion Codex first checks a distinctive feature, material texture and scale in the original PNG. If the evidence is unclear, the run pauses before spending.

### Walks and attacks

**Left and right profile walks**

```text
Use $tower-sprite-pipeline with this PNG. Walk in left profile and walk in right profile.
Export two separate, in-place looping GIFs. Keep the equipment in the hand that holds it
in the original PNG.
```

**Eight-direction walk**

```text
Use $tower-sprite-pipeline with this PNG. Walk facing the camera, walk away from the camera,
walk in left profile, walk in right profile,
walk front-left, walk front-right, walk back-left, walk back-right.
Export one in-place looping GIF per view. Make the weight shift from foot to foot
readable through the hips and shoulders.
```

**A hammer strike in eight directions**

```text
Use $tower-sprite-pipeline with the guardian PNG. Attack facing the camera, attack in rear view,
attack in left profile, attack in right profile,
attack front-left, attack front-right, attack back-left, attack back-right.
In each GIF she puts her weight behind one blow and follows through with her torso
before recovering her guard. Keep the hammer the same size and in the same hand.
```

**Walk and attack for one character (16 clips)**

```text
Use $tower-sprite-pipeline with this PNG. Make 16 separate GIFs.
Walk facing the camera and attack facing the camera,
walk away from the camera and attack in rear view,
walk left and attack left, walk right and attack right,
walk front-left and attack front-left, walk front-right and attack front-right,
walk back-left and attack back-left, walk back-right and attack back-right.
Loop the first clip in each pair and play the second once. Keep the scale and body alignment consistent
so I can switch actions in the game.
```

**Wolf walk, turn and bite**

```text
Use $tower-sprite-pipeline with this wolf PNG. Walk in right profile,
turn toward the camera and attack with one frontal bite. Show the instant the jaws close.
Export the three clips and a preview of the whole sequence.
```

### Maps

The marsh and garden start from a description. For the river, attach a still PNG or JPEG map that shows the features named in the prompt.

**Create a pixel-art marsh**

```text
Use $tower-sprite-pipeline to create and animate a pixel-art marsh for a tower defense game.
The path enters from the left, crosses a bridge and exits at the top. The water flows
right while the breeze bends the reeds to the left. Put the bridge railing on its own
layer so the posts hide passing enemies and the gaps reveal them.
```

**Animate the river in an existing map**

```text
Use $tower-sprite-pipeline to animate the attached map in an eight-second loop with
a fixed camera. The river enters from the top, bends under the bridge and exits on the
right. I want to follow a streak of foam around that bend. The same breeze moves the
willow twigs and the banner cloth. Keep the trunks, pole and dock steady.
```

**Create a garden with an optional wildlife encounter**

```text
Use $tower-sprite-pipeline to create a garden of glowing mushrooms among ruined columns.
Make the gills of every violet mushroom pulse, with a different rhythm for each cluster.
In the wildlife version, a moth emerges from behind a column, circles a mushroom and flies away.
Deliver ambiente.gif, ambiente-con-vida.gif and the layers so I can trigger the moth separately in the game.
```

## Help improve the animations

Animate sprites, make games or write Python? Play one clip and tell us which frames you would compare to check the weight of a step, a weapon grip or the impact of a bite. Ideas in English and Spanish are welcome. [Watch the GIFs](#reviewed-animations) · [Share an idea](https://github.com/brayan-carlo/tower-sprite-pipeline/discussions/3)

To contribute code or try an installation, pick an open task you can reproduce without FAL. [Open tasks](https://github.com/brayan-carlo/tower-sprite-pipeline/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) · [How to submit a change](CONTRIBUTING.md)

## Animate a turret and export it to Unity

Attach a turret image and try this request:

```text
Use $tower-sprite-pipeline to bring this turret to life.
Animate its flame, banner and liquid. Make both fabrics respond to the same breeze.
Have the mechanism track an enemy in eight directions, fire and reload.
Deliver editable PNG layers, idle and combat GIFs, and a Unity package with a prefab
and a scene where the enemy circles it at the map's scale.
```

The workflow separates fixed supports, articulated parts, foreground occluders and ammunition. Each mechanism gets its own action. Ambient motion keeps its scene clock through turns and reloads; a tassel attached to the head can have a separate track per direction. Hidden faces require artistic reconstruction when the source shows only one angle.

The Unity exporter creates native prefabs, sprite definitions, a separate projectile and a playable map scene. Archive checks and C# tests are distinct from observing the scene in Editor Play; that final engine check remains pending for the current development pilot. [Prepare and review the art](references/animated-turrets.md) · [Import and test in Unity](references/unity-turrets.md)

## Check removable layers

Ask Codex to inspect a map for objects, shadows or fog that remain after hiding a layer. The [map procedure](references/living-backgrounds.md#capas-que-se-pueden-ocultar) covers portable exports, Unity sprites and independent controls for the entire loop.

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

Manus requires approval for variable credits. FAL requires current pricing and an authorized budget. Local planning, assembly and review can be run separately. [Setup and credentials](docs/INSTALL.md) · [Review workflow](references/lateral-action-review.md) · [Offline validation](docs/VALIDATION.md)

New managed tasks default to a shared US$2 cap. Automatic motion selects a five-second source-conditioned video using the configured model preference and current account pricing. Review every adjacent selected pair before cleanup, and include the last-to-first pair for loops. Existing runs retain their recorded contract. [Model selection and continuity review](references/generic-sprite-sheet-workflow.md#model-selection-for-new-motion)

Node and Python share manifest locks and recovery. For direct Node commands, `TOWER_SPRITE_PYTHON_EXE` can identify the Python interpreter by absolute path. Recovery requires the operating system to confirm that the lock owner has exited. An uncertain submission retains its budget reservation and needs a durably recorded request ID before it can resume. [Submission and recovery contract](references/sprite-run-contract.md)

The latest corrections also preserve GIF palettes during local import, check turret occlusion in the active direction and keep an enemy's support point stable when mirrored in Unity. Regression checks and the remaining Editor validation are recorded in [Offline validation](docs/VALIDATION.md).
