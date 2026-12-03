# Interpretar un ambiente animado

## De la imagen a la ficha

Lee el arte a tamaño de juego y prepara una ficha breve. Describe el hábitat y la luz que sí se ven. Marca como inferencia el viento, la temperatura u otra condición deducida del dibujo. En cada plano registra el material o la familia, el elemento móvil, la fuerza que lo impulsa, su apoyo y la superficie que queda protegida. Incluye grupos parcialmente ocultos y los que corta el encuadre. Un plano nevado puede quedar completamente quieto.

En una corrección, guarda la estampa y el GIF aprobados con su paleta. Alinea la captura marcada con varios puntos fijos del original, descontando márgenes y escala del visor. Conserva las marcas como referencia en coordenadas nativas. Traza las máscaras sobre el arte limpio. Delimita el barrido completo de las siluetas y la superficie que descubrirán antes de comparar una revisión. Usa los elementos que el usuario dio por buenos como controles.

## Viento, agua y peso

- Traduce «hacia la izquierda» en un vector de pantalla, con X a la derecha e Y hacia abajo. En el nivel superior de la receta, `"environment":{"wind":{"direction":[-1,0],"intensity":0.5,"cycles":1}}` fija una dirección, intensidad de 0 a 1 y número entero de ráfagas por ciclo para los recortes expuestos. Con intensidad cero permanecen en reposo. Las recetas antiguas conservan su movimiento local al omitir este campo.
- Mide anclaje, alcance y peso en cada recorte. Mantén quietos troncos gruesos y coronas cargadas de nieve. En un sauce pueden ceder varios grupos de ramas desde distintas alturas. La misma ráfaga llega a ambos lados del mapa, con distinta amplitud según distancia, material y abrigo. En una tela, sigue el pliegue desde el borde realmente cosido por el cuerpo hasta el bajo. Conserva la barra y los herrajes.
- Decide si el agua está quieta, corre o cae. En un río traza los puntos de `current.path` en coordenadas del mapa, de aguas arriba a aguas abajo. Crea un tramo nuevo en cada bifurcación y conserva una trayectoria a cada lado del puente. Si el usuario cambia la dirección, reordena los puntos del tramo, revisa su empalme en la confluencia y vuelve a comprobar dos marcas de superficie. El viento tiene su propio control.
- En una capa `kind: water`, `current.travel_px` regula el avance de la textura. Cada entrada opcional de `current.foam` tiene `offset_px` longitudinal y `cross_px` lateral y puede recibir `length_px`, `width_px`, `color` RGB y `opacity`. Los tiempos salen de `cycles` y `phase` de esa capa. Por ejemplo, un tramo puede usar `"current":{"path":[[20,12],[45,24],[68,48]],"travel_px":9,"foam":[{"offset_px":18,"cross_px":2}]}`. Pinta las máscaras húmedas y protege madera, piedra, ribera y plantas. Los estanques pueden usar la ondulación local del efecto `water`.
- Frente a un mecanismo, inspecciona la imagen RGBA de las piezas en todas las poses. La caída se dibuja tras la cara visible de la rueda y se ve a través de los huecos. Limita las salpicaduras a las palas que tocan el agua. Comprueba el dibujo recuperado de una pala en la antigua zona de cruce y la posición fija del eje durante el giro.

## Familias y propiedades luminosas

Identifica cada grupo por forma, estructura, hábitat y plano. En un hongo distingue láminas, pie y unión. Incluye los ejemplares pequeños, lejanos y parcialmente tapados. Registra cada silueta en píxeles nativos y escoge controles de la misma especie ya aprobados. Conserva los materiales de aspecto próximo, las especies de otro color y los fondos visibles entre ejemplares.

Para un pulso, `background_species.outline_mask` rasteriza el contorno, `glow_pose` recorre el tejido desde su unión y `measure_specimen` contrasta cada individuo con su propio control. Varía fase, duración y alcance por colonia y distancia. Genera las poses desde el terreno despejado cuando otra capa móvil pasa por delante. Compón en ese orden y revisa desde la orilla de la máscara hasta el límite real de la imagen. Mide el pulso del organismo menor en el GIF decodificado.

## Encuentros con reloj propio

Una variante con vida muestra una acción completa elegida para el hábitat. Conserva un ambiente independiente. En papel respeta el borde del recorte. En pixel art usa un pivote y la rejilla nativa. Comprueba que el ala y la cara sigan siendo legibles tras cuantizar, también al pasar sobre vigas del mismo color. En acuarela inspecciona las patas finas a escala real sobre la rama o el junco. La posada, el giro y el despegue requieren poses distintas. Un detalle breve, como unos granos expulsados por una pata, comparte su causa y profundidad con el animal.

La receta enlaza un JSON de autor con `"events":"encuentros/encuentro.json"`. Todas las rutas de ese documento son relativas a su carpeta. Cada entrada en `events` lleva un `id`, una lista de `frames`, un inicio de previsualización opcional `preview_start` y una secuencia de vueltas tranquilas en `calm_loops`. Para dejar entre tres y seis vueltas antes de cada reaparición, sirve `[3,5,4,6]`. Las poses se guardan una sola vez aunque se repitan durante el recorrido. Un cuadro nulo oculta al animal. La secuencia de demostración debe caber completa en la vuelta ambiental.

| Plano de una pose | Coordenadas y composición |
| --- | --- |
| `ground` | `x,y` sitúan el recorte. `feet_y` ordena por el contacto con el suelo, con el mismo criterio que los actores. A igual cota, el actor aparece delante del objeto. |
| `perch` | `anchor` identifica un apoyo en `anchors`. El apoyo declara su `layer` y un par de coordenadas por **cuadro ambiental**. `x,y` son offsets locales. Se dibuja tras componer su soporte y antes de los elementos más cercanos. |
| `air` | El ave o insecto se dibuja sobre el escenario. Puede usar el mismo `anchor` durante la aproximación y la salida de un apoyo móvil. |

Para pasar tras un objeto pintado en el terreno, declara `"occluders":{"pilar":{"origin":[120,40],"file":"pilar.png"}}` y añade `"behind":"pilar"` en las poses que pasan por detrás. El blanco de esa máscara en grises oculta al animal y el negro lo deja visible. Para un obstáculo ya separado en primer plano, utiliza su orden de profundidad. Verifica una pose tapada, otra visible y la transición al apoyo. Permite que un encuentro empiece con el ambiente en cualquier fase.

El paquete publicado declara `events` en `escena.json` y contiene `eventos.json`, sus PNG y `ambiente-con-vida.gif`. La vista previa muestra el encuentro cada vuelta. En el juego usa el reloj independiente. Cuando coinciden dos pistas a igual profundidad, el orden de dibujo viene de la lista del manifiesto.

```python
from background_events import event_frame_at
from background_export import compose_frame, load_scene

scene = load_scene(package_dir)
ambient = (world_ms // scene.frame_ms) % scene.frames
selected = {}
for track in scene.events.tracks:
    step = event_frame_at(track, elapsed_since_event_epoch_ms, scene.frames, scene.frame_ms)
    if step is not None:
        selected[track.id] = step
frame = compose_frame(scene, ambient, include_fauna=False, event_frames=selected)
```

Para obtener únicamente el ambiente usa `compose_frame(scene, ambient, include_fauna=False)`.

## Aprobar lo visible

Sigue al menos dos detalles del agua en el GIF decodificado por tramo, incluido el paso final al primero. Comprueba cada copa, grupo o especie del inventario, los puntos de apoyo y los píxeles protegidos en todos los cuadros. Corre `background_motion_review.py` sobre el paquete publicado. Los datos de `encounters` comprueban que cada animal sobreviva a la paleta y que ningún cambio se extienda fuera de su silueta visible. Inspecciona también la escala nativa, la trayectoria y cada fase de contacto. Unos pocos píxeles detectados en una viga oscura pueden corresponder a un animal ilegible. Mira tres vueltas, corrige y repite sobre el mismo archivo que entregarás.

Compara el GIF con vida con su ambiente en el primer y último paso, e inspecciona los primeros y últimos cuadros con pose. El informe muestra los intervalos de visibilidad, los cuadros aislados dentro del encuadre y el número de píxeles de contraste por cuadro. Cuando coinciden dos pistas, el revisor vuelve a cuantizar la escena omitiendo cada una y comprueba su aporte en los GIF decodificados. Una sola ala que asoma un cuadro antes de que el animal quede otra vez completamente oculto delata un destello interior. Prueba la posada con dos fases ambientales y sigue el punto real de contacto. Reconstruye los archivos de juego desde los editables extraídos del ZIP y compara los resultados con la entrega. Registra por separado revisión técnica, aceptación del usuario y prueba en el motor de destino.
