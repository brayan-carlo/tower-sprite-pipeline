# Modelo 3D V2 para humanoides

Para modelar una cabeza, corregir una expresión o evaluar la fidelidad del rostro, aplicá también el [recorrido facial V2.1](humanoid-face-v21.md). En el ogro mantené la V2 como control y generá ambas vistas de perfil con la misma cámara. Usá la ilustración original para calibrar las proporciones.

Este recorrido funciona sin proveedores. Usalo cuando haya una malla articulada o cuando se pida reconstruir, retocar o comparar un personaje en varias vistas. Los controles se hacen en la primera pasada. Una revisión sin pedido de cambios termina con las observaciones.

## Preparar el personaje

1. Leé el PNG y ubicá dos referencias de escala, un rasgo y una superficie distintivos. Registrá contorno, color, contraste y tamaño de las marcas en `appearance`. Conservá el archivo y las acciones originales. Mantené los materiales, la pose y la escala de las versiones que sirvan de control.
2. Si sólo hay un dibujo, prepará la cabeza, el cuello, la silueta y las proporciones en reposo antes de detallar el cuerpo. Usá las guías disponibles del frente, ambos perfiles y espalda para revisar el volumen. Las zonas ocultas son interpretaciones. Cuando se pide trabajo local, dibujá sus superficies en el propio modelo. Los 16 ángulos se renderizan desde esa malla. No uses imágenes independientes para simular un giro.
3. Vinculá la malla a los huesos reales y medí la pose de reposo. Seguí la [guía de marcha](humanoid-3d.md) para nuevos movimientos. Un perfil anatómico sin malla permite estudiar las curvas. El adaptador V2 recibe una malla ajustada. Un dibujo aislado todavía requiere construir y vincular la geometría.
4. Guardá los archivos grandes en la carpeta del personaje. Usá el [perfil del ogro](../assets/examples/humanoid-3d/ogro-modelo-v2.json) como ejemplo. La ruta original corresponde a la raíz de la entrega del puñetazo V1.1, que también contiene la marcha V1.2. Cada entrada lleva ruta relativa y SHA-256. Si cambia una referencia, inspeccioná la nueva versión antes de recalibrar el perfil.

## Ejecutar y comparar

El entorno de modelado usa NumPy, Pillow, SciPy y ModernGL con OpenGL 3.3. Blender 4.5.18 se usó en segundo plano para las escenas. El resto de los recorridos de la skill conserva sus dependencias. Usá la misma instalación de Python para preparar la malla y correr sus pruebas.

Desde la raíz de la skill, definí `$origen` con la carpeta del personaje y `$salida` con un destino nuevo fuera del juego.

```powershell
$perfil = 'assets/examples/humanoid-3d/ogro-modelo-v2.json'
python -B scripts/humanoid_model_v2.py $perfil $origen $salida
python -B scripts/test_humanoid_model_v2.py -v
```

Para reproducir el proceso desde el paquete V2 sin depender de la carpeta anterior, usá su directorio `modelo` como `$modelo` y otro destino vacío que todavía no exista.

```powershell
python -B scripts/humanoid_model_v2.py "$modelo/perfil-local.json" $modelo $otraSalida
```

El [constructor](../scripts/humanoid_model_v2.py) crea el modelo, un atlas editable, una copia verificada de las entradas, las cámaras de control y `Comparar.html`. El [visor](../scripts/humanoid_model_viewer.py) también admite un video local opcional llamado `Comparacion.mp4` si se vuelve a ejecutar con la carpeta de salida. Las poses de marcha y acción se expresan desde 1. Los índices de matrices empiezan en 0.

## Contrato de adaptación

- [Modelo y pesos](../scripts/humanoid_model.py). Centímetros, +Z arriba, avance −Y. La malla NPZ lleva `v` y `vn` de tamaño N × 3, `tri` entero de tamaño T × 3, `group` entero de tamaño N y `labels` únicos. Cada pieza usa anillos contiguos con el mismo número de vértices, caras laterales trianguladas y tapas en abanico. Para otra topología prepará un adaptador y sus pruebas antes de importar. No se admite una malla arbitraria de Blender directamente.
- `weights` tiene dos índices de huesos y el peso del segundo por vértice. Las acciones contienen `skin` de tamaño cuadros × huesos × 4 × 4, `order`, `bind` y `fps`. Deben compartir reposo y orden. El [renderizador](../scripts/humanoid_model_render.py) admite hasta 48 huesos. Separa el avance del mundo y usa matrices de deformación en reposo. Fijá el reloj de cada acción por separado.
- `tex` son las coordenadas de la ilustración en píxeles, `shade` la sombra y `aux` dos coordenadas de retorno, mezcla y tono de la versión de control. El [generador de superficies](../scripts/humanoid_surfaces.py) usa profundidad y orientación para separar caras vistas y ocultas. Crea una isla por pieza con margen y UV por esquina. Revisá la transición de material y las tapas. El PNG fija el estilo. Cada material se asigna por un único prefijo válido de `parts`. Ajustá `material_tint` con tres ganancias RGB por familia cuando corresponda. Si el estilo exige otro acabado, agregá una función de material específica y probá su giro.
- `geometry.bands` describe correcciones de contorno según altura en el dibujo. Cada fila declara altura, límites izquierdo y derecho de partida, y límites de llegada. El cambio es tridimensional y queda ligado a la malla en reposo. El [adaptador del ogro](../scripts/humanoid_ogre.py) añade anatomía dorsal, un ojo, su órbita, sujeciones y el manto. Se activa con `sculpt` igual a `ogre-v2`. Para otro cuerpo quitá esa selección y los ajustes del ogro. Definí sus propios puntos, grupos, cámaras, materiales y, si hace falta, un adaptador explícito.
- `samples` elige las poses que se revisan en 16 ángulos. `game_samples` usa un subconjunto para la cámara del juego. En el ogro se comparan los cuadros de marcha 1, 16, 32 y 47, el golpe 26, 44, 47 y 79, y el reposo. Las acciones completas se miden para el encuadre. La referencia artística de cada región se evalúa sólo con su cámara calibrada.

## Controles obligatorios de esta ruta

Ejecutá los [controles automáticos](../scripts/humanoid_model_check.py). Una salida 2 del constructor conserva las observaciones de revisión. Una excepción de contrato identifica una entrada o geometría inválida. Un estado técnico favorable deja la aprobación artística al usuario.

- Compará cada región y el total de la silueta a escala nativa. La métrica de contorno es la intersección dividida por la unión con alfa ≥ 128, y se repite a 64 y 192. El error de color promedia la diferencia absoluta de los tres canales en píxeles visibles de ambas versiones. Los mínimos del ejemplo son de ese perfil. En cada cuerpo definí umbrales propios sin debilitar un control para ocultar una regresión.
- Revisá el giro completo y el salto entre la última y la primera vista. El informe señala recortes, fragmentos aislados de al menos cuatro píxeles, saltos de área o luz y caídas de contraste. Inspeccioná también los fragmentos menores, las costuras y el relieve a simple vista. Una superficie inferida puede ser coherente sin quedar confirmada por el PNG. Al retocar una zona aislada utilizá además [la máscara de visibilidad](../scripts/humanoid_material_check.py) sobre la unión anterior y nueva.
- Verificá caras invertidas, desplazamientos de los vértices de apoyo, rigidez de accesorios y solapamiento de islas UV. Conservá los controles de suelo en medios cuadros. Ajustar un pie sólo en el plano horizontal puede hundirlo durante una rotación. Repartí la corrección alrededor del contacto y volvé a evaluar los triángulos.
- Mantené un pivote fijo por dirección entre acciones. Si no hay margen ampliá el lienzo o verificá el origen por rumbo. Comprobá el giro, el anclaje y el avance en el motor antes de publicar hojas. Guardá el PNG decodificado, sus metadatos y los registros de cada entrega. Algunas ejecuciones de GPU difieren en píxeles RGB aislados. En correcciones limitadas a una región conservá los píxeles externos de la entrega de control.
- Anotá personaje, cámara, cuadro, observación, evidencia y resultado de cada corrección. Separá la validación técnica, la revisión artística del usuario y la integración en el motor.

## Copias editables de Blender

El [adaptador de escena](../scripts/humanoid_model_blender.py) necesita la escena de control correspondiente al clip. Conserva la armadura y sus claves, sustituye la malla en una copia, empaqueta ambos mapas, vuelve a abrir el archivo y prueba posiciones y cruces en los pares nombrados en `clearance`. El ejemplo espera un material con los dos nodos UV y los atributos de la escena del ogro. Para otra escena adaptá el material y validá las unidades. El acabado final de los sprites se revisa en el visor porque el material de trabajo de Blender no aplica el mismo contorno ni la oclusión de pantalla.

```powershell
blender --background --factory-startup --disable-autoexec $escenaControl --python-exit-code 1 --python scripts/humanoid_model_blender.py -- "$salida/modelo" walk $escenaNueva
```

Para el golpe elegí su escena original, la acción `punch` y una salida diferente. Guardá siempre las escenas de control por separado.
