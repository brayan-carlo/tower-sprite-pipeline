# Prefabs de torretas y escena de Unity

Ante un pedido como «dame las tres torretas para Unity y que sigan al enemigo», entregá un archivo `.unitypackage` con un prefab por receta, proyectiles independientes y una escena `DemoTorretas.unity` lista para Play. Prepará el archivo fuera del proyecto del juego. La escena usa componentes 2D de Unity, sprites individuales y una cámara ortográfica. El formato de autoría toma Unity 2022.3 LTS como referencia.

## Elegir el mapa y la escala

Usá el mapa indicado por el usuario. Para un paquete de mapas de la skill, indicá el directorio de `escena.json`. El exportador recompone el cuadro ambiental inicial sobre el terreno. También admite un PNG o JPG. En la demo el mapa es ese fondo fijo. El ambiente de las torretas continúa animado.

Medí el tamaño del mapa y un elemento de referencia, por ejemplo una puerta. Colocá el **apoyo de cada torre en el suelo** y medí la posición del blanco por sus pies. Dibujá la ruta sobre terreno transitable y dejá espacio para ver los tiros y los cambios de profundidad. Si hay elementos altos del mapa delante del camino, elegí un recorrido despejado para esta escena de fondo compuesto.

En `pixels_per_unit` guardá cuántos píxeles del mapa forman una unidad de Unity. En `art_scale` guardá cuántos píxeles de mapa ocupa un píxel original del actor. Los sprites de torre y enemigo se importan a `pixels_per_unit / art_scale`. Usá la calibración disponible del juego. Si ampliás una colección del mismo mapa, comprobá también los píxeles por unidad de un actor compartido entre las dos exportaciones. Podés mostrar los adornos con más detalle en una vista de cerca. Cuando sólo haya arte, registrá la calibración elegida para la demo y comprobá que las siluetas y el enemigo se distinguen juntos. La cámara se ajusta al aspecto de la ventana y mantiene esa proporción.

## Generar el paquete

Prepará una disposición JSON junto al mapa o indicá su ruta. Las coordenadas son píxeles desde la esquina superior izquierda. El siguiente ejemplo usa el terreno de 960 × 540 de *Canal del Molino*. La ruta se cierra de la última posición a la primera.

```json
{
  "pack_id": "CanalDelMolino",
  "map": "CanalDelMolino.png",
  "pixels_per_unit": 100,
  "art_scale": 0.4,
  "placements": [
    {"turret": "ballesta", "ground": [242, 452]},
    {"turret": "arquero", "ground": [449, 426]},
    {"turret": "catapulta", "ground": [653, 464]}
  ],
  "enemy_path": [[142, 418], [348, 370], [474, 364], [681, 405], [740, 470], [539, 503], [265, 496], [134, 446]],
  "enemy_speed_px_s": 82
}
```

`turret` es el identificador de la receta en cada carpeta. Para otro enemigo, agregá `enemy` con la ruta de su imagen y opcionalmente `enemy_ground` con sus pies dentro de ella. Por defecto se usa el enemigo de demostración de la primera receta y se toman los pies cerca del centro de su borde inferior.

```text
python -B scripts/turret_workflow.py unity Torretas.unitypackage --layout disposicion.json --torretas entrega/ballesta entrega/arquero entrega/catapulta
```

Usá un archivo de salida nuevo para cada exportación. El paquete contiene los sprites PNG con sus metadatos de importación, las definiciones editables, los prefabs y la escena con instancias vinculadas. La copia de `Scenes/Disposicion.json` incluida con la escena referencia el mapa y el enemigo del propio paquete y se puede reutilizar con las recetas originales. Las rutas lógicas determinan los GUID. Al reimportar con el mismo `pack_id`, Unity actualiza esos mismos assets. Conservá las personalizaciones propias en variantes de prefab o copias si necesitás mantenerlas durante una actualización.

## Abrir en Unity

1. En un proyecto 2D elegí **Assets → Import Package → Custom Package…**, seleccioná el archivo y pulsá **Import** con los assets seleccionados. [Manual de Unity](https://docs.unity3d.com/2022.3/Documentation/Manual/AssetPackagesImport.html)
2. Abrí `Assets/TowerSpritePipeline/<pack_id>/Scenes/DemoTorretas.unity` y pulsá **Play**. En **Game** se ve el mapa completo. Un enemigo recorre su patrulla. Cada torre lo sigue desde su apoyo y libera la munición desde el punto pintado para esa vista. El vuelo conserva el blanco fijado en la suelta. El estandarte, el arquero y las luces mantienen su ritmo durante la recarga.
3. Para usar una torre en otra escena, arrastrá un prefab de `Prefabs`. Asigná el `Transform` de los pies del enemigo a **Target** en `TurretActor`, o pasalo a `SetTarget` desde la lógica del juego. Con el campo libre, la torre reproduce el reposo.

## Verificar la entrega

En paquetes nuevos, la escena y la patrulla usan las alturas de apoyo del mapa. La escala del arte sólo cambia el tamaño de los sprites. Al coincidir dos apoyos, el actor móvil aparece delante de la torre. Los paquetes anteriores sin esta tabla de alturas conservan su cálculo histórico. Se rechazan más de 16.000 alturas distintas o apoyos que resultarían indistinguibles al convertir las coordenadas a `float32`.

Para comprobar la profundidad, importá un paquete aislado por cada escala de 50, 100 y 256 píxeles por unidad. En Play, mantené el apoyo de la torre en Y 45 del mapa. El actor debe verse detrás en Y 44 y delante en Y 45 e Y 46. Repetí con el actor invertido desde el inicio y en los dos cambios de sentido. Registrá capturas de cada cruce y verificá que los pies sigan el recorrido sin saltos al cambiar de lado.

- Cuando una receta indica `articulation_recipe`, el exportador verifica las ocho vistas y los movimientos declarados con la escala efectiva del mapa. Ante un fallo indica la torreta y el punto o cuadro que necesita corrección. Para varias torres procesa un conjunto de PNG decodificados por vez.
- Para un paquete articulado, compará las poses horneadas del editable con las imágenes a las que apunta la definición del prefab. Comprobá un cuadro previo a la suelta y el primero de vuelo en la misma dirección. Si hay una oclusión interna, verificá los niveles que declara la receta. Un marco intermedio se importa como pista fija de un cuadro entre el detalle interior y el equipo exterior. El video reconstruido del mapa debe usar los assets y la escala que se extrajeron del archivo publicado.
- Reabrí el **archivo final**. Comprobá sus GUID y referencias a sprites y scripts, que haya una instancia vinculada por diseño solicitado, que sus pies usen la escala del mapa y que apunten al mismo enemigo de la escena. Verificá la orientación inicial y la posición del proyectil acoplado en cada prefab.
- Probá el apoyo del enemigo en un proyecto aislado con el paquete importado. `TurretPatrol` toma la X local serializada del cuerpo como posición sin espejo y aplica su signo según `flipX`, incluso al iniciar invertido. Con apoyo descentrado, comprobá `0,15 → −0,15`, los pies alineados con el mismo `Transform` objetivo y Y/Z conservadas. Repetí con apoyo centrado, con `flipX` activado antes de Play y con varios cambios de sentido. Los pivotes de importación y el recorrido conservan su contrato. Sin estas observaciones en el Editor, registrá **validación visual pendiente**, aunque pasen la compilación y las pruebas de posición locales.
- Una pista ambiental con `direction` en la receta sólo se dibuja en ese rumbo. La exportación la guarda con `directional: true` y un índice entre 0 y 7. Las pistas globales omiten ambos campos y siguen visibles en todas las vistas, también al actualizar paquetes antiguos. En Play comprobá el cambio de rumbo, la recarga y la pérdida del blanco: el reloj ambiental continúa y nunca aparecen las ocho versiones del adorno juntas.
- Las etiquetas en los archivos UnityYAML se emiten con escapes para los caracteres fuera de ASCII. Al abrirlos, nombres como «Munición» conservan el acento. En el piloto, escribir la letra cruda interrumpía la lectura entre dos documentos del prefab en UnityYAMLMerge 2022.3.62f2. Si tenés la herramienta, indicá su ejecutable en `UNITY_YAML_MERGE` y corré `python -B -m unittest discover -s scripts -p "test_*turret*.py"` para incluir esta regresión. Este control complementa la prueba de Play.
- Con un Editor disponible, importá en un proyecto 2D de prueba y ejecutá **Tools → Tower Sprite Pipeline → Verificar demo de torretas** desde la escena. Revisá también a simple vista el giro en los ocho sectores, la oclusión, el origen de los disparos y las pistas durante la recarga. Probá una segunda relación de aspecto de la ventana.
- En batch, sobre un proyecto aislado con el paquete importado, invocá `-batchmode -projectPath <proyecto> -executeMethod TowerSpritePipeline.Editor.TurretSceneCheck.RunBatch -turretScene Assets/TowerSpritePipeline/<pack_id>/Scenes/DemoTorretas.unity -logFile <archivo>`. El verificador termina la sesión al completar su muestreo en Play.
- Si el Editor está fuera del entorno que genera el paquete, registrá las comprobaciones efectivamente realizadas y los pasos de Play pendientes. Identificá como reconstrucción cualquier vista previa generada desde las capas fuera de Unity.

## Migración manual de un prefab con Animator

Aplicá este caso solo a una integración que ya use Animator y para la que se haya solicitado la migración. En una copia de prueba, registrá GUID, estado inicial, bindings, Animator de la raíz y de todos los hijos, controlador de cada uno y componente que recibe la suelta. Cargá la copia con PrefabUtility.LoadPrefabContents. Identificá el hijo visual que contiene el receptor del evento y el SpriteRenderer móvil. En el ejemplo, visual es ese GameObject y controller es el RuntimeAnimatorController de destino.

```csharp
if (!visual.TryGetComponent<Animator>(out var animator))
{
    animator = visual.AddComponent<Animator>();
}
animator.runtimeAnimatorController = controller;
```

Evitá seleccionar el primer Animator de la jerarquía. Guardá en la misma ruta con PrefabUtility.SaveAsPrefabAsset y descargá el contenido en un bloque finally con PrefabUtility.UnloadPrefabContents. Abrí de nuevo el prefab, verificá referencias y GUID, y repetí el procedimiento con y sin componente previo. En los dos casos debe quedar un único Animator en ese hijo y una sola suelta por reproducción. Registrá por separado control de editor y prueba manual.

Cuando el ocupante y la estructura tengan renderizadores distintos, revisá si un controlador anterior escribe en el sprite fijo. Desvinculá solo el sustituido por la migración. Conservá las pistas ambientales legítimas. En los ocho rumbos comprobá la misma transformación y el mismo sprite del edificio, con la suelta recibida en el hijo correcto. Repetí tras recargar la escena con sus overrides.

## Cambio de sector antes de la suelta

Usá un blanco que cruce de E a NE mientras la torreta prepara el disparo. Conservá una sola línea de tiempo. Registrá fase, tiempo dentro de ella, rumbo y salida del proyectil sobre la pose de suelta. Al cambiar de vista debe continuar la fase y salir una sola vez desde el anclaje NE. Repetí con blanco fijo al E y con pausa durante la preparación. Durante la pausa no avances la simulación ni emitas disparos.

El ensayo independiente `test_review_controls.ReviewControls.test_turn_during_prepare_pause_and_single_release` empieza a preparar a los 140 ms, cambia el blanco a los 200 ms, pausa a los 240 ms y comprueba una suelta a los 290 ms. `test_turret_unity_clock.py` coteja además el reloj C# con el de Python donde haya CLR. Completá la revisión visual con las tres escenas de contacto de [entrega a Unity](unity-handoff.md).
