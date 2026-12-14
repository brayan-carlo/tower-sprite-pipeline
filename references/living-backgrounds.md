# Fondos animados para mapas de juego

Ante una petición como «dale vida a este fondo», inspecciona la imagen completa a su tamaño original y los detalles que podrían moverse. Identifica materiales, perspectiva, contraste y tamaño de trazo. Propón movimientos visibles y zonas protegidas en términos del dibujo. Por ejemplo, agua que avanza junto al muelle, braseros a distinto ritmo y ramas que flexionan desde la bifurcación. Para un patio seco con una bandera, propón viento en la tela. Si no identificas un elemento móvil, consulta qué efecto quiere añadir el usuario. Espera aceptación o ajustes antes de renderizar. Una aceptación ya dada para esa composición sigue siendo válida.

## Preparar el encargo

Usa la [lectura ambiental por planos](environmental-coherence.md) para inventariar el hábitat, las fuerzas y los apoyos, incluso en revisiones de mapas existentes. Conserva el GIF aprobado, su paleta y las anotaciones alineadas. La ficha indicará la respuesta de los objetos visibles y qué partes quedan en reposo.

Si el usuario encarga crear los mapas y delega las pruebas, correcciones y aprobación técnica, ejecuta ese ciclo sobre cada mapa. Usa [Creación de mapas por capas](layered-map-production.md) para preparar arte original, conservar los rasgos de cada estilo y revisar la entrega reconstruida.

Conserva el original y prepara el material de trabajo fuera de la instalación y del proyecto de juego. Usa un PNG o JPEG estático. La cámara y el tamaño son los del original interpretado con su orientación EXIF. El agente prepara las máscaras a resolución nativa, el orden de superposición y los puntos de apoyo. Por defecto usa 100 pasos de 80 ms, ajustables según el encargo. Ordena las capas de atrás hacia delante.

Prepara un JSON con una lista `layers`. Cada elemento tiene un identificador único `id` con letras minúsculas ASCII, dígitos, guion o guion bajo, un `kind` y los parámetros del movimiento. Usa `water` para el agua y protege las orillas y todos los objetos en primer plano. Para `wind`, selecciona material existente, fija el anclaje y comprueba el fondo descubierto al flexionarlo. Comparte la dirección del viento entre materiales y varía la fase. Para `fire`, ancla cada llama al combustible y protege su soporte. Revisa siempre los límites de influencia sobre las zonas vecinas.

Cuando el usuario pida vida ambiental o animales, prepara una variante opcional. Una petición abierta de vida ambiental permite elegir la especie por hábitat. Una petición específica fija la especie y la acción. Reutiliza sprites suministrados o prepara arte en el estilo, escala y perspectiva originales. Para una posada, dibuja el apoyo y la transición al vuelo. Para un cruce, usa una entrada y una salida visibles u oclusión natural. El [manifiesto de encuentros](environmental-coherence.md#encuentros-con-reloj-propio) separa las poses, el recorrido y el reloj del ambiente. Las recetas anteriores con capas de tipo `fauna` conservan su variante y sus parámetros.

### Leer el viento y la profundidad del dibujo

Recorre los dos bordes de cada camino como si avanzara un enemigo. Localiza qué copas, portones, muros, lápidas y verjas se proyectan sobre él y dónde toca el suelo cada objeto. Usa una captura marcada para ubicar la observación y extrae siempre los píxeles del original. Revisa todas las zonas que señaló el usuario. Si un objeto está pintado en el fondo, sepáralo por su silueta y reconstruye el terreno que oculta con textura del mismo plano. Conserva el alfa de los huecos entre barrotes, puntas y ramas. Divide verjas oblicuas o curvas en tramos donde cambie la profundidad. Un árbol al borde de un sendero puede necesitar superposición con actores aunque sus raíces estén fuera del sendero.

Para un estandarte, separa tela, argollas y travesaño. Fija el borde sujeto y comprueba que un pliegue llegue al extremo libre con retraso. Para los árboles, elige siluetas continuas desde un apoyo hasta la copa en cada plano visible. Mantén firmes las raíces y la madera gruesa. Aumenta la flexión hacia las ramas ligeras, con algo de retraso y caída. Comparte dirección y ráfaga entre objetos. Ajusta peso, amplitud y fase según material, distancia y exposición. Comprueba el resultado a escala de juego. Si sólo se mueven unas puntas aisladas y el bosque se lee inmóvil, revisa la selección de copas y los extremos del movimiento.

Si cuelga tela de una barra, oculta primero la capa de tela. En la capa de soporte deben verse la barra, las argollas, el poste y el fondo que queda detrás. Si queda una franja de paño, transfiérela al recorte móvil antes de ajustar el viento. Sigue la inclinación real de la costura de un extremo al otro. Examina también los desgarros del dobladillo y distingue por su continuidad qué tiras pertenecen a la tela y cuáles al poste.

### Campos de la receta

| Tipo | Geometría nativa | Movimiento |
|---|---|---|
| `water` | `mask` delimita el agua en píxeles [x,y]. `holes` excluye polígonos. Para una orilla irregular, combina el polígono con `mask_image`, un PNG de grises del tamaño del mapa y con ruta relativa a la receta. El blanco permite movimiento y el negro protege el dibujo. | `amplitude_px`, `cycles`, `phase`, `feather_px`. |
| `wind` | `mask` contiene la silueta que se flexiona. `anchor` es su unión fija, `bend_from` el extremo móvil y `clean_offset` el desplazamiento a una muestra del fondo descubierto. | `sway_px`, `cycles`, `phase`, `feather_px`. Comparar el anclaje y los bordes tras el desplazamiento. |
| `scenery` | `image` es un recorte RGBA y `origin` sitúa su esquina en el mapa. `underlay` restaura el suelo oculto en el mismo rectángulo. `plane` es `terrain` o `foreground`. Cada elemento de `foreground` lleva `ground_y` en píxeles del mapa. | Sin `wind` el recorte es estático. `wind.material` acepta `cloth` o `wood`. `root` y `tip` son puntos **locales al recorte**. `direction` es un vector de pantalla. `amplitude_px` es positiva, `weight` va de 0 a 1 (más alto, más pesado), `cycles` es un entero positivo y `phase` está en vueltas. |
| `scenery` con `poses` | Una secuencia de al menos dos PNG RGBA relativos a la receta sustituye a `image` y `wind`. Todos comparten tamaño, origen y pivote. El lienzo puede incluir fases totalmente transparentes. | `pose_cycles` indica las vueltas de esa secuencia por ciclo del mapa, una por defecto. Reserva al menos `len(poses) × pose_cycles` pasos. Sirve para mecanismos, lava en una rejilla de píxeles y emisiones locales de luz. |
| `fire` | `anchor` es la base de la llama; `source_mask` delimita el fuego pintado y `clean_offset` selecciona una muestra vecina para reconstruirlo. | `width`, `height`, `glow_radius`, `cycles`, `phase`. Elegir los colores del material original. |
| `fauna` | `sprites` contiene rutas relativas de poses PNG transparentes con pivote común. `path` traza el recorrido en píxeles. | `active` delimita el intervalo de aparición entre 0 y 1; `flap_cycles` controla las repeticiones de las poses durante ese intervalo. `scale` fija el tamaño. |

Para una nueva tela suspendida, define `wind.attachment_edge` con dos puntos locales del borde cosido, incluso si es horizontal. Sitúa `root` en ese borde y `tip` hacia el extremo libre. Por ejemplo, en un recorte de 50 × 100 con una barra inclinada se podrían medir `"attachment_edge": [[8, 7], [38, 17]], "root": [23, 12], "tip": [23, 93]`. Usa los puntos de tu dibujo. El movimiento se calcula a partir de la costura a cada lado. Una ráfaga alcanza primero el tercio alto, luego el cuerpo y por último el dobladillo. Una receta anterior que sólo contenga `root` y `tip` conserva su movimiento al reconstruirla.

Usa `scenery` para material recortado que se deforma y para cualquier elemento que deba tapar enemigos. Un estandarte y su soporte pueden compartir `ground_y`. A igual cota se conserva su orden de receta. El terreno que revela una animación es una reconstrucción visual. Cuando se solapen varios recortes, prepara sus restauraciones a partir del mismo terreno despejado. Compruébalo con todas las piezas ocultas y en sus posiciones extremas. Si hay que recuperar terreno transparente, añade `underlay_mask`, un PNG monocanal del tamaño del recorte. El blanco repone incluso un píxel con alfa cero. Todas las rutas de trabajo son relativas a la receta.

En el nivel superior, `fauna_variant` nombra la variante del GIF (p. ej. `cuervos`). El valor predeterminado es `fauna`. Los nuevos mapas con `scenery` guardan su paleta en `paleta.png`. Para conservar el color en una revisión, copia ese PNG de 16 × 16 junto a la receta y asígnale su ruta en `palette`. Si el fondo tiene transparencia, su composición PNG conserva el alfa. La previsualización GIF usa un fondo negro.

## Construcción y reproducción

Desde la raíz de la skill, usa Python con Pillow, NumPy y FFmpeg. El [ejemplo del puesto lunar](../README.md#animate-a-game-map) incluye el arte y una receta ejecutable para comprobar la instalación.

```text
python -B scripts/background_scene.py original.png receta.json directorio-nuevo --approved
```

Añade `--fauna-requested` al compilar una receta que contenga capas de tipo `fauna`. Un encuentro opcional se declara en el campo superior `events` de la receta aprobada. `--frames` y `--frame-ms` controlan el ciclo. Elige un destino nuevo para una revisión y conserva la entrega aprobada. El exportador busca el FFmpeg externo mediante la resolución habitual de la skill.

Para reproducir el paquete, abre `escena.json`, dibuja `fondo.png` y, para cada paso, superpón los PNG RGBA en `order` ascendente. Las rutas son relativas al paquete y las coordenadas `x,y` indican la esquina superior izquierda del recorte en píxeles del mapa. Una entrada nula representa ausencia. Repite después de `frames × frame_ms` milisegundos. El ambiente incluye las capas `static` y `loop`. Dibuja las capas `event` cuando se active la fauna.

En paquetes `tower_background_v2`, dibuja primero el terreno. Intercala después los objetos `foreground` y los enemigos según su contacto con el suelo, de menor a mayor Y desde arriba. Usa `ground_y` para el objeto y la Y de los **pies** para el enemigo. A igual altura se dibuja el enemigo delante. Pinta al final la fauna aérea. Si el evento está desactivado, el ambiente sigue su propio reloj. Para probar un personaje con el compositor de referencia, inicia Python desde la carpeta `scripts/` de la skill o añade esa carpeta a la ruta de módulos.

```python
from background_export import Actor, compose_frame, load_scene

scene = load_scene(package_dir)
enemy = Actor(sprite_rgba, (left, top), feet_y)
frame = compose_frame(scene, frame_index, include_fauna=False, actors=[enemy])
```

## Generación de una capa aislada

Para animar con fal un animal, un adorno o una pieza móvil, conserva la imagen completa de referencia y un PNG aislado del elemento. La tarea comparte presupuesto con las demás capas. Asocia el objetivo al SHA-256 del PNG y a `requirements.background_layer_scope`, obtenido con `background_provider.layer_scope(map_path, layer_id)`. Pasa a `prepare` el mapa, la capa, el objetivo, el registro de la tarea, la orientación, la descripción y el directorio externo. Para el aleteo de un ave existe el perfil `fly`. Para otra especie, un paño o una pieza, declara `action` y `motion` con `subject`, dos referencias visibles en `anchors` y tres fases en `phases`.

```python
from background_provider import prepare

result = prepare({**options, "strategy": "continuity"})
```

Para una acción que termina, como un impacto o una recarga, incluye `loop=False` en las opciones de la capa y describe su pose final en la última fase. Para un ambiente repetitivo, `loop=True` mantiene el cierre del ciclo. Comprueba la transición final en el contexto del mapa o la torreta.

Para una capa nueva, omitir `strategy` también elige el modelo mediante los precios vigentes y el saldo compartido. En una prueba con transporte simulado, pásalo mediante `prepare(options, transport=transport)`. Cuando exista un manifiesto, consulta el importe de video y limpieza con `quote(run_manifest)`. `start` permite un intento de generación para esa capa. Una operación pendiente se retoma con `resume` sobre el mismo manifiesto. Un envío incierto conserva su reserva y sólo puede retomarse si se recupera su identificador.

Reproduce el clip a la cadencia de juego y usa `review_raw` para documentar cada par seleccionado, incluido el cierre del bucle. Sigue la unión del ala con el tórax, la costura del paño o el eje de la pieza a través de ambas poses. Usa `select_frames` si el mismo clip contiene una transición mejor. Tras la limpieza, devuelve los PNG al origen y plano de su capa, conserva las demás pistas y comprueba cómo el animal aparece o queda oculto al componerlo con los sólidos del mapa. [Selección de modelos](generic-sprite-sheet-workflow.md#model-selection-for-new-motion) · [Revisión de transiciones](lateral-action-review.md#reviewing-adjacent-frames)

## Revisión

Verificá en el GIF decodificado que la fauna solicitada siga visible frente al ambiente sin fauna. El agua, las hojas u otros cambios de fondo no cuentan como movimiento de un ave ausente. Tanto la revisión independiente como la exportación comprueban la visibilidad y la repetición infinita cuando la receta la pide.

En mapas con transparencia, las capas ambientales marcadas `blend=source-atop` colorean la superficie existente. Para reproducirlas, mezclar los canales RGB usando el alfa del recorte como peso y conservar el alfa del destino. Para las demás capas se usa la composición alfa normal. El fondo totalmente transparente sigue dejando ver el juego por debajo.

Comprueba tres vueltas a cadencia normal, la transición del último paso al primero, los bordes del agua cuando la haya, los anclajes y los contornos que se descubren. Compara el exterior de las máscaras con la base PNG. Si se exportó una variante con fauna, coteja los dos GIF decodificados fuera de su recorrido. Conserva el fondo y las capas PNG como referencia de color. Registra el tramo revisado, el hallazgo y la corrección. Al cambiar una capa, comprueba las que el usuario ya aprobó. Distingue revisión técnica, aceptación artística y uso probado en el juego.

Prueba los caminos con un personaje animado desde el paquete exportado. Comprueba que desaparezca detrás de una superficie maciza, se vea a través de los huecos y pase por delante al adelantar los pies. Para verjas escalonadas, comprueba cada cambio de profundidad. Guarda un cruce legible y las coordenadas de una muestra visible y otra oculta. Para el viento, compara la posición del anclaje y el recorrido del extremo durante el ciclo completo. Mira también la unión final a inicial y las superficies descubiertas en los dos extremos. Registra por plano qué se percibe a tamaño de juego, junto con la observación del usuario y la corrección verificada. Incorpora las reglas generalizables a esta guía y las regresiones reproducibles a las pruebas de la skill.

Cuando se revise una tela, sigue en el GIF decodificado un borde o pliegue identificable en el tercio alto, otro en el centro y otro en el bajo. Mide el recorrido en píxeles nativos y observa en qué orden llega la cresta. Mide cada tercio desde la costura a su propia altura. Revisa el clip a velocidad normal junto a la versión anterior y comprueba los herrajes en todos los cuadros. Conserva la paleta de control y compara las dos entregas por fuera del área que ocupa y descubre el paño.
