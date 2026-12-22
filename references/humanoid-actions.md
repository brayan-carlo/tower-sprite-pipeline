# Animaciones 3D locales para humanoides y sprites 2D

Para modelado, texturas o revisión desde varios ángulos usá [Modelo 3D V2](humanoid-model-v2.md). Antes de exportar una acción nueva, medí la extensión de todas las acciones del personaje. Conservá el mismo pivote por dirección y verificá el cambio de rumbo en el motor. El visor V2 presenta fotogramas de prueba por separado.

Cuando el usuario está eligiendo el método, ofrecé crear las poses sobre un esqueleto 3D y renderizarlas en las direcciones del juego. Si ya pidió 3D, seguí por acá. Este recorrido no usa FAL. Un PNG fija el diseño. Para obtener imágenes del personaje hacen falta una malla, materiales y un esqueleto ajustado. Si falta el modelo, distinguí la prueba de movimiento con huesos de la reconstrucción visual. Conservá el dibujo, las guías aceptadas y las acciones anteriores. Trabajá sobre copias.

## Elegir el movimiento

- **Marcha.** Ciclo con apoyo alternado, longitud de paso y avance separados. Ajustá el [perfil anatómico](humanoid-3d.md) al cuerpo, la carga y la mano del arma. La [coordinación automática](humanoid-3d.md#automatic-weight-transfer-and-shoulders) incluye la [estabilización de cabeza y cuello](humanoid-3d.md#head-stabilization). Revisá `walk_review`, su apartado `headBalance` y la malla aunque el pedido sólo diga «caminar». Para el ogro usá `--profile assets/examples/humanoid-3d/ogro.json`. Reservá `preserve` para movimientos que haya que reproducir sin cambios.
- **Ataque sin arma.** Para el ogro, usá el [puñetazo de derecha](#punetazo) desde su marcha ajustada. Si es otro personaje, medí sus proporciones y la posición del puño antes de trasladar el gesto.
- **Ataque con arma.** Corte diagonal de espada en el último paso. Elegí el pie adelantado, la distancia y si encuentra resistencia. Usá una pasada con salida a guardia. Para un martillo, una lanza u otro equipo, identificá su superficie activa y prepará el gesto correspondiente antes de usarlo.
- **Muerte.** Si pide «caer de rodillas cuando la salud llegue a 0», usá una pasada con dos apoyos sucesivos, torso vencido, cabeza baja y pose final sostenida. Es una variante de muerte. Arrodillarse para rezar, descansar o recibir una orden no implica morir.
- **Otro movimiento.** Si hay un clip del usuario o una referencia local reutilizable, adaptá su esqueleto, tiempo y contactos al personaje. Definí si es cíclico, su primer y último apoyo y qué evento activa o interrumpe el movimiento. El generador incluido cubre los ejemplos de arriba. Un salto, un giro o una caída lateral requieren sus propias trayectorias.

## Generar curvas editables

Desde la raíz de la skill, con Python, NumPy y Blender disponibles, elegí sólo las acciones solicitadas. Los ejemplos de PowerShell usan una carpeta temporal nueva. El archivo NPZ contiene matrices anatómicas globales en centímetros. Leé la frecuencia de cada clip en `fps`. El guerrero usa 60 Hz y el ogro usa 50 Hz. El índice cero corresponde al cuadro 1 de Blender.

```powershell
$out = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $out
python -B scripts/humanoid_actions.py walk "$out/marcha.npz" --profile assets/examples/humanoid-3d/guerrero-v31.json
python -B scripts/humanoid_actions.py punch "$out/punetazo.npz"
python -B scripts/humanoid_actions.py attack "$out/corte.npz" --variant IN --outcome resisted
python -B scripts/humanoid_actions.py attack "$out/aire.npz" --variant IN --outcome air
python -B scripts/humanoid_actions.py death "$out/caida.npz" --first R --knee-radius 11.6
blender -b --factory-startup --python-exit-code 1 --python scripts/humanoid_blender.py -- "$out/caida.npz" "$out/caida.blend"
```

La última línea crea y reabre un esqueleto de referencia de 33 huesos. Cambiá las rutas para las otras acciones. Para un personaje vestido, usá [skinning y el adaptador](humanoid-3d.md#movement-and-retargeting) con los ejes y matrices de reposo del personaje. Agregá una pista por accesorio, pieza de ropa y hueso adicional. Aplicá `humanoid_blender.bake(rig, nombre, pistas, loop=False, events=eventos)` al ataque y a la muerte. Sólo la marcha lleva cierre cíclico. Guardá la copia, reabrila y controlá huesos, manos, superficies de apoyo y malla también entre cuadros. En el archivo genérico, `travel_cm` guarda el avance por separado. Aplicalo una sola vez en el mundo o en el motor.

<a id="punetazo"></a>
### Puñetazo del ogro

El comando `punch` prepara la marcha ajustada y aplica [el cruzado de derecha](../scripts/humanoid_punch.py). Produce curvas para el adaptador de 28 huesos del ogro, con sus accesorios. Conservá el orden `order`, las matrices de reposo `bind` y la pista `skin`. El esqueleto genérico de 33 huesos usa otra pose de reposo. El saco y el escenario se preparan aparte.

- El ataque empieza en el cuadro 32 de la marcha a 50 Hz y conserva cuatro poses de entrada. El último paso planta el pie izquierdo en el cuadro 32 del ataque. Comprobá el apoyo en coordenadas del mundo al sumar una sola vez el avance `travel_cm` hacia −Y. El talón derecho se levanta sobre el antepié fijo.
- Revisá la carga en el cuadro 26, el impulso de cadera y hombro en el 36, el contacto en el 44 y la vuelta a guardia desde el 79. Mirá también a medio cuadro la torsión de muñeca, la flexión del codo y la separación entre brazal y cara. El puño tiene que frenar contra el blanco antes de volver a guardia.
- Para un saco suspendido ubicá el cuero en la superficie de los nudillos de la malla deformada. Comprobá que no lleguen antes el pulgar o el brazal. En la primera prueba el brazal ocultaba la cara. Bajar el trayecto y girar el antebrazo despejó la expresión. Se verificó el contacto de los cuadros 44 a 46 en Blender. Al separarse, la inercia y la gravedad gobiernan el saco independientemente del brazo.
- Para la V1.1, medí el avance del nudillo en el mundo antes y después del contacto. En la V1 el puño frenaba demasiado pronto y el codo seguía extendiéndose. El control de la V1.1 conserva el cuadro de impacto, deja que el codo ceda desde ese momento y carga la rodilla izquierda al recuperar. El desplazamiento vertical del mismo nudillo entre los cuadros 44 y 46 pasó de 9,6 a 0,9 cm. Comprobá que el puño cerrado quede separado del bíceps y del deltoides del mismo brazo durante toda la acción, incluidos los medios cuadros. Ajustá el límite suave del codo en función de la malla.
- El adaptador del saco toma la componente de velocidad de aproximación normal a la superficie, en m/s, en el primer contacto. `bag_swing` devuelve ángulos en radianes a 50 Hz. Para el saco de prueba se eligieron 1,60 m de longitud efectiva, amortiguación de 0,86 y transferencia de 0,22. Son ajustes de animación. La malla del saco debe ceder sólo en el cuero junto al nudillo y recuperar su forma mientras el saco oscila libremente. Mantené fijos el anclaje y la superficie de reposo al comparar. No traslades el hundimiento a los aros ni a la cadena.
- Para el sprite de esta prueba, pasá `ticks=humanoid_punch.SHEET_TICKS` a `export_sheet` con la malla del ogro sin el saco. Son 32 poses en 94 intervalos de 20 ms. La celda de índice 16 coincide con el tick 43. Conservá `durationMs`, `rootPx` y `loop=false`. La prueba SE conserva las celdas de 192 px, el pivote (96, 154), la densidad de 0,625 px/cm y la elevación de 26° de la marcha. Verificá el salto de la novena celda de la marcha a la primera del ataque. Revisá el PNG y JSON decodificados antes de integrar.

### Corte y respuesta al impacto

[La plantilla](../assets/examples/humanoid-3d/corte-v12.npz) conserva las curvas de la V1.2 del Guerrero y la salida al aire de la V1.1. Usa las proporciones de `Body()`, con espada en la mano derecha y escudo en el antebrazo izquierdo. Incluye el movimiento del equipo y curvas de giro y compresión del blanco para la rama con resistencia. La geometría y la textura del personaje o el blanco quedan fuera de la plantilla. Se mantiene la [licencia de la referencia local de Quaternius](../assets/examples/humanoid-3d/License.txt). Para otros cuerpos, ajustá el esqueleto, empuñadura, alcance y contactos antes de renderizar.

- IN, DN, IC y DC combinan pie izquierdo o derecho con paso normal o corto. `choose_attack(cuadro_marcha, distancia_cm)` devuelve la variante y el índice de entrada desde el ciclo de 62 cuadros. La referencia cubre 180–210 cm y cambia de paso en 198,49 cm. Fuera de ese rango hay que reposicionar al actor o ajustar la trayectoria.
- La aproximación ocupa los primeros 30 intervalos. El último paso comienza en el cuadro 31, el apoyo en el 62 y el alcance en el 72. Ambas ramas coinciden hasta ese instante. Si el motor confirma contacto con un blanco resistente, continuá con `resisted`. En caso de fallo usá `air`. El clip no determina el daño ni busca enemigos.
- [Comprobá la orientación del filo](humanoid-3d.md#rigid-weapons-in-a-3d-attack) con el [perfil del equipo](../assets/examples/humanoid-3d/equipo-guerrero.json), el avance y la malla real. Compará el frenado, la flexión de codo y el apoyo frontal entre 62 y 94. Verificá que la punta y el filo no atraviesen el blanco y que el escudo permanezca ligado al antebrazo.

### Salud y muerte

La clase `Life` de [humanoid_actions.py](../scripts/humanoid_actions.py) sirve para ensayar la lógica por personaje. Usá una instancia por aparición, con la salud real inicial. El cambio se dispara una vez al pasar de salud positiva a cero o menos. Al reaparecer, creá una nueva instancia con salud positiva.

```python
from humanoid_actions import Life
actor = Life(25)
assert actor.update(8) is None
assert actor.update(-3) == 'death'
assert actor.update(0) is None
assert not actor.can_play('attack')
```

Procesá ese cruce antes de resolver el daño saliente del mismo cuadro. Cancelá los impactos pendientes y conservá los que ya ocurrieron. Mantené el rumbo y usá el origen actual del actor. La caída de pie sirve para una entrada en reposo. Para interrumpir una marcha o un corte, usá la transición desde la pose actual. El estado terminal sostiene la última pose y bloquea órdenes hasta la reaparición. La integración y el comportamiento al cargar una partida dependen del motor.

`--first R` apoya primero la derecha y `--first L` la izquierda. Ajustá `--knee-radius` a la distancia en centímetros entre el centro de la rodilla y el exterior de la rodillera apoyada. Los 11,6 cm son específicos de la prueba equipada del Guerrero. Revisá los cuadros 33, 36 y 91, la estabilidad de los dedos de los pies, ambos contactos, la caída tardía de la cabeza y el asentamiento de la capa. Una rodillera rígida puede necesitar orientación propia al apoyar. Medí también los puntos más bajos de arma, escudo, correas y tela.

<a id="interrupcion-dinamica"></a>
### Interrumpir la marcha o el ataque al morir

El [adaptador dinámico](../scripts/humanoid_transition.py) usa el Guerrero V3.3 y el corte V1.2 con su equipo original. Conservá las 39 matrices de deformación en el orden de `pose()` a 60 Hz y el avance en centímetros por separado. Para usar otro humanoide, volvé a ajustar longitudes, apoyos, tiempos de marcha, contacto del arma y vestuario. Las medidas de este guerrero están ligadas a su armadura.

Con los scripts de la skill y la fuente del personaje en la ruta de Python, inicializá una vez el adaptador y una instancia de salud por aparición. `v33` y `v12` son las carpetas locales de las dos entregas, de tipo `Path`. Verificá sus manifiestos antes de cargar las curvas.

```python
import numpy as np
from paso import pose
from humanoid_actions import Life
from humanoid_transition import GuerreroTransition

adaptador = GuerreroTransition(pose())
vida = Life(100)
clips = {'walk': (np.load(v33 / 'control/Marcha_V31.npy'), np.arange(62)*140/60)}
with np.load(v12 / 'datos/movimiento.npz') as archivo:
    for variante in ('IN', 'DN', 'IC', 'DC'):
        clips[variante] = (archivo[variante], archivo['avance_' + variante])

# Ejemplo de una actualización con salud letal en el cuadro 70 del corte.
accion, cuadro, salud = 'IN', 70, 0
salida = adaptador.on_health(vida, salud, *clips[accion], accion, cuadro - 1)
if salida is not None:
    matrices, info = salida
    assert np.array_equal(matrices[0], clips[accion][0][cuadro - 1])
```

- Pasá el índice desde cero. `on_health` actualiza `Life` y entrega una sola caída. Si el motor ya consumió el cruce, llamá una vez a `interrupt(matrices_origen, avance, accion, indice)`. El motor debe descartar el impacto si `info['cancelPendingHit']` es verdadero. En esta prueba la muerte tiene prioridad al coincidir con el cuadro 72 del corte.
- El primer cuadro de salida ya es el del cruce. Usalo una vez. La traslación posterior viene incluida respecto del origen en ese instante. Detené el avance anterior. Al reconstruir una marcha que vuelve al inicio, acumulá 140 × 62 / 60 cm por ciclo. Una hoja con menos cuadros requiere recuperar el tiempo original antes de elegir la entrada.
- `lead` identifica el apoyo y `firstKnee` la primera rodilla. La pierna en el aire termina su recorrido o se recoge según la fase. Conservá la velocidad de la pelvis, el giro del brazo y la posición de la mano sobre el arma. Los eventos `knee_I` y `knee_D` registran los contactos. `settled` marca la pose final. Exportá sin bucle mediante `tracks` y `bake`, sumando a los eventos la duración de cualquier tramo anterior incluido.
- Probá los dos apoyos, espada en alto, descenso, contacto y recuperación. Compará antes y después del cruce a velocidad normal y lenta, en 3/4 y del lado del arma. Revisá a medio cuadro las punteras sobre la malla. En un pie móvil corregí sólo el hundimiento vertical de cada muestra. La fijación de punteras del ejemplo en reposo presupone otro apoyo.
- Corré `python -B scripts/test_humanoid_transition.py -v`. Las pruebas sin malla usan la [pose de reposo](../assets/examples/humanoid-3d/guerrero-rest.json) y las curvas anatómicas de ejemplo. La revisión de tela, contactos de superficie y silueta requiere la escena y los materiales del personaje.

#### Control visual aceptable del Guerrero

El usuario calificó la caída dinámica V1 desde marcha y corte como de «nivel aceptable». Conservá la entrega local `Guerrero-Caida-Dinamica` como referencia para futuras revisiones de ese movimiento. La valoración se limita a esta prueba. El modelo, las texturas, el visor y las curvas completas del personaje se conservan junto a las entregas del proyecto.

Compará las entradas en 3/4 y del lado de la espada a velocidad real y lenta. Los cuadros se cuentan desde 1.

| Marcha | Corte | Qué conservar |
| --- | --- | --- |
| 22 | 70 | El pie en avance busca apoyo y la hoja continúa por inercia. La primera rodilla llega a los 650 ms en marcha y a los 533 ms durante el corte. |
| 10 | 60 | El peso cede sobre el apoyo existente y el codo acompaña el descenso de la espada desde arriba. |
| 53 | 83 | La marcha cambia de rodilla inicial y el golpe ya registrado se conserva durante la recuperación. |

Para repetir el control sin buscar las dos escenas de origen, verificá el manifiesto de la entrega y usá su `fuente/clips.npz` con las claves `walk`, `IN`, `DN`, `IC` y `DC` y sus respectivos `avance_`. La pose de reposo viene también en la skill. Desde la entrega, `python -B fuente/probar.py walk 22` y `python -B fuente/probar.py IN 70` reproducen la versión de referencia. Para evaluar cambios, cargá los mismos datos con el adaptador **instalado** y contrastá los eventos con `Control.json` y la imagen con `Comparacion.mp4` y `Detalle.mp4`. Mantené el original intacto. El visor cubre 189 entradas de marcha y corte IN. Las 570 entradas del control técnico incluyen las cuatro variantes del corte.

### Aplicar a la malla del Guerrero

El [adaptador del Guerrero](../scripts/humanoid_guerrero.py) usa la pose de reposo de la entrega local V3.3. El usuario conserva el modelo y los materiales por separado. Sobre una copia de la escena, con la carpeta de fuentes de confianza de ese personaje y los scripts de la skill en la ruta de Python de Blender, usá lo siguiente. `rig` es la armadura de 49 huesos de la V3.3 y `datos` es el diccionario del NPZ de muerte con radio de 11,6 cm.

```python
import json
from paso import pose
from humanoid_blender import bake, pin_toe_midpoints
from humanoid_guerrero import death_skin, tracks
base = pose()
matrices = death_skin(datos, base)
accion = bake(rig, 'Muerte_Rodillas', tracks(matrices, base), loop=False,
              events=json.loads(str(datos['events'])))
pin_toe_midpoints(rig, accion, datos, {'R':('Pie.D','Puntera.D'), 'L':('Pie.I','Puntera.I')})
```

Configurá la escena a 60 fps del cuadro 1 al 97. El adaptador conserva la mano del arma, la orientación de ambas rodilleras, el faldón y los siete tramos de capa. En la prueba, los dedos bajaban entre las claves del tobillo. La corrección de medios cuadros sólo corresponde a pies con punteras fijas. Verificá el contacto sobre la malla reabierta. El ajuste depende de esta armadura y este vestuario.

Para conservar las piezas secundarias de los otros clips del mismo Guerrero usá las matrices originales en el orden de `pose()`. En la entrega V3.3 la marcha se encuentra en `control/Marcha_V31.npy`. En la V1.2 los movimientos de ataque están en `datos/movimiento.npz` y `datos/v11-movimiento.npz`, por variante. Los desplazamientos llevan el prefijo `avance_`. Verificá el manifiesto de cada entrega. Si sólo se dispone de la skill, se pueden generar las curvas del esqueleto de referencia y adaptar luego el vestuario a la malla disponible.

## Proyectar para el juego

Usá [humanoid_sheets.export_sheet](../scripts/humanoid_sheets.py) con una función de render ortográfico que reciba `tick, azimut, elevacion, tamano, pixeles_por_cm, pivote` y devuelva una celda RGBA de la malla en ese instante, sin desplazamiento horizontal del mundo. El personaje, el blanco, las sombras y el fondo deben poder revisarse por separado. Si el motor aplica el avance, no lo dibujes también dentro de la celda.

```python
import numpy as np
from humanoid_sheets import export_sheet
with np.load(archivo_npz, allow_pickle=False) as src:
    datos = dict(src)
export_sheet(datos, render_personaje, carpeta_nueva, 'SO', elevation=26,
             size=192, pixels_per_cm=.625, pivot=(96,154))
```

El ejemplo usa la diagonal sudoeste y una elevación de prueba. La cámara y la escala se miden contra el mapa de destino. Mantenelas en todas las acciones. Renderizá S, SO, O, NO, N, NE, E y SE por separado cuando se pidan ocho direcciones. Reflejar una vista cambiaría de mano el arma. Separá carpetas por variante y resultado. Los ejemplos muestrean 16 poses de marcha, 48 de ataque y 32 de muerte con tiempos variables. Se conservan los eventos, el pivote, el avance y la duración. Usá `ticks` para otra selección o para conservar todas las muestras.

Reproducí el PNG decodificado con el JSON a la escala de juego. Verificá entrada, fin, contactos y transiciones. Indicá si la revisión se hizo en el visor, en Blender o en el motor. Registrá la evidencia sin dar por aprobada la apariencia. Para repetir los controles sin red ejecutá `python -B scripts/test_humanoid_actions.py -v` y los controles de marcha y equipo de la guía anatómica.
