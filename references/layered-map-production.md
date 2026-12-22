# Creación de mapas por capas

Cuando el usuario pida varios mapas, elige una mecánica visual reconocible para cada uno. Un estandarte que recibe una ráfaga, una rueda movida por el canal y una corriente de lava dan lecturas distintas incluso a tamaño de juego. Si el encargo incluye revisión autónoma, registra qué prueba pasó cada mapa y qué defectos corregiste antes de aprobarlo técnicamente.

Para convertir el terreno y su receta en capas y GIF, usa el [comando de construcción y el ejemplo de cruce con un actor](living-backgrounds.md#construcción-y-reproducción).

En cada mapa jugable con elementos que se puedan apagar, designá los grupos desde el boceto. Guardá el terreno despejado antes de agregar edificios, sombras y velos de niebla. Para cada grupo, reservá una referencia con el resto de la escena visible. Aplicá la [prueba de aislamiento](living-backgrounds.md#capas-que-se-pueden-ocultar) con `--require-isolation` antes de preparar la entrega.

## Arte y terreno jugable

Prepara una [ficha de hábitat, fuerzas y organismos](environmental-coherence.md) por mapa. Vincula cada marca de la captura al objeto o tramo en píxeles nativos. En un lote con vida ambiental, selecciona un encuentro concreto por hábitat y dibuja sus poses al tamaño en que se verá junto a los edificios o el camino.

Si el encargo utiliza fal, anima cada ser o elemento ambiental desde su PNG aislado. Conserva la ruta y el reloj del encuentro en la receta, el anclaje del material y las capas de oclusión. Comprueba cada transición del clip antes de insertar sus poses. [Generación de una capa aislada](living-backgrounds.md#generación-de-una-capa-aislada)

1. Compón una calzada continua con entradas, curvas y salidas legibles. Reserva espacio en sus márgenes para elementos que puedan tapar al personaje. Conserva la imagen de origen.
2. Si el mapa se crea desde cero, prepara un terreno limpio y objetos RGBA con la misma perspectiva, paleta, dirección de luz y grosor de trazo. Genera cada estilo a partir de su propia referencia. Selecciona el tamaño de los objetos por comparación con la arquitectura y la anchura del camino. Guarda una estampa de reposo que muestre la composición completa.
3. Inspecciona también los elementos que ya aparecían pintados en el terreno. Un pretil de puente o el aro de una máquina pueden sobresalir sobre el recorrido. Extrae la silueta que corresponda y restaura lo que tapaba. Comprueba el reposo con el original y el fondo despejado con la pieza oculta.
4. Mira el alfa de un recorte sobre un color de contraste después de ajustarlo a la resolución del juego. Una imagen RGBA puede conservar velo en los huecos o dejar que un personaje se vea a través de piedra. Verifica los sólidos y las aberturas por separado. En pintura, conserva los píxeles suavizados del contorno al recuperar el núcleo opaco. En pixel art, conserva los recortes duros cuando así se dibujó el original.
5. En una baranda oblicua, sitúa las bases sobre la pendiente manteniendo verticales los postes. Separa los tramos cuando cambie la cota de los pies. Un cruce por debajo de un arco y otro delante del mismo apoyo proporcionan referencias claras.

## Movimiento según el estilo

| Material o técnica | Cómo prepararlo y qué mirar |
|---|---|
| Papel recortado | Conserva los bordes y el espesor de las piezas. Anima las hojas o el paño sobre su apoyo. Mantén las sombras de contacto bajo las bases. |
| Xilografía | Conserva los bordes tallados y los planos de tinta. En el paño separa cordel, trabillas y tejido. Comprueba que la misma ráfaga llegue a diferentes alturas de la tela y a las ramas. |
| Acuarela y mecanismos | Para una rueda en perspectiva, localiza el cubo, las dos caras y la elipse visible. Los radios deben llegar al eje. Reconstruye el área vista entre palas y respeta el orden entre rueda y agua. Revisa piedras, orillas y otros obstáculos en la máscara de corriente. |
| Pixel art | Decide la rejilla al tamaño de juego. Si la referencia ya tiene una rejilla coherente, consérvala. Si es una imagen grande con grupos irregulares, compara reducción por área y por vecino más cercano a tamaño nativo. Reserva colores para las superficies pequeñas y brillantes. Amplía el resultado con múltiplos enteros y vecino más cercano. |
| Pintura con luz propia | Sigue las láminas del hongo, la veta de la lava o la superficie luminosa. Haz viajar la luz por esa forma y vigila piedras y caminos próximos. Las motas aparecen y se apagan antes de volver a su origen. |

Cuando el movimiento tenga fases dibujadas, guarda los PNG con el mismo lienzo y origen. Deja transparente lo que deba revelar el juego. Para una secuencia de tres poses en una superficie del terreno, la entrada de receta puede tomar esta forma.

```json
{
  "id": "brasa",
  "kind": "scenery",
  "plane": "terrain",
  "origin": [40, 24],
  "poses": ["brasa/0.png", "brasa/1.png", "brasa/2.png"],
  "pose_cycles": 2
}
```

En una orilla pintada, un reflejo turquesa puede pertenecer a una roca mojada. Traza la superficie sólida completa y conserva sus brillos. Superpón al original el área recorrida por el efecto durante toda la vuelta. Sigue cada orilla hasta el borde del mapa, incluidas las puntas de piedra que quedan cortadas por el encuadre. Para bordes irregulares puedes reducir el área del polígono con una máscara de grises mediante `water.mask_image`. Comprueba al menos una muestra fija sobre la roca y otra móvil en el agua contigua.

En un efecto de luz recortado, inspecciona los cuatro bordes del alfa. Si un borde interior corta tejido luminoso, amplía el recorte hasta abarcarlo y lleva el pulso a cero al abandonar la silueta. Comprueba los píxeles a ambos lados de la antigua costura en el GIF. Un recorte que termina en el límite real del mapa puede conservar luz hasta ese límite.

## Aprobación de un lote

- Volvé a abrir el paquete de cada mapa y repetí los controles con la receta. Revisá visualmente el fondo, los grupos ocultos por separado y juntos, y la composición restaurada. Si quedan restos, corregí los editables, reconstruí y volvé a medir. Una revisión sin controles queda pendiente.

- Reproduce cada GIF durante tres vueltas a su cadencia real. Observa a escala de juego cada movimiento anunciado. Examina el empalme del último cuadro al primero junto con los pasos interiores.
- Sigue dos detalles en cada tramo de corriente y comprueba el cruce de una pieza mecánica delante de la caída. Revisa cada copa y cada grupo de la familia inventariada, incluidos los extremos del cuadro. Comprueba suelo, nieve, orillas y herrajes a lo largo de todo el ciclo.
- En un encuentro, revisa acercamiento, contacto, salida y silencio entre apariciones con el reloj del juego. Oculta el evento y compara con el ambiente de control. Guarda un fotograma de un cruce por detrás y otro de visibilidad por delante o por un hueco.
- Contrasta las capas móviles con el GIF decodificado. Un efecto grande puede ocultar la pérdida de otro pequeño al reducir la paleta. Cuando dos efectos compartan los mismos píxeles, inspecciona la zona por separado. Conserva el color de referencia en las capas PNG.
- Prueba con un personaje en el compositor público. Conserva las coordenadas del recorrido y una muestra donde desaparece tras el sólido, otra donde se ve por un hueco y otra delante del apoyo. Distingue la Y de los pies de la esquina del sprite.
- Extrae los editables del archivo que recibirá el usuario, reconstruye en un directorio nuevo y compara cronograma, capas y GIF. Entrega la estampa, el paquete jugable y la receta con rutas relativas.
- Registra por mapa el defecto observado, la corrección y el resultado de la nueva prueba. Marca la aprobación técnica para el artefacto verificado y consigna aparte la integración con el personaje y el motor del usuario.

El siguiente comando revisa el GIF entregado contra su composición PNG, cuadro a cuadro y por capa. Necesita Pillow y NumPy.

```sh
python scripts/background_motion_review.py mapa/juego --output mapa/qa/movimiento-capas.json
```

Lee `status` en el JSON. `passed` confirma las comprobaciones automáticas. En `review`, inspecciona las capas que comparten todos sus cambios con otra. `failed` identifica un fallo de movimiento, tiempos o estabilidad que requiere corrección. El informe conserva las huellas del GIF y del manifiesto. Después de corregir, usa la misma paleta, vuelve a comprobar el paquete final y regenera cualquier demostración que dependa de él.

## Calzada y reconstrucción portátil

Si se incluyen puestos fijos, revisá cada apoyo con la máscara de calzada y la huella de la base a tamaño nativo. Usá la posición y el pivote de la receta, en píxeles desde arriba a la izquierda. Pasá a `scripts/map_footprint.py CALZADA.png BASE.png posicion.json` un JSON como el siguiente.

```json
{"position":[15,30],"pivot":[5,4],"threshold":128,"tolerance":0,"path":[[23,0],[23,30],[23,63]],"radius":10}
```

El origen es posición menos pivote. Cada alfa debe ser estrictamente mayor que el umbral. La tolerancia en píxeles requiere una decisión explícita para invasiones deliberadas. Se rechazan recortes de la base. Con eje y radio se calculan distancia mínima al recorrido e intervalos cubiertos por longitud de arco en píxeles. Omití ambos cuando el integrador no haya facilitado el alcance. Si la posición de receta incluye escalado, prepará las máscaras y el pivote ya transformados con ese mismo filtro.

Para un paquete reproducible, guardá el árbol `herramientas/tower-sprite-pipeline/scripts/` dentro de la entrega. Incluí la licencia que corresponda, dependencias y versiones del intérprete usadas, ruedas locales cuando esté permitida su distribución, recetas, recursos con rutas relativas y un manifiesto de huellas. Revisá licencias del arte y las dependencias antes de distribuirlas. Conservá los módulos importados también en rutas opcionales. Colocá el directorio de reconstrucción fuera de la herramienta, por ejemplo `reconstruido/` junto a `herramientas/`. Extraé el ZIP en otra raíz y reconstruí desde allí con las dependencias locales, sin PYTHONPATH apuntando a la instalación. Compará inventario y SHA-256 de todos los archivos de escena. La prueba `test_review_controls.ReviewControls.test_real_rebuild_from_portable_zip` usa un mapa sintético de seis cuadros. Conservá la protección contra salidas bajo la skill.
