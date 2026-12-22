# Installation and first use

## Try the local tools

Use Git and Python 3.12. Install Pillow and NumPy from the requirements file; maps additionally need FFmpeg. From PowerShell, clone the repository and install the documented dependencies in a separate virtual environment.

```powershell
git clone https://github.com/brayan-carlo/tower-sprite-pipeline.git
Set-Location tower-sprite-pipeline
$venvDirectory = Join-Path $env:USERPROFILE '.venvs\tower-sprite-pipeline'
python -m venv $venvDirectory
$pythonExe = Join-Path $venvDirectory 'Scripts\python.exe'
& $pythonExe -m pip install -r requirements.txt
& $pythonExe -B examples/build.py --check
& $pythonExe -B scripts/generic_sprite_workflow.py plan --request "correr de manera salvaje hacia la derecha"
```

The check rebuilds four game previews, compares the 32 native poses with the reviewed PNGs and verifies timing. The planner prints a right-facing run of eight frames at 100 ms. For a different timing in the CLI, pass explicit numbers.

```powershell
& $pythonExe -B scripts/generic_sprite_workflow.py plan --request "run right" --frames 6 --frame-ms 80
& $pythonExe -B scripts/generic_sprite_workflow.py plan --request "camina de perfil, gira hacia mí y ataca" --source-orientation left
```

These commands run without FAL. FAL uses Node.js. Video processing uses FFmpeg. The bundled runtime or `TOWER_SPRITE_FFMPEG_EXE` can supply FFmpeg. Runtime and platform coverage for this release is recorded in [VALIDATION.md](VALIDATION.md).

## macOS setup and gallery validation

The local gallery can also be checked on macOS using Python 3.12 and Pillow.

The following setup was tested on macOS 26.6.2 using zsh.

```bash
git clone https://github.com/brayan-carlo/tower-sprite-pipeline.git
cd tower-sprite-pipeline

mkdir -p ~/.venvs
python3.12 -m venv ~/.venvs/tower-sprite-pipeline
source ~/.venvs/tower-sprite-pipeline/bin/activate

python -m pip install -r requirements.txt
python -B examples/build.py --check
```

### Tested environment

- Operating system: macOS 26.6.2
- Shell: /bin/zsh
- Python: 3.12.16
- Pillow: 12.3.0

### Gallery validation results

| Example | Dimensions | Frames | Timing | Playback |
|---|---|---|---|---|
| quarry-guardian | 1254 × 1254 | 8 | 100 ms | Loop |
| copperback-boar | 860 × 768 | 8 | 100 ms | Loop |
| zombie-sword | 1254 × 1254 | 8 | 150 ms | One play |
| wolf-bite | 216 × 231 | 8 | 150 ms | One play |

Validation command:

```bash
python -B examples/build.py --check
```

All four gallery examples passed validation on macOS.

## Install the skill in Codex

The checkout root contains `SKILL.md`. If you use the GitHub skill installer, select the repository root with `--path . --name tower-sprite-pipeline`. Restart Codex after installation and open a fresh chat. Test planning locally with `python -B scripts/generic_sprite_workflow.py plan --request "walk in eight directions"`. This should list eight independent clips.

For a new user-level installation, clone this repository directly into your user skills directory. Choose a separate path for experimenting if you already maintain an installed copy.

```powershell
$skillDirectory = Join-Path $env:USERPROFILE '.agents\skills\tower-sprite-pipeline'
if (Test-Path -LiteralPath $skillDirectory) {
    throw 'A skill with this name is already installed. Review it before updating.'
}
New-Item -ItemType Directory -Force -Path (Split-Path $skillDirectory) | Out-Null
git clone https://github.com/brayan-carlo/tower-sprite-pipeline.git $skillDirectory
```

Open Codex with the skill available, attach an isolated PNG and ask for one action and view. You can name `$tower-sprite-pipeline` explicitly. [Skill entry point](../SKILL.md)

## Update an existing installation

If your installation is a Git clone of this repository, open a terminal in the folder that contains `SKILL.md`. Check that the branch is `main`, the working tree is clean and `origin` points to this repository. Preserve any local edits before updating.

Para actualizar una copia instalada con Git, abrí una terminal en la carpeta que contiene `SKILL.md`. Comprobá que estés en `main`, que no haya cambios locales y que `origin` apunte a este repositorio. Guardá tus modificaciones antes de actualizar.

```sh
git status --short --branch
git remote get-url origin
git pull --ff-only origin main
```

For a ZIP installation, keep a backup outside the skills directory and install a fresh copy from [main](https://github.com/brayan-carlo/tower-sprite-pipeline/archive/refs/heads/main.zip). Restart Codex and open a new chat. [Verify the map tools](LIVING-MAPS.md).

Si instalaste con ZIP, guardá la versión anterior fuera del directorio de skills e instalá una copia nueva de [main](https://github.com/brayan-carlo/tower-sprite-pipeline/archive/refs/heads/main.zip). Dejá la carpeta con el nombre `tower-sprite-pipeline`. Reiniciá Codex y abrí un chat nuevo. [Probar las capas del mapa](LIVING-MAPS.md).

### Compare a non-Git installation

From a separate clone, run the following in PowerShell. Set `$installed` to the existing skill folder first. This reads the committed files and compares local content without installing, deleting or merging changes.

```powershell
$revision = git rev-parse HEAD
python -B scripts/compare_installation.py $installed . $revision
```

## Turret and Unity commands

From the repository root, `python -B scripts/turret_workflow.py --help` lists the layered build, demo and Unity export commands. The agent prepares the art layers and recipe from the supplied image, then uses that same package for previews and prefabs. [Authoring and review](../references/animated-turrets.md) · [Unity import and Play checks](../references/unity-turrets.md)

For development tests, install the legacy SDK outside an active Codex installation, using Node.js 22 or newer and the existing lockfile:

```sh
pnpm install --frozen-lockfile --ignore-scripts
python -m pip install -r requirements-3d.txt
python -B -m unittest discover -s scripts
node --test scripts/test_fal_sheet_transport.mjs scripts/test_fal_sheet_task_transport.mjs
```

PyYAML enables independent Unity serialization tests. Optional UnityYAMLMerge, UnityEngine references, Windows CLR tools and archived art fixtures enable additional cases. The historical raster tests also require their validated Python/Pillow decoder; set `TOWER_SPRITE_PYTHON_EXE` and `TOWER_SPRITE_PYTHON` to that interpreter. See the [validation record](VALIDATION.md) for the tested environment and skips.

## Local 3D character design

Start with the [sample walk](../examples/README.md#eight-direction-3d-walk). It needs the base requirements and runs without a provider, Blender or a graphics context. To generate other motion tracks from the repository root, run the following commands in your activated environment. Choose fresh output names.

```shell
python -B scripts/humanoid_actions.py punch punch.npz
python -B scripts/humanoid_actions.py attack strike.npz --variant IN --outcome resisted
python -B scripts/humanoid_actions.py death fall.npz --first R --knee-radius 11.6
```

Each NPZ contains motion tracks and events. The punch uses the supplied ogre profile. The strike and fall use the reference warrior. The example renderer is specific to the walk. To dress a character, fit the skeleton and mesh, adapt the equipment and supply a renderer for the chosen action. The model and face profiles are examples of how to reference your own files. The original character packages and Blender scenes are external.

For the optional [model and face tools](../references/humanoid-model-v2.md), install SciPy and ModernGL in the same environment.

```shell
python -m pip install -r requirements-3d.txt
```

The model renderer needs an OpenGL 3.3 context. Run Blender adapters inside Blender with its own Python. Check both profiles, the full turn and the final game camera. [Animation curves](../references/humanoid-3d.md) · [Face checks](../references/humanoid-face-v21.md) · [Action timing and sheet output](../references/humanoid-actions.md)

## Manus API v2

Choose Manus explicitly for a new video. To work with a clip you already own, attach the MP4 and its original PNG instead. Import requires FFmpeg and the base Python dependencies. It works without an API key, an embedded browser or a new provider task.

### Configure a named profile

1. Create a key in [Manus developer settings](https://manus.im/app#settings/developers) using your own account. Use the [Manus authentication guide](https://open.manus.im/docs/v2/authentication) for account access. Keep keys out of prompts, shell history, source files and issue reports.
2. Choose a profile name such as `nicolas`. Use letters, digits and underscores, beginning with a letter. Use separate OS accounts on a shared machine. Profiles within one Windows account share that account's access.
3. On Windows, open [configurar-manus-nicolas.cmd](../scripts/configurar-manus-nicolas.cmd) for the example profile, **or** run the commands below. Setup reads a hidden prompt and replaces any previous encrypted key for this profile. Windows DPAPI stores it under the current user's local application data. The helper also verifies the account.

```powershell
python -B scripts/manus_api.py setup --profile nicolas
python -B scripts/manus_api.py status --profile nicolas
python -B scripts/manus_api.py verify --profile nicolas
```

`status` works locally. `verify` calls [user.me](https://open.manus.im/docs/v2/user.me) without creating a video. On any platform, a secret manager can supply `MANUS_API_KEY_NICOLAS` to the Codex process. Substitute your profile name in uppercase. A saved Windows key takes priority for the same profile. The `default` profile uses `MANUS_API_KEY`. A missing named profile stops the request.

### Choose a generation or an import

For a new video, attach the character PNG and ask Codex to prepare a single view. For example, “Use Manus API with profile nicolas for one left-facing run. Show the required references and credit policy before submitting.” Check the source and grant permission for one variable-credit generation before submission. The skill sends the prepared references and prompt to Manus. It requests a private five-second clip. Availability, the returned model and actual usage can vary.

For an existing video, ask “Import this Manus MP4 with the original PNG. Work locally. Review eight poses, remove the gray background on a copy and center only the torso's X coordinate.” Keep the chosen MP4 and the run manifest. Reopen the same manifest to check progress or resume. Avoid duplicate submissions after a timeout.

### Check credit usage

The skill reports total credits when [task.detail](https://open.manus.im/docs/v2/task.detail) provides `credit_usage`. A missing amount remains unknown. There is no verified hard cap or guaranteed daily allowance for an individual generation. The FAL budget is separate. If a hard limit is required, import an existing clip or generate motion locally.

To check which credits were used, record daily, monthly and bonus balances before and after an isolated task, then reconcile the changes with the final usage entry. A balance reset or simultaneous task makes that split uncertain. Review the source frames and transitions before local cleanup. [Full CLI and review steps in Spanish](../references/manus-video.md)

## Use FAL for new motion

For prices only, use `python -B scripts/generic_sprite_workflow.py quote --request "walk left, quote only"`. Live quotes need price access. No image or job is required. A `QUOTE_PENDING` result means there is no verified estimate. “Sin FAL” keeps the whole request local. See the [request and budget rules](../references/generic-sprite-sheet-workflow.md#check-the-current-request-before-spending).

Set `FAL_KEY` in the account or process environment used by Codex. On Windows, use **Edit environment variables for your account**, then reopen the application to load the value. The workflow reads the process environment or the Windows user environment. Keep the key out of the repository, command arguments, issue bodies and chat messages.

Attach one of your own images or a [public source pose](../examples/README.md). An example request is “One downward hammer attack facing the camera, 8 frames at 150 ms. Quote it first. Keep the hammer in the same hand and preserve the pixel style.” For a sequence you can say “Camina de perfil, gira hacia mí y ataca”.

The agent records the quote and your authorized cap, reuses verified existing guides or clips when appropriate, and reviews the source motion before cleanup. Reopening the recorded job preserves its identity and allowance. Play the exported GIF at game size and inspect the contact, the grip and the loop or recovery. [Quality checks](STATUS.md) · [Budget and recovery](../references/task-budget-and-corrections.md)

New managed tasks default to a shared US$2 cap. Model selection may need the key to obtain current account pricing before it can create a run manifest. After secure key setup, repeat generation for the same target if no manifest was returned; resume an existing run only with its verified manifest.
