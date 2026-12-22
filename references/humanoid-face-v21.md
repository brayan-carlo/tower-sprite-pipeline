# Rostro 3D y perfiles del ogro V2.1 a V2.9

Usá este recorrido desde la primera revisión facial. Conservá la V2 y el PNG exacto. La proyección del dibujo establece rasgos, proporciones y estilo. Los laterales ocultos se reconstruyen en 3D y quedan sujetos a revisión visual.

## Elegir el control

El [perfil del ogro](../assets/examples/humanoid-3d/ogro-rostro-v21.json) corresponde a la malla de anillos ajustada con el adaptador `ogre-v2`, en centímetros, avance −Y y altura +Z. El [constructor](../scripts/humanoid_face_v21.py) requiere el paquete V2 con `modelo`, `vistas`, `controles/revision.json` y `SHA256.json`. Para generar las escenas necesita también las copias de marcha y golpe de V2. Si la V2 fue recién construida, terminá sus pruebas y las escenas antes de registrar sus huellas con `manifest` del constructor. No reemplaces las huellas de una entrega anterior para aceptar un cambio de entrada.

En una solicitud de corrección facial del ogro usá la ruta completa, con el intérprete local que tenga NumPy, SciPy, Pillow y ModernGL. Definí `$control` como la raíz del paquete V2 del personaje, `$salida` como un directorio nuevo y `$python`, `$ffmpeg` y `$blender` como los ejecutables locales comprobados. No hace falta cotizar nada.

```powershell
$perfil = 'assets/examples/humanoid-3d/ogro-rostro-v21.json'
& $python -B scripts/humanoid_face_v21.py $perfil $control $salida --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/test_humanoid_face.py -v
```

El constructor no sobrescribe una carpeta existente. Al omitir los ejecutables opcionales se conservan el modelo, los PNG y el comparador. Informá si quedaron pendientes el video o las escenas. La salida 2 con informe `REVIEW` conserva las alertas de regresión junto con las imágenes. Una excepción indica un incumplimiento de contrato o un fallo del proceso. `TECHNICAL_PASS` se refiere a los controles automatizados. La aprobación visual la da el usuario.

## Qué debe hacer la skill

1. Identificá ambos ojos, centro de la boca, cejas, comisuras, nariz, inserción con el cuello, contorno de la barba y frontera de los accesorios. Anotá cuáles son inferencias a escala de píxel. Compará la región completa y su interior antes de decidir qué está mejor. Mantené el mismo recuadro y el mismo umbral en ambas versiones.
2. Ejecutá el [modelado de reposo](../scripts/humanoid_face.py). Cada órbita tiene cuenca, iris, párpados y arco. El relieve continuo une sien, pómulo y frente. La mandíbula tiene labios, línea de esmalte, mentón y barba. Ajustá los puntos y el contorno en coordenadas de reposo. Conservá el hueso de la cabeza, la influencia de la barba y los pesos previos. La expresión es fija. No genera un sistema de gestos ni movimiento de labios.
3. Aplicá [materiales por superficie](../scripts/humanoid_face_material.py) mediante profundidad, normales y margen de exclusión de la hombrera. Separá el material de la cara del metal y del cuero. Reservá islas nuevas, verificá costuras, áreas, UV y volúmenes orientados, y conservá sin cambios los texeles originales. Si cambia una superficie descubierta al reducir la mandíbula, revisá su pieza de origen antes de pintar sobre la piel.
4. Corré la [revisión comparativa](../scripts/humanoid_face_review.py) y abrí el [visor](../scripts/humanoid_face_viewer.py) generado. En la pose de reposo a 90° y 270° debe verse el ojo cercano con su cuenca, la boca y el esmalte. El otro iris debe quedar oculto. Las cuentas son muestras de geometría antes del filtrado. Comprobá también contraste y expresión a simple vista, especialmente en los laterales, tres cuartos y la cámara elevada. Si un arma o un brazo tapa la cara en un clip, revisá la oclusión por separado.
5. Comprobá la ilustración a escala nativa, el giro completo cada 22,5° incluido el cierre, las poses de marcha y golpe y las vistas de juego. Las métricas de la referencia se aplican sólo al ángulo calibrado del PNG. Un fondo, una textura ajena o el tamaño del cuerpo pueden ocultar una diferencia local. Registrá por separado el error RGB de las dos versiones y la cantidad de píxeles distintos del contorno con alfa ≥ 128.
6. Compará las matrices de los clips, clases de piezas, pesos y geometría del cuerpo. Dos pasadas independientes de profundidad delimitan la unión visible de las cabezas más un píxel de contorno. Cualquier cambio de alfa exterior interrumpe el recorrido. Para los PNG registrados conservá los colores exteriores de la V2 y anotá la cantidad repuesta en `restored_external_rgb`. El [video](../scripts/humanoid_face_film.py) y los primeros planos usan los renders directos. El video es una muestra temporal, los originales conservan todos los cuadros.
7. Para las dos escenas, verificá el control por huella y dejá que [Blender](../scripts/humanoid_model_blender.py) guarde y reabra copias con mapas empaquetados. Revisá los pares de intersecciones definidos, los apoyos, las coordenadas y las curvas. Registrá personaje, clip, cuadro, observación, resultado y evidencia. Mantené las alertas de revisión aunque la animación no haya cambiado.

## Adaptación

La calibración del ogro incluye proporciones, nombres de grupos, longitudes, asimetría y materiales particulares. Para otro personaje adaptá primero la función de modelado, la topología, el vocabulario de piezas, el atlas, las zonas de análisis y los valores de cámara. Reutilizá las verificaciones de huellas, movimiento, contorno y visibilidad. Un ojo tapado, una máscara o un personaje sin dientes requieren criterios propios. El giro reconstruido no reemplaza vistas independientes del personaje. La exportación de sprites para el juego se valida aparte.

## Corrección automática de las sienes en V2.9

Cuando ya esté el paquete V2.8, usalo directamente. Si falta, seguí la construcción de abajo hasta V2.8. Para este ogro aplicá el [ajuste de las sienes](../scripts/humanoid_temple.py) en un directorio nuevo antes de presentar el modelo. Conservá un pedido de versión anterior si el usuario lo especifica.

```powershell
& $python -B scripts/humanoid_temple.py $v28 $v29 --ffmpeg $ffmpeg --blender $blender
& $python -B -m unittest discover -s scripts -p test_humanoid_temple.py
```

Las variables de versión apuntan a la carpeta del personaje que contiene `modelo`, `controles`, `vistas` y `SHA256.json`. Para entregar las dos escenas, la entrada requiere las copias de Blender V2.8. El comando verifica el maestro y la procedencia, conserva el perfil, geometría, dos mapas de color y acciones, y añade una textura local con margen envuelto. El mapa de grano y sus coordenadas permanecen fijos en la malla. La mezcla cambia suavemente con la incidencia de la vista sobre cada superficie. En la cámara del dibujo y en reposo la corrección tiene que ser nula. Las zonas que ya tienen textura lateral propia quedan protegidas. Un motor que cargue la malla necesita reproducir la mezcla. Para sprites, los cuadros 2D ya la incluyen.

El shader calcula los dos materiales con la misma profundidad y genera una máscara independiente. Comprobá las huellas de los archivos de control y abrí `Comparar.html`. La V2.8 mostrada usa el modelo original renderizado de nuevo. Sus PNG archivados incluían una restitución exterior, así que registrá la diferencia de archivo por separado. El validador exige alfa idéntico y cero cambios RGB fuera de la máscara tanto en las imágenes como en las muestras del video antes de comprimir. Una oclusión total puede dar un cuadro sin cambio.

Revisá la zona arriba de cada oreja a 22,5°, 45°, 67,5°, 247,5°, 270° y 292,5°. Contrastá 16 direcciones en reposo, en las ocho poses y a escala de juego. En el video, seguí el grano durante ambos pasos completos y el levantamiento del brazo. Rechazá cambios bruscos, parpadeos, líneas, puntos aislados y pérdida del dibujo del cráneo. Separá las observaciones visuales de los siguientes indicadores técnicos para este ogro.

- `source_area` y `remaining_area` ponderan cuánto aporta la proyección original en superficies que cubren al menos tres veces su área proyectada de referencia. Se usan la normal, el peso original y la máscara local, con un mínimo de 0,02 en el denominador. Revisá si queda más del 55 % en una de las seis vistas de reposo indicadas.
- `texture_summary` mide la alineación local de los bordes sobre el render real mediante el tensor de estructura y la intensidad del gradiente de luminancia, descontando el contorno. En cada lado se pide menos alineación y un contraste entre el 85 % y el 118 % del control. Son umbrales de revisión calibrados para este perfil. La reducción de las franjas no se puede expresar como porcentaje de semejanza al PNG.
- `controles/movimiento.json` registra ángulo, acción, cuadro y resultado de cada par de muestras a la velocidad nativa. Abrí también `Sienes.png` y las dos escenas guardadas. El material de Blender usa los tres mapas empaquetados. La salida de sprites conserva el contorno y la oclusión propios del renderizador.

Para otra anatomía, adaptá los puntos de referencia, la escala, los límites de piel, el color y el registro de las islas. Verificá la vista original, las oclusiones, el cierre del giro y el contraste antes de reutilizar esos valores.

## Ajuste posterior del ogro y elección entre versiones

Para el ogro con V2.1 verificada, usá primero el control de V2 y la V2.1 que le corresponde. Conservá dos escenas por acción para verificar las curvas. Las siguientes pruebas parten de los mismos controles. Cada salida necesita un directorio nuevo.

```powershell
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v22 --geometry-only
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v23 --edition V2.3 --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v24 --expression --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v25 --bilateral --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v26 --contour --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v27 --edition V2.7 --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_fit.py $v21 $v2 $v28 --edition V2.8 --ffmpeg $ffmpeg --blender $blender
& $python -B scripts/humanoid_face_series.py $v21 $v22 $v23 $v24 $v25 $v26 $v27 $v28 --output $serie --ffmpeg $ffmpeg
```

Para una corrección completa usá la V2.8 como base de la V2.9. Usá las otras variantes como controles para aislar problemas. El estudio V2.2 ajusta la forma y la visibilidad de los materiales sin entrenar el color. V2.3 separa la isla del rostro y la del equipo y calibra el albedo en seis pasos acotados. V2.4 modela iris, párpados, pómulos, labio y dientes. V2.5 resuelve franjas de equipo visibles bajo la barba y usa la superficie homóloga como referencia parcial en zonas ocultas de la piel. Es una inferencia geométrica. No reflejes el equipo ni atribuyas a la cara oculta una referencia que no existe.

V2.6 compara los bordes de la coronilla contra el alfa del maestro y suaviza los desplazamientos en la malla en reposo. V2.7 limita la transferencia del color del broche al torso, incluso cuando la mandíbula oculta esa superficie en el PNG. Revisá especialmente el hombro en 22,5 y 90 grados. Si un candidato tiene menor error de color en una cámara pero muestra una raya en el giro, conservá la evidencia y priorizá la estabilidad del material. El comparador admite solo paquetes con el mismo personaje, PNG, cámara, regiones y archivos de movimiento. Comenzá con V2.1, que contiene ambas ramas de V2 y V2.1. Podés comparar directamente V2.1 y V2.8 sin regenerar las etapas intermedias.

V2.8 reduce el estiramiento de los píxeles de la frente y las sienes cuando la superficie queda casi de canto en el dibujo. Guarda la mezcla en reposo, antes de aplicar la animación. El pase de identificación asocia cada muestra visible con su posición en el atlas secundario. Dieciséis iteraciones limitadas reparten el error del dibujo entre los dos mapas de color, con menor influencia del contorno superior. Solo se ajustan las islas faciales del atlas secundario. Verificá que las demás conserven el color, que no aparezcan puntitos claros en la sien a 22,5 o 67,5 grados, que no se repita el ojo lejano y que el cuero conserve su color al levantar el puño. Compará las zonas por separado. Un error medio bajo puede ocultar defectos en un gesto pequeño.

Los desplazamientos y regiones están calibrados para el ogro. Para otro humanoide hay que ajustar su perfil, medidas y correspondencias. Aplicá siempre las comprobaciones de ojo próximo, oclusión del lejano, abertura, esmalte y encuadre. Contrastá ambas cámaras laterales a 90 y 270 grados. Revisá las vistas intermedias donde la piel deja ver la banda, giro de cierre, animaciones con el mismo reloj y escala de juego. Rechazá iris duplicados, dientes borrados, brillos aislados o pigmento de cuero en la cara aunque mejore la cifra global.

La cámara del PNG mide error RGB en la intersección visible y silueta por separado. Los encuadres de control guardados conservan el RGB exterior al área proyectada y su contorno. Consultá restored_external_rgb y outside para distinguir correcciones de encuadre y resultado final. El giro continuo usa el render directo. Verificá SHA de entradas, pesos, curvas de ambas escenas reabiertas y ausencia de triángulos invertidos. TECHNICAL_PASS deja art_approved en falso hasta la decisión del usuario.
