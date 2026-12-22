# Animación de personajes con la API de Manus v2 o un MP4

## Elección de cuenta

Para generar una animación se pide un video condicionado por el PNG y se procesan sus cuadros en la skill. Elegí Manus cuando el usuario lo indique. Conservá el proveedor de una ejecución ya iniciada. El perfil identifica una credencial local. No presupongas que el nombre del usuario de Windows coincide con el de Manus.

- El ejemplo usa `--provider manus --manus-profile nicolas`. Sustituí `nicolas` por el perfil del titular de la clave. El perfil `default` corresponde a la clave sin sufijo y se usa únicamente si corresponde a la cuenta elegida.
- Para crear la clave, el titular entra una vez a [Desarrolladores](https://manus.im/app#settings/developers) desde su navegador habitual. La [clave de la API](https://open.manus.im/docs/v2/authentication) da acceso a la cuenta. Nunca se pide en el chat, se copia en comandos o se incluye en el proyecto.
- En Windows se puede abrir [configurar-manus-nicolas.cmd](../scripts/configurar-manus-nicolas.cmd) en la instalación del titular. Usa el Python de Codex o el Python del sistema. Pide la clave sin mostrarla, la guarda con DPAPI para el usuario de Windows y ejecuta [user.me](https://open.manus.im/docs/v2/user.me). No crea videos. Una nueva configuración reemplaza la del mismo perfil.
- En cualquier sistema se puede inyectar el secreto en el proceso mediante `MANUS_API_KEY_NICOLAS` o `MANUS_API_KEY_<PERFIL>` en mayúsculas. Para `default` se usa `MANUS_API_KEY`. El archivo cifrado del mismo perfil tiene prioridad en Windows. Usá cuentas del sistema separadas si varias personas comparten equipo. Los perfiles evitan mezclar claves accidentalmente y una sesión de Windows puede acceder a sus propios perfiles.

Desde la raíz de la skill, el titular puede configurar la clave de forma interactiva en Windows con `python -B scripts/manus_api.py setup --profile nicolas`. Para consultar el estado local y verificar la cuenta se usan comandos distintos.

```powershell
python -B scripts/manus_api.py status --profile nicolas
python -B scripts/manus_api.py verify --profile nicolas
```

`status` es local. `verify` requiere conexión y consulta únicamente la identidad. Ante `KEY_SETUP_REQUIRED`, informá el perfil y el paso de configuración. Nunca pruebes otra cuenta, pidas una sesión embebida o pases a FAL para resolver un error. Si se expuso una clave, el titular debe revocarla en Manus.

## Presupuesto y preparación

1. Respetá las restricciones vigentes. Para planificar, pasá a `plan --request` solo la descripción de los movimientos, las vistas y los tiempos. Separá los datos de la cuenta de la consigna de animación. Para cotizar usá `quote --provider manus`. Devuelve `QUOTE_PENDING` sin subir imágenes. La API de tareas no ofrece un precio previo ni un tope estricto verificable por este flujo. Con un tope obligatorio, trabajá localmente hasta contar con condiciones compatibles. Un pedido de configuración, la presencia de una clave y una autorización de FAL por sí solos no autorizan consumo de Manus.
2. Con autorización vigente para una generación de consumo variable usá `--accept-variable-credits` solo en ese alcance. Conservá el espacio de trabajo y un identificador estable de la tarea humana en `--manus-task`. Identificá cada acción y vista con `--target-id`. Si se omite, se deriva del PNG, la acción y las orientaciones. El agente gestiona los identificadores. Mantené un único objetivo al repetir una consulta. Reutilizá los intentos, saldos, restricciones y evidencia de corrección anteriores. Conservá aparte la [contabilidad de FAL](task-budget-and-corrections.md).
3. Inspeccioná el PNG al tamaño original. Usá el [perfil v3](generic-sprite-sheet-workflow.md) con anatomía, equipo, dos referencias de escala y `appearance.features` y `appearance.surface`. Para ataques incluí `attack_method`. Preservá las mediciones de equipo, la mano libre, el color y las texturas. Aplicá [vistas y guías](directional-views.md) a las tomas que las necesiten. Ante `NEEDS_VIEW_GUIDES` buscá una guía aprobada. Nunca solicites automáticamente una edición de pago en otro proveedor.
4. La API recibe las imágenes preparadas y la consigna. [task.create](https://open.manus.im/docs/v2/task.create) envía una tarea privada con perfil `standard` salvo elección explícita de `--manus-agent lite`. Se pide un MP4 de cinco segundos, MiniMax H3 a 768p, fondo gris y sin audio. La selección del modelo de video, su disponibilidad y los créditos diarios quedan pendientes de confirmación por tarea. [Manus indica que la generación de video requiere un plan de pago](https://help.manus.im/en/articles/11711179-why-can-t-i-generate-a-video).

### Comprobar los créditos diarios

En una prueba de corrida se observó consumo del cupo diario y del mensual en la misma tarea de la API. El reparto depende del saldo disponible y de las condiciones de la cuenta. No prometas una cantidad fija ni un precio por clip. Para medirlo, anotá por separado los saldos diario, mensual y de bonificación antes y después de una única tarea. Compará la diferencia con el movimiento final del historial y el total de la API. Si hay otras tareas activas, una renovación de saldo o una diferencia sin explicar, dejá el reparto pendiente. Mantené los datos de la cuenta en local.

## Uso por parte del agente

Ejemplo con las variables de la tarea ya resueltas y una autorización que incluye consumo variable. Al usar una guía, agregá los mismos argumentos `--start-guide`, `--end-guide` y `--guide-library` que correspondan al clip v3.

```powershell
python -B scripts/generic_sprite_workflow.py generate --provider manus --manus-profile nicolas --manus-task $tarea --target-id corrida-izquierda --accept-variable-credits --source $png --subject-file $perfil --require-appearance --action run --orientation left --workspace-root $trabajo
python -B scripts/generic_sprite_workflow.py inspect --run-manifest $manifest
python -B scripts/generic_sprite_workflow.py resume --run-manifest $manifest
```

Reutilizá el `run_manifest` devuelto. La reanudación consulta el ID conocido, sin otro envío. Para `PENDING` aguardá entre consultas. Para `MANUS_WAITING`, informá la intervención pendiente sin conceder permisos automáticamente. Si se perdió la respuesta al envío, conservá `SUBMISSION_STATUS_UNKNOWN` y la marca de intento. Nunca borres la marca ni cambies el identificador para reenviar. Ante un rechazo, registrá el defecto, la evidencia y la corrección prevista. Otra generación requiere autorización que cubra el nuevo intento y un objetivo distinto dentro de la misma tarea.

[task.detail](https://open.manus.im/docs/v2/task.detail) informa el total en `credit_usage` cuando está disponible. Un valor ausente queda pendiente. No deduzcas el reparto diario y mensual a partir de otro video. El importe de reservas FAL en cero no determina el costo de Manus. Se espera el fin del trabajo en segundo plano y se obtiene un único MP4 de [los adjuntos de respuesta](https://open.manus.im/docs/v2/task.listMessages). Un adjunto ausente o ambiguo bloquea el procesamiento.

## MP4 existente y revisión común

Con un video ya disponible, incluso si se pidió expresamente usar la web, importalo directamente sin crear una tarea. No necesita clave. Comprobá que el encuadre, la preparación y la escala del PNG que se usó para el video coincidan con la referencia. Si la preparación histórica difiere, registrá la diferencia y mantené la escala pendiente hasta medirla sobre los cuadros reales.

```powershell
python -B scripts/generic_sprite_workflow.py generate --provider manus --manus-video $mp4 --source $png --subject-file $perfil --require-appearance --action run --orientation left --workspace-root $trabajo
```

- En `RAW_REVIEW_REQUIRED` inspeccioná el original, el video, todas las poses seleccionadas y cada par adyacente según [revisión del movimiento](lateral-action-review.md). Incluí el cierre solo en ciclos. Usá `select-frames` para corregir la selección dentro de ese video y `review-raw` para vincular la evidencia. Registrá defectos por clip y cuadro. Una reselección no consume créditos.
- Después de `RAW_APPROVED` reanudá con `resume --run-manifest $manifest --allow-local-alpha` si ya se autorizó la limpieza local. Si existe permiso al inicio, podés incluir esa opción en `generate`. Se conserva el RGB de los cuadros y se elimina el gris conectado al exterior. Revisá huecos internos, sombras, cadenas, colas y bordes sobre varios fondos. Si la máscara o el encuadre falla, conservá el diagnóstico y corregí dentro del permiso concedido. Nunca uses un servicio de limpieza de pago como sustituto automático.
- Aplicá [centrado anatómico y revisión de cada cuadro](body-alignment.md) sobre el resultado. Mantené la oscilación vertical y un punto del torso o pelvis fijo en X. Excluí extremidades, armas y cola de esa referencia. Medí las mismas dos longitudes anatómicas del PNG en poses comparables de todas las acciones. Conservá el pivote, el tamaño del equipo y la escala entre vistas. Inspeccioná la hoja y el GIF a velocidad de juego.
- El manifiesto derivado exige su propia revisión de identidad, escala, orientación, encuadre, fondo, movimiento y bucle. Solo se exporta con `READY_FOR_DELIVERY` y `delivery_allowed: true`. Conservá los originales, las observaciones y los controles aprobados. La revisión técnica es independiente de la aceptación del usuario y de la integración en Unity.

### Huecos de fondo encerrados

Si quedan restos entre patas o eslabones, verificá cada hueco sobre un fondo de contraste y compará con las poses contiguas. No marques brillos, metal ni pelaje por el solo hecho de ser grises. Si ya se registró la revisión, importá otra copia local del mismo MP4, seleccioná los mismos cuadros y comprobá que coincidan byte por byte. Conservá la prueba inicial.

Con permiso para limpiar el fondo, podés incluir el campo opcional `interior_gray` en el JSON de `review-raw`. Cada clave es la posición en la selección, desde 1. Usá coordenadas enteras dentro del recorte cuadrado antes de reducir, con origen arriba a la izquierda desde 0. Anotá un píxel interior, el área exacta y los límites con derecha y base excluidas. Por ejemplo, para un hueco de cuatro píxeles en la primera pose

```json
{"interior_gray":{"1":[{"seed":[2,3],"pixels":4,"bounds":[2,3,4,5],"notes":"Fondo entre dos eslabones."}]}}
```

Solo se cambia el alfa del grupo gris opaco conectado por lados a cada punto. Una marca repetida, desactualizada o sobre el borde bloquea la limpieza. Sin marcas se conserva el tratamiento exterior habitual. Compará RGB y alfa contra el control antes de reducir y verificá el resultado a tamaño de juego en varios fondos.
