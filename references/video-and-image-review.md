# Revisar movimiento y apariencia juntos

## Qué tomar de cada fuente

- **Video de referencia.** Identificá la cadencia, los apoyos y el orden de los gestos. Si la cámara se mueve, seguí un punto fijo del entorno antes de atribuir un desplazamiento al personaje. Para una tela, seguí la unión al soporte y el borde libre por separado.
- **PNG original.** Compará a tamaño nativo un rasgo distintivo, una superficie y dos referencias de escala en poses de ángulo similar. Revisá los contornos, grupos de píxeles y contraste. Conservá el dibujo del original al adoptar el ritmo de otro clip.
- **Clip aceptado.** Anotá qué aprobó el usuario. Si pidió cambiar solo la apariencia, usá ese movimiento y sus duraciones como control. Si pidió animar, traducí los momentos observados a poses clave y tiempos del clip solicitado antes de generar intermedios.

## Si solo hay una imagen

Leé primero la silueta a escala de juego. Después, a tamaño nativo, señalá la parte que cambia de posición, su apoyo y qué puede ocultarla. Proponé las poses clave con esos límites. Por ejemplo, en una caminata compará dos apoyos opuestos y el paso intermedio. En una bandera, mantené fija la costura y desplazá el pliegue hasta el extremo libre. Tratá el ritmo y las partes ocultas como propuestas hasta comprobarlas.

Al revisar una nueva pose, compará el detalle con la misma zona del PNG y con las poses vecinas. Si el contorno parece variar, comprobá el cambio a escala de juego y en los píxeles originales antes de atribuirlo a una deformación. Si solo hay una captura, dejá pendiente la continuidad temporal.

## Cómo examinar el video

Usá Video Understanding cuando esté disponible y el alcance permita procesar el video elegido. Para archivos locales, `get_metadata` puede subir el contenido. En trabajo local, «sin FAL» o sin autorización para subirlo, usá el archivo local con FFmpeg y las vistas de la skill. Para GIF, inspeccioná sus cuadros compuestos y demoras originales. Una conversión puede perder transparencia o cambiar el ritmo.

1. Si el usuario indicó un instante, empezá por ese tramo con un poco de contexto. En otro caso, ubicá las fases con una vista general. Para un MP4 o WebM ya adjunto con puntero `sediment://`, usalo directamente en `video_view`. Para un archivo local autorizado, reutilizá el `source_ref` de `get_metadata`.
2. Volvé a los contactos, cambios de dirección, reapariciones y empalmes con mayor frecuencia de muestreo. Mirá antes, durante y después del evento. Una revisión espaciada puede omitir un salto de un cuadro. Usá audio solo si aporta una señal de sincronía y pudiste escucharlo.
3. Registrá los tiempos realmente observados. Si faltan muestras o hay más páginas, completá el tramo o anotá la cobertura pendiente. Comprobá los detalles finos en la fuente a resolución nativa. La compresión puede alterar colores y bordes.

## Vincular el hallazgo con los cuadros de juego

En `RAW_REVIEW_REQUIRED`, contrastá el gesto con las páginas numeradas de `raw_review.page_paths` y la selección de `raw_review.frame_indices`. Los índices de análisis parten de cero a 24 fps desde el primer cuadro visible. Un tiempo de la herramienta solo orienta la búsqueda. Confirmá la pose y sus vecinas, especialmente con frecuencia variable o audio adelantado. Si `analysis_truncated` figura en `phase-preview.json` como verdadero, la grilla cubre solo el comienzo.

Compará la misma fase en el video, la selección, los PNG y el GIF decodificado a velocidad de juego. En el GIF ubicá cada cuadro sumando sus demoras. Revisá el cierre solo en bucles. Si la fase existe en el video y se perdió al seleccionar, probá [otra selección del mismo material](lateral-action-review.md#raw-clip) dentro del alcance autorizado. Si el cambio aparece recién al exportar, revisá esa etapa antes de regenerar.

Guardá con la prueba el clip, intervalo, índice confirmado, control, primer cambio visible y resultado de la corrección si la hubo. Separá observación, causa pendiente y aprobación del usuario. Conservá los identificadores y el formato del informe de la ruta activa.
