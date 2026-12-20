# Build your first animated map · Animar tu primer mapa

![The beacon pulses above the foreground railing at the lunar outpost](../assets/examples/puesto-lunar/ambiente.gif)

The lunar outpost is a 256 × 144 example with an eight-second loop. Watch the beacon above the walkway. Its six brightness levels are packed into the scene, while the foreground railing has a separate transparent layer. The playing character can cross behind the metal and show through the gaps. [Source image](../assets/examples/puesto-lunar/reposo.png) · [Editable recipe](../assets/examples/puesto-lunar/receta.json)

El puesto lunar mide 256 × 144 píxeles y su ciclo dura ocho segundos. La baliza usa seis niveles de brillo. La baranda tiene su propia capa con transparencia para que un personaje pueda pasar detrás del metal y verse por los huecos.

For an initial Codex installation, clone this repository into the skill directory. Para la primera instalación en Codex, clona el repositorio en la carpeta de la skill. [Installation guide](INSTALL.md)

## Rebuild the example · Reconstruir el ejemplo

Use Python 3.12 with the packages in the repository requirements and FFmpeg on your PATH. You can also set `TOWER_SPRITE_FFMPEG_EXE` to the full path of your FFmpeg executable. Run the following from the repository root. Choose a fresh output directory for each build.

Usa Python 3.12 con las dependencias del repositorio y FFmpeg en el PATH. También puedes indicar la ruta completa de FFmpeg mediante `TOWER_SPRITE_FFMPEG_EXE`. Ejecuta estos comandos desde la raíz del repositorio. Elige una carpeta de salida nueva en cada ejecución.

```sh
python -m pip install -r requirements.txt
ffmpeg -version
python -B scripts/background_scene.py assets/examples/puesto-lunar/reposo.png assets/examples/puesto-lunar/receta.json ../lunar-demo --approved --require-isolation
python -B scripts/background_isolation.py ../lunar-demo --controls assets/examples/puesto-lunar/receta.json --output ../lunar-isolation
python -B scripts/background_motion_review.py ../lunar-demo --output ../lunar-review.json
```

Open `../lunar-demo/ambiente.gif`. The package also contains `fondo.png`, the PNGs in `capas/`, and `escena.json` with layer order, timing and positions. Use the character’s foot position and the railing’s `ground_y` for depth sorting. The local renderer works without a provider account.

Abre `../lunar-demo/ambiente.gif`. Para llevarlo al juego usa `fondo.png`, las imágenes de `capas/` y las posiciones y tiempos de `escena.json`. Compara la altura de los pies del personaje con `ground_y` de la baranda para decidir cuál dibujar delante. El render local funciona sin cuenta de proveedor.

## Animate your own art · Animar otro mapa

In Codex, attach a static PNG or JPEG and describe a force, the material it affects and what you want to keep still. You can also ask for a new map in a particular style. The skill proposes the motions and prepares a recipe, masks and foreground cutouts. The command above renders an approved recipe.

En Codex, adjunta una imagen y prueba con «el río corre bajo el puente hacia la izquierda, las ramas finas del sauce reciben la misma brisa y el tronco queda firme». Puedes pedir un encuentro por separado, por ejemplo «haz que una libélula se pose en un junco». El GIF con el encuentro y el bucle ambiental comparten la misma escena. [Viento, corrientes y encuentros](../references/environmental-coherence.md) · [Cómo ordenar actores y capas](../references/living-backgrounds.md) · [Creación y revisión de mapas](../references/layered-map-production.md)
