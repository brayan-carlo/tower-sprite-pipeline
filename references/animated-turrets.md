# Torretas animadas en ocho direcciones

Ante «dale vida a esta torre con arquero» o «que la ballesta siga al enemigo y recargue», partí del JPG o PNG y de las acciones solicitadas. Codex prepara las máscaras, vistas, puntos de salida y receta. Si el pedido es sólo ambiental, conservá la orientación original y entregá los ciclos solicitados. El paquete direccional se usa para el seguimiento y el combate. Para renderizar y revisar el paquete en local, usá Python 3.11 o posterior con Pillow y NumPy según `requirements.txt`.

## Colecciones de arte original

Si piden varias torretas nuevas, definí para cada una su silueta, lenguaje gráfico, material dominante, cabezal, adorno móvil y munición. Dibujá un original por diseño. Probá si se reconoce cada edificio al verlos juntos a escala de juego y si se distingue adónde apunta su parte móvil. Conservá cada lámina y sus piezas maestras con la receta. En la colección del Molino, el origami pliega las alas, una abeja vuela en ocho junto a la colmena y el carillón mueve el péndulo y las dos campanas por separado.

Si el cabezal es plano, podés dibujar en una misma lámina la base en perspectiva, el cabezal en planta apuntando a la derecha, el adorno y el proyectil. Dejá un espacio transparente alrededor de cada pieza. Revisá los cuatro contornos y medí el centro del soporte en la base, el centro del cabezal y el punto de salida real en su dibujo. Un componente vertical con caras distintas, como un arquero, sigue el proceso de vistas dibujadas de la sección siguiente.

El auxiliar `scripts/turret_planar.py` proyecta el cabezal en planta sobre la base. `register_head` recibe el ángulo que debía verse en pantalla y la proporción de profundidad de la cámara. Recupera el giro en el plano horizontal antes de aplicar esa perspectiva. `view.paint` dibuja la capa y `view.point` lleva el punto de salida al mismo cuadro, incluso durante la preparación y el retroceso. Probá un tiro diagonal y otro hacia el fondo, donde se ve más corto. Para un objeto de vuelo libre como la abeja, usá una pieza visible de la colmena cercana a su salida como referencia fija de revisión.

Elegí la escala de la munición por su forma. Una flecha alineada con el cabezal se acorta en las vistas del fondo. Una perla o una brasa redondeada mantienen su silueta con `ammo_scale` igual a 1 en las ocho vistas. Compará su última pose cargada con el primer cuadro de vuelo.

Mirá también el segundo cuadro de vuelo. Una gota puede aparecer en la punta correcta y acto seguido caer hacia un lado que contradice el dibujo. Si debe salir siguiendo el eje pintado, la receta actual usa `projectile.rotates: true` y el `ammo_angle` de la pose de suelta. Revisá el primer desplazamiento en un rumbo lateral y uno diagonal, con un blanco cerca del pie de la torre. Para una piedra que describe un arco y conserva su orientación visual, comprobá la subida desde la cazoleta.

En una entrega numerosa, juntá el reposo y un recorrido con un blanco visible en una vista de cerca que permita distinguir adornos pequeños. Conservá también los dos GIF individuales y la escena del mapa si se pidió Unity. Registrá las direcciones realmente visitadas, las sueltas y el movimiento de cada adorno en las imágenes decodificadas. La escena de conjunto permite revisar escala y profundidad.

## Del dibujo al movimiento

1. Guardá el original. Elegí la escala de la demo según los detalles que deben seguir legibles. Identificá dos rasgos propios del dibujo, la huella del edificio en el suelo, el pivote del ocupante o conjunto móvil, la iluminación y los elementos que quedan delante. Aislá el fondo claro de un JPG y revisá el contorno sobre claro y oscuro.
2. Reconstruí las zonas ocultas. Al quitar el arquero deben verse el interior de la torre y el parapeto. Al quitar un cabezal debe verse su apoyo fijo. Compará la vista original, una lateral y una trasera en un único lienzo antes de extenderlas a las ocho. Las caras deducidas de una sola foto son interpretación artística. Revisá el lado del carcaj, las sombras, la silueta y los materiales. El giro conserva el anclaje en lugar de volver a centrar cada imagen.
   Incluí también el rumbo opuesto a la vista original. Mirá las dos puntas al tamaño real que tendrán en el mapa. En el piloto del plumín, al girar 180° una punta ancha de latón se reducía a un hilo mientras la gota seguía en su sitio. Para una pieza así, dibujá el reverso y el espesor o reconstruí su volumen. Guardá un recorte de los dos rumbos con la pieza cargada. Si por perspectiva una pieza queda de canto, revisá también la transición por sus dos sectores vecinos.
3. Inventariá el ambiente al tamaño del juego. Recorré las caras del pedestal y el equipo, también en ballestas y catapultas. Para cada paño, llama o adorno identificá su material, dónde está sujeto, qué parte puede moverse y qué pasa por delante. Vinculá al pedido cada detalle que se va a animar. Si el usuario autoriza decoración, elegí materiales y heráldica del dibujo y ubicá las piezas donde se distingan de la munición y del brazo en las ocho vistas.
4. Revisá lista, suelta y final de recarga antes de completar los intermedios. En la ballesta comprobá la cuerda y el virote, en el arquero el contacto de ambas manos y la oclusión por el parapeto, y en la catapulta la unión del bastidor, el brazo y la cazoleta. Dibujá la munición aparte y señalá en cada pose el punto que ocupa su pivote. Si alguna vista queda cortada, ampliá el lienzo y trasladá juntos todas las capas y sus puntos.

### Cómo animar los detalles

Para un ocupante, un animal o un adorno que requiera video de fal, aislá su PNG y vinculá el objetivo a la imagen maestra de la torreta y al ID de la capa. Prepará ese clip con la selección de continuidad y el presupuesto compartido. Volvé a colocar las poses revisadas en su pista y comprobá el apoyo, el pivote y la oclusión por el parapeto a lo largo de cada par. Conservá las pistas que ya pasaron revisión y verificá el conjunto durante el giro y la recarga. [Generación de una capa aislada](living-backgrounds.md#generación-de-una-capa-aislada)

- Para un estandarte pintado en la base, extraé el paño con su emblema y restituí la madera o piedra descubierta. Separá la costura, argollas y herrajes fijos. Hacé que el movimiento crezca hacia la punta con un pequeño retardo entre pliegues. Conservá la masa de la tela y comprobá sus dos extremos para que no quede una segunda punta en el fondo. Para reutilizar el viento de los mapas, `render_wind(sprite, wind, index, count)` devuelve el recorte RGBA y su desplazamiento. Los dos extremos de `attachment_edge` y `root` y `tip` se expresan en el espacio del recorte. Al componer el PNG de la pista sumá el desplazamiento al origen de la tela. [Viento de los mapas](living-backgrounds.md)
- Una borla, una cinta y un estandarte expuestos a la misma brisa comparten dirección y ráfagas. Usá un único periodo de escena, con amplitud y retardo según el peso, la longitud y el anclaje de cada pieza. `EnvironmentWind.angle` y `wind_pressure`, en `scripts/background_environment.py`, permiten reutilizar el viento de los mapas. La dirección de la brisa se expresa en la escena y se conserva cuando gira el cabezal. Dibujá el reposo y el combate con el mismo instante ambiental para comprobar que iniciar un disparo conserva el avance de la ráfaga.
- Si se ve líquido en un depósito, identificá su superficie, las paredes del recipiente y lo que pasa por delante. Animá la ondulación y, cuando corresponda al material o al pedido, burbujas que ascienden y se disuelven. Usá una máscara interior que proteja vidrio, reflejos, aros, correas y herrajes. Al girar, el líquido sigue dentro del tarro. La ebullición requiere una causa en el diseño. Conservá el color, nivel medio y densidad del líquido de referencia.
- Para un fuego, fijá el pie de la llama y animá su silueta. En un farol, las barras del marco pasan por delante y la luz afecta sólo las superficies cercanas. Elegí un ritmo propio de la llama y otro para la tela. Compará el color del PNG ya compuesto con el GIF sobre el mismo fondo. La demo da peso en su paleta a las zonas marcadas en `moving` para conservar tonos pequeños, como la brasa entre muchos tonos de madera. Una torre con ocupante también puede respirar en las poses de reposo.
- Dibujá una sola secuencia de PNG por pista en el lienzo registrado. El reloj de escena la reproduce al apuntar, soltar, recargar o perder el objetivo. Revisá un cruce entre esos estados sin reiniciar el viento o la luz. La base mantiene el mismo apoyo durante toda la acción.

## Receta editable

`tower_turret_v1` usa coordenadas locales en píxeles con X hacia la derecha e Y hacia abajo. Los PNG de base, primer plano, ambiente y poses comparten el lienzo. El proyectil tiene su propio tamaño. Las rutas son relativas a la receta y usan barras normales.

| Campo | Qué debe contener |
| --- | --- |
| `schema`, `id`, `size` | Versión `tower_turret_v1`, identificador y par ancho/alto. |
| `ground`, `pivot` | Punto de apoyo para seguimiento y profundidad, y pivote gráfico común para registrar las ocho vistas. El giro está pintado en las poses. |
| `base`, `front` | PNG de la estructura fija y, cuando haga falta, PNG del parapeto u otras piezas que tapan al ocupante. |
| `ambient` | Lista ordenada de pistas con `id`, `plane` (`back` o `front`), `frame_ms` y lista de PNG en `frames`. El campo opcional `direction` limita la pista a uno de los ocho rumbos. Cuando cambia la vista se conserva el tiempo ambiental. Las pistas sin `direction` se dibujan en todas las vistas. Una lista vacía corresponde a un diseño que se quiere completamente quieto en reposo. |
| `ambient_review` | Para cada detalle ambiental a verificar, una entrada con `id`, `track`, `moving` y `anchor`. Las dos cajas se miden en píxeles nativos del lienzo como `[izquierda, arriba, derecha, abajo]`, con derecha y abajo excluidos. `track` identifica la pista que mueve ese detalle. Las recetas anteriores pueden omitir este campo. |
| `articulation_recipe` | Ruta opcional al JSON con las piezas, ejes, curvas y boca del cabezal. El horneado deja las poses y puntos de salida en `views` para el mismo reproductor de la demo y Unity. |
| `occlusion_review` | Cruces internos por verificar. Cada entrada indica `id`, el `track` que queda detrás, una `box` sobre el cruce y, opcionalmente, `window` sobre el vano. El elemento que cubre puede ser `front`, una pista fija de un cuadro designada con `occluder_track`, o el cabezal con `"occluder":"mechanism"`. Las cajas están en píxeles del lienzo. |
| `initial_direction`, `views` | Dirección inicial y ocho entradas en el orden horario de pantalla `e se s sw w nw n ne`. Cada entrada contiene las cuatro listas `ready`, `prepare`, `release` y `reload`. |
| `timing_ms` | Duración total en milisegundos de cada una de las cuatro fases. Las vistas comparten los tiempos. Para sostener una pose, se puede repetir su ruta. |
| Pose | `file` para el PNG móvil, `socket` para el punto local de acople o salida y `loaded` para indicar si se dibuja munición. `ammo_angle` opcional mide grados horarios desde +X. `ammo_scale` ajusta el largo local de la flecha en perspectiva. |
| `projectile` | PNG apuntando a +X en `file`, punto propio en `pivot` y booleano `rotates`. En una piedra se puede indicar una elevación gráfica en `arc_px`. |
| Escena de prueba | Los opcionales `demo_enemy` y `demo_ground` apuntan al PNG de un enemigo con transparencia y al PNG del terreno. |
| `source` | El empaquetado registra la ruta relativa del JPG o PNG original en `file` y su huella en `sha256`. La validación contrasta los bytes conservados. |

Por defecto, una transición perceptible cambia al menos dos píxeles nativos en ocho niveles o más de algún canal RGB. Podés ajustar `min_pixels` y `min_delta` en una observación cuando el tamaño o el material lo requieren. Elegí la zona sobre el gesto que debe leerse y confirmalo al reproducir el GIF a escala real.

En la ballesta de 192 × 202 px, esta observación cubre la punta del blasón y un fragmento de tela sujeto a la viga. En otra imagen se vuelven a medir las dos zonas.

```json
{"id":"blason-con-cornamenta","track":"estandarte-blason","moving":[48,159,69,173],"anchor":[51,131,56,135]}
```

El compositor pinta base, ambiente trasero, pose, munición acoplada, primer plano y ambiente delantero. La primera pose de `release` aporta la salida y todas las poses de esa fase llevan `loaded: false`. El vuelo tiene su propio reloj. El blanco puede cambiar de sector durante la preparación o la recarga. El reloj conserva la fase al cambiar de vista y avanza por sectores vecinos con un margen angular. Si el blanco desaparece durante la preparación, se cancela la suelta. A partir de la suelta, el vuelo conserva su destino y la torreta completa la recarga.

## Construcción y reproducción

Si la entrega se va a cargar en Unity, usá estas mismas recetas como entrada del exportador de prefabs. [Paquete y escena de Unity](unity-turrets.md)

Desde la raíz de la skill, empaquetá el original y la receta preparada por el agente. El primer comando verifica las capas y publica los archivos referenciados junto con los bytes originales y su SHA-256. Usá un destino nuevo para cada revisión. También podés reproducir directamente un directorio editable con un manifiesto llamado `torreta.json`.

```text
python -B scripts/turret_workflow.py build original.jpg editables/receta.json entrega/ballesta
python -B scripts/turret_workflow.py validate entrega/ballesta
python -B scripts/turret_workflow.py demo entrega/ballesta entrega/ballesta/demo
python -B scripts/turret_workflow.py review-ambient entrega/ballesta entrega/ballesta/demo
```

La demo genera `reposo.gif`, `combate.gif` y `recorrido.json`. Este último asocia cada cuadro con tiempo, vista, fase, posición del enemigo y vuelos activos. Con `ambient_review`, la demo reabre los dos GIF antes de publicarlos y guarda el resultado por detalle en `ambiente.json`. `review-ambient` permite volver a comprobar los archivos que efectivamente recibió el usuario. Un fallo identifica el detalle que necesita revisión.

Para probar otro recorrido desde Python, cargá el paquete con `load_package` de `turret_workflow`, creá `CombatClock(paquete.spec)` y pasá a `advance(tiempo_ms, blanco_en)` una función que devuelva los pies del enemigo en píxeles locales o `None` si se pierde. `compose_tower` compone la torre a partir de la dirección, fase, tiempo transcurrido en esa fase y reloj ambiental.

## Aceptación

Comprobá cada pose distinta de cada fase activa y cada cuadro ambiental aplicable en la dirección que se dibuja. Una selección explícita de la receta limita las poses. Para pistas globales revisá las ocho direcciones. Los cruces requieren que la pista y el oclusor estén activos juntos. Sin muestras aplicables, la revisión queda pendiente. Si la receta exige repetición infinita, verificá que el GIF incluya ese contador.

Cuando la receta incluye `occlusion_review`, la revisión automática examina
cada cuadro ambiental en todas las fases: una pista direccional se comprueba
en su rumbo activo y una global en las ocho vistas. Las `poses` explícitas
conservan su selección. Sólo cuentan cruces donde estén activos tanto el
detalle como su oclusor; sin muestras aplicables no puede aprobar. La misma
comprobación bloquea la exportación si el detalle se pinta por delante de un
poste que debería taparlo. Conservá las recetas anteriores y corregí el orden
de capas en una nueva entrega si esta revisión detecta una oclusión omitida.

- Reabrí la entrega y reproducí ambos GIF a cadencia normal. Revisá la huella quieta, las ocho direcciones en ambos sentidos y un cruce real por delante y por detrás. En `recorrido.json`, una intersección positiva en `overlap_pixels` identifica cuadros donde las siluetas coinciden. Comprobá el orden visual en el GIF.
- Seguí la última pose cargada, la primera pose de suelta y el comienzo de recarga. La munición debe salir una sola vez desde el punto visible y seguir su vuelo aunque el objetivo se aparte. Probá un salto de tiempo que cruce la suelta, una pérdida justo antes y otra después.
- En **cada torre** con ambiente solicitado, elegí una caja pequeña sobre el borde libre, la llama o la luz, y otra sobre una zona visible de su costura, marco o soporte. Si una pista anima tres banderines, declaralos por separado. Revisá tres vueltas en reposo, el empalme y el mismo detalle mientras la torre gira y recarga. Confirmá que los cambios se leen a tamaño de juego, que el soporte permanece firme y que el enemigo, el cabezal o una segunda pista no explican el movimiento medido. Si hay visor con otra codificación, reproducí también esa copia.
- Conservá el clip observado, anotá torre, vista, cuadro o tramo, comentario del usuario, evidencia, cambio y resultado técnico. Para una corrección local, contrastá además poses, munición y capas ajenas con la última entrega. La aprobación artística la da el usuario al verlo en su juego.

En un adorno unido al cabezal, horneá una pista ambiental por rumbo y declaralo en `direction`. Separalo de las poses de ataque para que conserve su ciclo durante la preparación, suelta y recarga. Para una observación automática de reposo usá la pista de `initial_direction`, que es la vista mostrada en ese GIF. Comprobá además los demás rumbos durante el recorrido y el cruce detrás de cualquier pieza móvil. Para dos telas con viento común compará sus desplazamientos respecto a cada anclaje, compensando el pequeño retardo declarado. Registrá un recorte del tarro y otro de ambos adornos en los mismos instantes.

Comprobá también el empalme del GIF exportado: su duración debe permitir cerrar todos los ciclos ambientales visibles. Ajustá el periodo del gesto nuevo o la duración de la vista previa sin alterar los tiempos de combate aprobados. El líquido y el fuego conservan ritmos propios; compartir brisa no significa igualar todos los periodos. Si la paleta revela halos variables de una capa sobre un soporte fijo, corregí esa capa y verificá que se conserve su parte visible; no desplaces la caja de control para ocultar el defecto.

### Aprendizaje de la ballesta y la catapulta

En la primera entrega, los 20 cuadros de reposo tanto de la ballesta como de la catapulta daban una sola imagen distinta. El giro y las sueltas pasaban sus pruebas. El usuario detectó que el estandarte de la ballesta quedaba fijo también durante el combate y pidió más vida en la catapulta. Este caso originó el inventario por adorno, la separación de paño y soporte y la revisión de las dos exportaciones por región. Al recibir otra observación, incorporá el criterio que pueda reutilizarse y conservá la evidencia particular con la entrega que lo motivó.

La corrección de la ballesta separó el paño con cornamenta y cuatro cintas, con un control por borde. En la catapulta se aprovechó el faldón original para un pendón y se añadió un farol con llama y reflejo local. La primera revisión detectó un píxel inestable en la costura y pérdida de ámbar al exportar. Fijar la costura después del remuestreo y muestrear el color de los detalles sobre el fondo final resolvió ambos defectos. Conservá estas comprobaciones cuando combines adornos pequeños con mecanismos de muchas poses.

<a id="articulacion-por-piezas"></a>

## Articulación por piezas

En el primer lote de diez torretas el usuario veía al cabezal encogerse y agrandarse. La animación anterior aplicaba una deformación al dibujo entero. Para una corrección así, inmovilizá el rumbo y la cámara. Identificá qué hace el trabajo, dónde apoya, qué recibe el impulso y qué vuelve a su posición. Mirá lista, máxima preparación, contacto o suelta y recuperación. Esas poses tienen que leerse por el movimiento relativo de las partes.

En la Grulla, el primer pliegue arrastra al segundo y la cola se abre. En el Carillón, el martillo llega a una de las púas y retrocede mientras vibra el diapasón. En la Fragua, las dos mordazas se abren sobre sus pernos para dejar pasar al percutor. Una corredera puede bastar cuando representa el mecanismo real. Conservá la longitud de las piezas rígidas, el centro del eje y el volumen del soporte. La perspectiva puede acortar la silueta al cambiar de rumbo. Para papel, vidrio, cobre o tejido elegí el retardo, la amplitud y el retorno propios del material. Un ocupante con volumen y vistas distintas necesita dibujos de esas vistas.

### Preparar el editable

El auxiliar de articulación usa Python 3.11+, Pillow y NumPy. Partí del cabezal maestro mirando a +X sobre transparencia. En la receta de articulación se usan las coordenadas del PNG original, medidas como fracciones de ancho y alto. Los PNG de las piezas y la restauración comparten ese lienzo.

Al comenzar desde un PNG plano, prepará una carpeta de autoría con el original, la base restaurada, las capas de ambiente, el cabezal maestro y la munición. En su `torreta.json` indicá el lienzo, apoyo, pivote, tiempos, dirección inicial y rutas de estas capas. Podés registrar el original con su huella en `source`. En este primer paso se puede omitir `views`. El comando `articulate` genera las ocho vistas y comprueba el paquete completo antes de publicarlo. Para corregir un pivote o la boca en un paquete existente, editá su rig y volvé a hornear a otro directorio. El horneador lee los originales aunque los cuadros anteriores hayan quedado desactualizados.

| Campo de la receta de articulación | Uso |
| --- | --- |
| `registration` | `head` apunta al PNG maestro desde la carpeta de la torreta. `width` es el ancho en píxeles del cabezal registrado, `pivot` es su buje normalizado y `depth` el factor de proyección del plano horizontal. `thickness` da espesor al canto y `spherical` conserva la silueta de la munición redonda. |
| `parts`, `draw` | Cada pieza declara `id`, `pivot` y una `mask` o un polígono `poly`. Una `texture` RGBA registrada puede restaurar la parte extraída o agregar una pieza nueva. Las máscaras se aplican en el orden de `parts`. `core` conserva el dibujo restante. `draw` incluye todas las piezas y `core`, desde el fondo. `core_underpaint` repone material bajo el núcleo. |
| `parent`, `axis` | El padre de una pieza transmite su movimiento a los hijos. Por defecto es `core`. Una bisagra oblicua usa un eje local de tres componentes. El pivote se coloca sobre la costura, el perno o el carril dibujado. |
| `phases` | En `ready`, `prepare`, `release` y `reload` indicá `frames` y las `curves` por pieza. Por ejemplo, `"martillo.yaw": [0,-20,8,0]`. Los valores van equidistantes o como pares `[tiempo_0_a_1, valor]`. `yaw`, `flap`, `pitch` y `hinge` son grados. `dx`, `dy` y `lift` son traslaciones en fracciones del ancho del cabezal. Los milisegundos siguen en la receta de la torreta. |
| `socket`, `feed`, `loaded` | `socket` identifica la pieza que sostiene la munición y el punto `xy` sobre ella. Si se ve la alimentación durante la recarga, `feed.from` marca el origen y las claves de fase interpolan el avance hasta la boca. Cada fase puede dar un booleano `loaded` por cuadro. En la última preparación cargada y en la primera suelta, la munición debe alcanzar el punto local de la boca sobre esa pieza. El proyectil independiente nace en la posición que ocupa la boca en el cuadro de suelta. Una cazoleta móvil o un cambio de sector pueden cambiar sus coordenadas de pantalla entre cuadros. |
| `witnesses` | Antes de animar, señalá en el dibujo cada gesto pedido. Cada punto tiene `part`, `xy` y `label`. Con `"expect":"moving"` debe leerse el movimiento de esa articulación. Con `"expect":"fixed"` el punto debe permanecer sobre su apoyo aunque la pieza gire. Para un gesto de combate registrá también `phases` con las fases en las que esperás verlo. |

Por ejemplo, un martillo que golpea al soltar y su perno fijo pueden pertenecer a la misma pieza. Las coordenadas se miden en el PNG de cada diseño.

```json
[
  {"part":"martillo","xy":[0.75,0.26],"label":"pomo en la suelta","expect":"moving","phases":["release"]},
  {"part":"martillo","xy":[0.50,0.50],"label":"centro del perno","expect":"fixed"}
]
```

```text
python -B scripts/turret_workflow.py articulate autor/grulla autor/grulla/rig.json revision/grulla
python -B scripts/turret_workflow.py review-articulation revision/grulla --art-scale 0.4
python -B scripts/turret_workflow.py demo revision/grulla revision/clips-grulla
```

Usá la escala real de la escena en el segundo comando. La revisión contrasta cada PNG de pose con su rig en las ocho vistas. Después inmoviliza una articulación cada vez y compara los píxeles alrededor de su punto en el compuesto. El informe identifica pieza, vista, fase, cuadro y píxeles visibles. Cada punto marcado como móvil debe demostrar su propio movimiento. Si lista varias fases, alcanza con verlo en una de ellas. Para comprobar dos gestos por separado, nombrá uno por fase. Una suelta de un solo cuadro se compara con el final de la preparación. Los apoyos se miden durante todo el ciclo.

Las recetas anteriores sin `expect` conservan sus puntos como observaciones. Al revisarlas, agregá la intención del artista a los gestos y apoyos que importan. En un paquete que declara `articulation_recipe`, la demo aplica la comprobación sobre el lienzo nativo y Unity la repite al `art_scale` de la escena antes de publicar. Para vistas dibujadas a mano, revisá igualmente las posiciones y la lectura del gesto sobre los PNG y los GIF. Reproducí siempre la acción a velocidad normal. Inspeccioná el canto al quedar de perfil, las uniones y la continuidad entre la suelta y la recarga.

### Movimiento dentro de la arquitectura

En Carillón de Medianoche las campanas habían quedado delante de las jambas. Al poner el arco en el primer plano, vimos que tapaba las puntas del diapasón que sobresalen del techo cuando apunta al sur. El orden correcto para este edificio es base, campanas y péndulo, jambas y arcos, diapasón y munición. Para el marco entre dos niveles usá una pista trasera de un solo PNG después de las pistas del interior. Conservá transparentes los vanos y hacé oscilar cada campana sobre su yugo, con el badajo retrasado. En la Fragua, en cambio, el borde de la puerta es primer plano respecto al fuego. En Vitral, el rubí cuelga bajo el techo y su cordón desaparece detrás del ala cuando esta cruza su recorrido.

```text
python -B scripts/turret_workflow.py review-occlusion revision/carillon
```

Situá `box` donde el contorno móvil efectivamente entra detrás del pilar y `window` donde vuelve a verse. El control recompone la escena con y sin esa pista sobre claro y oscuro. Por defecto muestrea las cuatro fases. Si el cruce del equipo exterior se ve sólo en poses concretas, indicá una pose de cruce y otra de paso libre en `poses`. Cada entrada identifica `direction`, `phase` y `frame` contado desde 1. Registrá los dos órdenes del Carillón por separado. Una prueba debe poner la jamba delante de la campana y otra debe poner el diapasón delante de la jamba. La demo y la exportación para Unity comprueban los cruces declarados. Volvé a mirar los GIF decodificados en los extremos del arco para detectar un píxel de halo o una sujeción que titila al cuantizar la paleta.

## Apoyo del ocupante y revisión de piezas

Antes de generar vistas, marcá las dos botas y el piso sobre el maestro. Rechazá un torso cortado por la línea del suelo. Si un parapeto tapa una pierna, anotá el contorno exacto y comprobá que el muro delantero esté por delante de ella. Al agrandar el lienzo, sumá al pivote de la base el desplazamiento del dibujo. Superponé antes y después en el mapa a escala de juego. `turret_detail_review.check_support` comprueba dos observaciones y un desvío máximo de medio píxel. La lectura del dibujo corresponde al revisor.

Usá un estudio externo con `scripts/turret_detail_review.py controles.json --crops NUEVA` o agregá `--details controles.json --crops NUEVA` a `turret_workflow.py review-articulation` para cotejar además el PNG con la pose ya horneada. En este segundo caso cada entrada lleva `binding` con vista, fase e índice desde cero. Las rutas son relativas al estudio. Declarar los controles es opcional.

```json
{"poses":[{"pose":13,"binding":{"view":"e","phase":"release","index":0},"layer":"mecanismo.png","loaded":false,
"rigid":{"master":"cruz.png","matrix":[1,0,0,1,0,0],"points":{"mano1":[22,32,3],"mano2":[42,32,3],"norte":[32,10,3],"sur":[32,54,3],"este":[54,32,3],"oeste":[10,32,3]},"tolerance":1,"visible":"visibilidad.png"},
"overlap":{"box":[8,4,11,11],"min_alpha":250,"layers":["abrazadera.png"]},
"glove":{"box":[10,3,14,11],"r_gt":145,"r_minus_b_gt":49,"a_gt":128}}]}
```

- Tomá del buje la matriz directa de PlanarView en orden a, b, c, d, tx, ty. Usá radios de muestreo en destino. La referencia usa bicúbico a 2× y reducción Lanczos. La máscara L binaria blanca identifica zonas observables. Una zona tapada queda sin medir. Revisá por pose, agarre y extremo el error RGB medio de 0 a 255 y la pérdida de cobertura. Elegí la tolerancia según la iluminación real.
- Para el encastre, medí la unión RGBA previa al fondo en una caja interior declarada opaca. Revisá el primer hueco y extendé la pieza bajo la abrazadera. La caja excluye sus bordes derecho e inferior.
- Conservá máscaras separadas para el puño cargado y vacío. En la suelta compará las muestras candidatas en el recorte a 6× con la cuerda, hebilla y piel. Ajustá los límites al equipo. Un color compatible es un aviso y exige inspección.
