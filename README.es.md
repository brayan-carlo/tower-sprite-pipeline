# Tower Sprite Pipeline

Diseña y anima un personaje en 3D en tu equipo, convierte un PNG o un video en una hoja de sprites 2D con tiempos, o crea mapas por capas y torretas animadas para Unity. Para generar video puedes elegir **Manus API v2** o **FAL**. El ejemplo 3D funciona sin cuenta.

[English](README.md) · [Diseño 3D](#diseño-y-animación-de-personajes-en-3d) · [Manus](#animar-con-manus) · [Frases para copiar](#frases-para-copiar-en-codex) · [Instalación](docs/INSTALL.md) · [Ejemplos](examples/README.md) · [Cobertura](docs/STATUS.md) · [Roadmap](ROADMAP.md) · [Contribuciones](CONTRIBUTING.md)

## Diseño y animación de personajes en 3D

![La misma marcha 3D en ocho direcciones. La hombrera naranja permanece en el hombro derecho del personaje.](examples/walk-3d.gif)

Una marcha, ocho ángulos de cámara y 16 poses por dirección. Sigue la hombrera naranja al cambiar de vista. Al renderizar el mismo cuerpo y movimiento desde cada ángulo, el equipo se mantiene en el lado correcto. [Reproduce este ejemplo sin conexión](examples/README.md#eight-direction-3d-walk).

Define la silueta, las proporciones, el rostro y los materiales en reposo. Antes de animar, compara el modelo ajustado desde 16 ángulos. Si partes de un solo dibujo, todavía hay que diseñar las superficies ocultas. El ejemplo incluye una figura 3D sencilla y datos de movimiento. Un personaje detallado requiere una malla vinculada a su esqueleto y un adaptador para renderizarla.

```text
Usa $tower-sprite-pipeline para diseñar un humanoide 3D a partir de mis referencias.
Muéstrame el frente, la espalda y ambos perfiles antes de animar. Conserva los colores.
Después, exporta la misma marcha en ocho direcciones con una única escala y pivote.
Haz todo el trabajo en local.
```

[Modelado y giro completo](references/humanoid-model-v2.md) · [Rostro y expresión](references/humanoid-face-v21.md) · [Marcha, puñetazo, corte y caída de rodillas](references/humanoid-actions.md)

## Animar con Manus

Puedes generar un clip con una clave de API por perfil, sin iniciar sesión en el navegador integrado. También puedes importar un MP4 de Manus junto con el PNG original y procesarlo en tu equipo. [Configura tu clave](references/manus-video.md#elección-de-cuenta) · [Generación y créditos](references/manus-video.md#presupuesto-y-preparación) · [Importación local](references/manus-video.md#mp4-existente-y-revisión-común)

| Punto de partida | Flujo | Control del costo |
| --- | --- | --- |
| PNG y API de Manus | Manus recibe las imágenes preparadas y la consigna. La skill recupera el video y revisa el movimiento. | Cada generación consume créditos variables y requiere autorización. |
| PNG y MP4 existente | Selección de poses, revisión del ciclo y limpieza local del fondo gris con permiso. | Sin generación adicional ni clave. |
| PNG y FAL | El flujo de FAL consulta los precios y controla el presupuesto autorizado. | FAL tiene su propio límite en dólares. |

Con ambos proveedores se revisan identidad, equipo, escala, apoyos y tiempos. El centrado horizontal del torso conserva el movimiento vertical. Antes de exportar se comprueban la hoja transparente y el GIF decodificado a tamaño de juego.

```text
Usa $tower-sprite-pipeline con mi PNG original y un MP4 de Manus que ya tengo.
Elige ocho poses para una corrida hacia la izquierda. Quita el fondo gris en local.
Centra el torso en X, conserva la altura del salto y revisa el cierre del ciclo.
```

## Frases para copiar en Codex

Pega un bloque completo en un chat de Codex con la skill instalada. Para animar un PNG, adjunta el personaje aislado. Puedes probar las caminatas y el martillazo con la guardiana del repositorio. [Instalar la skill](docs/INSTALL.md#install-the-skill-in-codex) · [PNG de la guardiana](examples/quarry-guardian/source.png)

### Planificar o cotizar antes de generar

- «Caminá y atacá en ocho direcciones. Solo planificá». El plan separa 16 clips y enumera las vistas necesarias.
- «Caminá hacia el oeste en 6 cuadros de 80 ms y atacá en 4 cuadros de 120 ms». La secuencia dura 960 ms.
- «Caminá a la izquierda. Solo cotizá». Codex consulta precios y el saldo de la tarea si existe, sin subir imágenes ni reservar dinero.
- «Caminá a la izquierda, sin FAL». Todo el trabajo queda en local.

Antes de generar movimiento de pago, Codex comprueba un rasgo distintivo, una muestra del material y la escala en el PNG original. Si falta evidencia, la generación se detiene antes de gastar.

### Caminatas y ataques

**Caminata de perfil hacia ambos lados**

```text
Usá $tower-sprite-pipeline con este PNG. Caminá de perfil hacia la izquierda
y caminá de perfil hacia la derecha. Entregá dos GIF independientes, en el sitio
y en bucle. Conservá el equipo en la mano que lo sostiene en el PNG.
```

**Caminata en ocho direcciones**

```text
Usá $tower-sprite-pipeline con este PNG. Caminá de frente, caminá de espaldas,
caminá de perfil a la izquierda, caminá de perfil a la derecha,
caminá en tres cuartos de frente a la izquierda, caminá en tres cuartos de frente a la derecha,
caminá en tres cuartos de espaldas a la izquierda, caminá en tres cuartos de espaldas a la derecha.
Entregá un GIF en bucle por vista. Que se note cómo el peso pasa de un pie al otro
mientras el personaje camina en el sitio.
```

**Un martillazo en ocho direcciones**

```text
Usá $tower-sprite-pipeline con el PNG de la guardiana. Atacá de frente, atacá de espaldas,
atacá de perfil a la izquierda, atacá de perfil a la derecha,
atacá en tres cuartos de frente a la izquierda, atacá en tres cuartos de frente a la derecha,
atacá en tres cuartos de espaldas a la izquierda, atacá en tres cuartos de espaldas a la derecha.
En cada GIF, que cargue el peso, dé un solo martillazo con ayuda del torso y recupere
la guardia. Conservá el tamaño del martillo y la mano que lo empuña.
```

**Caminata y ataque para el mismo personaje (16 clips)**

```text
Usá $tower-sprite-pipeline con este PNG. Prepará 16 GIF independientes.
Caminá de frente y atacá de frente,
caminá de espaldas y atacá de espaldas,
caminá hacia la izquierda y atacá hacia la izquierda,
caminá hacia la derecha y atacá hacia la derecha,
caminá en tres cuartos de frente a la izquierda y atacá en tres cuartos de frente a la izquierda,
caminá en tres cuartos de frente a la derecha y atacá en tres cuartos de frente a la derecha,
caminá en tres cuartos de espaldas a la izquierda y atacá en tres cuartos de espaldas a la izquierda,
caminá en tres cuartos de espaldas a la derecha y atacá en tres cuartos de espaldas a la derecha.
En cada par, el primero va en bucle y el segundo se reproduce una vez. Conservá la misma escala
y centrá el cuerpo para que pueda cambiar de acción dentro del juego.
```

**Secuencia del lobo con giro y mordida**

```text
Usá $tower-sprite-pipeline con este PNG de lobo. Caminá de perfil hacia la derecha,
girá hacia mí y atacá de frente con una mordida. Quiero ver cuándo cierra la mandíbula.
Entregá los tres clips y una vista previa de la secuencia completa.
```

### Mapas

El pantano y el jardín parten de una descripción. Para el río, adjunta un mapa estático en PNG o JPEG que contenga los elementos del pedido.

**Crear un pantano en pixel art**

```text
Usá $tower-sprite-pipeline para crear y animar un pantano en pixel art para tower defense.
El camino entra por la izquierda, cruza un puente y sale por arriba. El agua corre hacia
la derecha y la brisa inclina los juncos hacia la izquierda. Poné la baranda en otra
capa para que los postes tapen al enemigo al pasar por detrás y se lo vea por los huecos.
```

**Animar el río de un mapa existente**

```text
Usá $tower-sprite-pipeline para darle vida al mapa adjunto. Quiero un bucle de ocho
segundos con cámara fija. El río entra desde arriba, dobla bajo el puente y sale por
la derecha. Que pueda seguir una veta de espuma durante la curva. La misma brisa mueve
las ramas finas de los sauces y el paño del estandarte. El tronco, el mástil y el muelle quedan firmes.
```

**Crear un jardín con fauna opcional**

```text
Usá $tower-sprite-pipeline para crear un jardín de hongos luminosos entre ruinas.
Que pulsen las láminas de todos los hongos violetas, cada grupo a su ritmo. En la versión
con vida, una polilla sale de detrás de una columna, rodea un hongo y se aleja.
Entregá ambiente.gif, ambiente-con-vida.gif y las capas para activar la polilla por separado en el juego.
```

## Ayuda a mejorar las animaciones

¿Sabes de animación, haces juegos o escribes Python? Reproduce un GIF y cuéntanos qué cuadros compararías para comprobar el peso de un paso, el agarre de un arma o el impacto de una mordida. Puedes aportar en español o inglés. [Ver los GIF](#animaciones-revisadas) · [Proponer una idea](https://github.com/brayan-carlo/tower-sprite-pipeline/discussions/3)

Para contribuir con código o probar la instalación, elige una tarea que puedas reproducir sin FAL. [Tareas abiertas](https://github.com/brayan-carlo/tower-sprite-pipeline/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) · [Cómo enviar un cambio](CONTRIBUTING.md)

## Animar una torreta y llevarla a Unity

Adjunta la imagen de una torreta y prueba este pedido:

```text
Usá $tower-sprite-pipeline para darle vida a esta torreta.
Animá el fuego, el estandarte y el líquido. Que las dos telas respondan a la misma brisa.
Hacé que el mecanismo siga al enemigo en ocho direcciones, dispare y recargue.
Entregá capas PNG editables, GIF de reposo y combate, y un paquete Unity con un prefab
y una escena donde el enemigo la rodee a escala del mapa.
```

La skill separa los apoyos fijos, las piezas articuladas, los elementos que pasan por delante y la munición. Cada mecanismo tiene su propia acción. El ambiente mantiene su reloj durante el giro y la recarga; una borla unida al cabezal puede tener una pista por dirección. Las caras ocultas requieren una reconstrucción artística cuando la fuente muestra un solo ángulo.

El exportador genera prefabs nativos, definiciones de sprites, proyectiles independientes y una escena de mapa. Comprobar el archivo y el código C# es distinto de observar la escena en Unity Play; esa última comprobación sigue pendiente en el piloto de desarrollo actual. [Preparar y revisar el arte](references/animated-turrets.md) · [Importar y probar en Unity](references/unity-turrets.md)

## Capas que se pueden apagar

Para crear un mapa, podés pedir «Dejame las construcciones y la niebla en capas que se puedan ocultar por separado y comprobá que el suelo quede limpio». Codex prepara el terreno despejado, los recortes y las pruebas de visibilidad.

Para corregir una entrega existente, adjuntá la carpeta del mapa con `escena.json` y los PNG. También sirve la exportación Unity con la carpeta `Sprites`. Por ejemplo, «Usá $tower-sprite-pipeline. Cuando apago la casa y la niebla quedan restos. Revisá el fondo y las otras capas, corregí una copia con Python local y verificá el ciclo completo. Conservá el prefab y los originales».

El [procedimiento de revisión y reparación](references/living-backgrounds.md#capas-que-se-pueden-ocultar) explica qué hacer cuando hay una imagen plana y cómo repetir el control sobre una copia exportada. Los recursos que faltan detrás de una pieza se reconstruyen visualmente.

## Animar un mapa de juego

Empieza con un PNG o JPEG, o pide un mapa nuevo indicando el estilo. Puedes marcar por dónde corre un río, elegir la dirección del viento y decidir qué objetos tapan a los personajes al pasar. Los encuentros de fauna tienen su propio reloj. La entrega incluye un GIF en bucle, capas transparentes y un manifiesto con sus posiciones, tiempos y profundidad.

![La baliza del puesto lunar completa un ciclo de ocho segundos](assets/examples/puesto-lunar/ambiente.gif)

Puedes reconstruir el puesto lunar con Python, Pillow, NumPy y FFmpeg. El ejemplo incluye una baranda para probar el paso de un personaje por detrás y a través de los huecos. [Reconstruir el mapa](docs/LIVING-MAPS.md) · [Ver la receta](assets/examples/puesto-lunar/receta.json)

Mira otros tres mapas animados en ciclos de ocho segundos. [Canal del molino](media/mapas-con-vida/canal-del-molino-con-vida.gif) · [Jardín de esporas](media/mapas-con-vida/jardin-de-esporas-con-vida.gif) · [Paso de las linternas](media/mapas-con-vida/paso-de-las-linternas-con-vida.gif)

## Cómo pedir una animación

Adjunta el PNG en Codex e indica la acción y la vista. Prueba con alguno de estos pedidos.

- «Correr de manera salvaje hacia la derecha, 8 cuadros de 100 ms».
- «Un ataque frontal con el martillo en la mano derecha. Quiero ver el impacto y la recuperación».
- «Camina de perfil, gira hacia mí y ataca». Con una guía que mire a la izquierda, se preparan la caminata izquierda, el giro y el ataque frontal. Cuando pasan la revisión, puedes ver cómo enlazan en una vista previa continua.

| Pedido | Vistas que admite el planificador | Reproducción por defecto |
| --- | --- | --- |
| Caminar | Izquierda, derecha, frente, espalda y cuatro vistas en tres cuartos | 8 × 100 ms, en bucle |
| Correr | Izquierda o derecha | 8 × 100 ms, en bucle |
| Atacar | Izquierda, derecha, frente, espalda y cuatro vistas en tres cuartos | 8 × 150 ms, una vez |
| Girar caminando | De cada lateral a frente o espalda, y en sentido inverso | 8 × 100 ms, una vez |

En un ataque de espalda vemos al personaje golpear hacia el fondo. Pedir una sola acción produce un solo clip. Puedes cambiar la cadencia. La calidad de cada personaje y vista se comprueba al reproducir su GIF. [Flujo de vistas y giros](references/directional-views.md) · [Alcance de las pruebas](docs/STATUS.md)

## Animaciones revisadas

Estas son las entregas que se revisaron en el piloto. Las vistas pequeñas conservan los píxeles de los GIF aprobados mediante muestreo por vecino más próximo. Abre el GIF a resolución nativa o la hoja PNG para ver los detalles.

| Guardiana de la cantera · caminata derecha | Jabalí de lomo cobrizo · caminata derecha |
| :---: | :---: |
| ![La guardiana avanza con el martillo en la mano derecha](examples/quarry-guardian/game.gif) | ![Jabalí cobrizo caminando hacia la derecha](examples/copperback-boar/game.gif) |
| [GIF original](examples/quarry-guardian/approved.gif) · [Hoja PNG](examples/quarry-guardian/sprite-sheet.png) | [GIF original](examples/copperback-boar/approved.gif) · [Hoja PNG](examples/copperback-boar/sprite-sheet.png) |

| Zombi · tajo frontal | Lobo · mordida frontal |
| :---: | :---: |
| ![El zombi encapuchado levanta la espada y descarga un tajo](examples/zombie-sword/game.gif) | ![El lobo se lanza al frente y cierra la mandíbula en el cuadro seis](examples/wolf-bite/game.gif) |
| [GIF original](examples/zombie-sword/approved.gif) · [Hoja PNG](examples/zombie-sword/sprite-sheet.png) | [GIF original](examples/wolf-bite/approved.gif) · [Hoja PNG](examples/wolf-bite/sprite-sheet.png) |

Las caminatas repiten ocho cuadros de 100 ms. Cada ataque se reproduce una vez con ocho cuadros de 150 ms. La galería incluye los dos originales de caminata, las guías derechas usadas en las pruebas, los GIF de entrega y una herramienta local para extraer las 32 poses PNG y reconstruir las vistas a tamaño de juego. [Reproducir la galería](examples/README.md) · [Licencia MIT](LICENSE)

Puedes probar ambos comandos desde la raíz con Python y Pillow instalados.

```sh
python -B examples/build.py --check
python -B scripts/generic_sprite_workflow.py plan --request "correr de manera salvaje hacia la derecha" --frames 6 --frame-ms 80
```

En la consola, usa ambos parámetros numéricos para indicar otra cantidad o cadencia. En Codex puedes indicarlos en el mensaje. La planificación y la galería funcionan sin cuenta de FAL.

## Qué se revisa antes de pagar la siguiente etapa

1. Comparar la guía con el PNG original. Revisar la paleta, los bordes, dos medidas estables del cuerpo y la mano anatómica que sujeta cada objeto.
2. Revisar el video disponible y los cuadros extraídos o la hoja sobre fondo opaco antes de pagar la limpieza. Si el apoyo o el impacto aparece en el video, volver a extraerlo del mismo archivo.
3. Reproducir el GIF a tamaño de juego. En un ciclo, revisar el paso del último cuadro al primero. En un ataque, distinguir la preparación, un solo impacto y la recuperación. Al corregir la apariencia, se conserva el movimiento aprobado fuera de la zona retocada.

Manus requiere autorización para consumir créditos variables. FAL requiere una cotización vigente y un presupuesto autorizado. [Instalación y clave](docs/INSTALL.md) · [Revisión del movimiento](references/lateral-action-review.md) · [Pruebas locales](docs/VALIDATION.md)

Cada tarea nueva administrada tiene un límite compartido predeterminado de US$2. La ruta automática selecciona un video de cinco segundos condicionado por la imagen, según la preferencia de modelos configurada y los precios vigentes de la cuenta. Antes de limpiar, se revisa cada par de cuadros consecutivos; en los ciclos también se revisa la unión final. Los trabajos existentes conservan su contrato. [Selección de modelo y continuidad](references/generic-sprite-sheet-workflow.md#model-selection-for-new-motion)

Node y Python comparten los bloqueos del manifiesto y su recuperación. Al ejecutar Node directamente, `TOWER_SPRITE_PYTHON_EXE` permite indicar la ruta absoluta del intérprete. La recuperación exige que el sistema operativo confirme que terminó el propietario del bloqueo. Una solicitud incierta conserva su reserva de presupuesto y necesita un identificador guardado durablemente para reanudarse. [Contrato de envío y recuperación](references/sprite-run-contract.md)

Las últimas correcciones también conservan las paletas al importar GIF, revisan la oclusión de las torretas en la dirección activa y mantienen el apoyo del enemigo al invertirlo en Unity. Las regresiones y la validación pendiente en el Editor están registradas en [Pruebas locales](docs/VALIDATION.md).
