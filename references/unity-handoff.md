# Unity Handoff Contract

## Increment A boundary

Stop at `READY_FOR_VISUAL_REVIEW`. Do not copy into the Unity project, open
Unity, create scenes/clips/controllers/workbooks, modify `.meta` files or claim
Unity/Android coverage.

## Human gate

Show Nicolas the numbered contact sheet and nearest-neighbor loop GIF. Record
exactly one decision:

- `APPROVED`: permit preparation of isolated Unity UAT.
- `APPROVED_WITH_CORRECTIONS`: return to composition/generation and repeat the
  visual gate.
- `REJECTED`: stop; do not prepare Unity.

Technical QA, paid attempts, deadlines and stakeholder authority do not replace
Nicolas's approval.

## Future approved handoff

Only after `APPROVED`, copy the candidate, previews and reports to:

`Assets/Art/GeneratedWork/Enemies/Ogro/Walk/uat/<run-id>/`

Use only an isolated future UAT scene and exclusive clip/controller. Never
modify production scenes, prefabs, controllers, scripts or
`Assets/Art/Enemies/Ogro/`. Report Unity, Android, commit and push states
separately; none is implied by a file copy or technical PASS.

## Reemplazo de un clip existente

Primero ubicá en una copia el prefab y todas las instancias que consumen el clip autorizado. Registrá GUID del prefab y del clip, ruta de binding, estado inicial, controlador y overrides de escena. Compará el sentido de los archivos con el del actor. Para un sprite sin rotación, una escala mundial X negativa invierte el sentido y flipX lo vuelve a invertir. Con padres girados o deformados, proyectá los extremos del eje local a pantalla y verificá el resultado real. Revisá también qué scripts escriben flipX durante Play.

Reemplazá las claves del recurso conservando sus identificadores. Volvé a abrir el prefab y la escena, confirmá GUID, binding, primer estado y cada referencia. Para ocho cuadros de 100 ms muestreá el centro de cada intervalo desde 0,05 hasta 0,75 s y el regreso al inicio en 0,8 s. Marcá por separado el resultado del editor y la aceptación manual en Play. El ensayo local `test_handoff_checks` distingue un override invertido, una clave faltante y una duración equivocada.

## Contacto, vida y último cuadro del objetivo

En la integración opcional registrá por ataque el identificador, velocidad, suelta, primer contacto visible, resolución de vida, último cuadro visible del blanco y llegada del proyectil. Usá la misma base de tiempo en toda la traza. Repetí a velocidad normal y doble con un tiro letal y uno que deje al blanco vivo. Una pausa congela el reloj de juego.

- Con vuelo y daño diferido, la señal y la única resolución de vida deben coincidir con la llegada dentro de un tick del juego. Señalá un blanco ausente antes del contacto si no existe un efecto alternativo que lo explique.
- Con daño instantáneo, comprobá una traza inequívoca en la suelta y que el vuelo cosmético posterior no resuelva daño de nuevo. Anotá el último cuadro visible y la señal alternativa en caso de muerte. El integrador conserva su regla de daño.

## Dos atacantes en la puerta

Conservá cadencia, ruta y procedencia de sprites. Capturá a tamaño de juego las tres situaciones siguientes, con A en contacto y B en recuperación. Identificá cada puño por actor y mano anatómica. Seguí cada barra hasta su dueño antes, durante y después del contacto.

| Ensayo | Registrar |
|---|---|
| A solo | Pie apoyado, puño que llega a la puerta y barra del actor |
| A y B con apoyos coincidentes | Quién queda tapado, qué barra se pierde y si se identifica el único contacto |
| A y B separados en el estudio visual | Si se recuperan apoyos y barras y se mantiene el mismo puño en contacto |

Guardá los tres resultados aunque el segundo sea ilegible. Una separación del estudio no autoriza cambios de posiciones lógicas. `scripts/handoff_checks.py mediciones.json` revisa observaciones declaradas y `scripts/test_handoff_checks.py` contiene ejemplos reproducibles de clip, impactos y grupos. El control de trazas no acredita una sesión real del editor.
