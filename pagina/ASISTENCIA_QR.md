# Asistencia mediante QR

La conexión a **agrokodit** se verificó con un ping real. Las asistencias se guardan en la colección **asistencias** con un índice único por `trabajador_id` y `fecha`.

La versión oficial utiliza Atlas como base principal para todos los modelos de Django. El registro manual, QR, las correcciones y las validaciones escriben directamente en `agrokodit.asistencias`, dentro de transacciones MongoDB junto con su auditoría. Se conservaron las cuentas, los permisos y los identificadores QR anteriores. Los respaldos SQLite siguen disponibles en `backups/`.

## Uso

1. Registrar o editar un trabajador como de costumbre. Todos los trabajadores, incluidos los anteriores, tienen un identificador QR único.
2. El trabajador abre su panel: **Mi código QR** aparece grande en la propia página. Mantiene esa pantalla abierta para que el encargado la escanee, sin pasos de descarga o impresión.
3. El encargado pulsa **Escanear QR** desde su panel o desde **Asistencia** y autoriza la cámara. Si el navegador bloquea el inicio automático, pulsa **Abrir cámara**.
4. Comprobar el nombre y rol mostrados, verificar presencialmente la identidad y marcar la casilla de confirmación.
5. Seleccionar **Registrar entrada** o **Registrar salida**. El servidor utiliza la fecha y hora de Chile (`America/Santiago`); no acepta horas del navegador.

El escáner usa los permisos existentes `pagina.add_asistencia`: Administrador y Recursos Humanos pueden registrar. El cargo laboral «Encargado de asistencia» no concede permisos a una cuenta por sí solo. Los Cosecheros conservan la consulta de sus propias asistencias; no pueden registrar ni modificar marcaciones. La ficha permite al trabajador consultar su propio QR. Revocar o renovar un QR requiere el permiso existente para modificar trabajadores.

Los roles con ficha personal muestran su QR debajo del encabezado, excepto el panel de Administrador: por solicitud del usuario, allí no aparece una tarjeta de QR ni de asistencia personal. La gestión general de Asistencia y el escáner siguen disponibles en sus funciones. La ficha se reconoce por la asociación de cuenta existente o por el mismo RUT cuando aún no tiene una cuenta vinculada. Las asociaciones y los permisos almacenados no se modifican.

La cámara requiere HTTPS en el celular. `http://127.0.0.1:8000` funciona en el propio computador. La captura física necesita una cámara compatible y permiso del navegador; no se comprobó una cámara física desde este entorno.

## Seguridad y duplicados

- El QR codifica únicamente un UUID aleatorio firmado. No contiene RUT, nombre, contraseña ni dirección de conexión a Atlas.
- La firma, la vigencia del QR, el estado activo del trabajador y los permisos se verifican en el servidor, tanto al identificar como al registrar.
- La identificación devuelve una confirmación firmada, ligada a la cuenta y al trabajador, que vence a los dos minutos. No genera asistencia por sí sola.
- Revocar bloquea el código. Renovar genera otro UUID e invalida el anterior inmediatamente.
- La restricción única trabajador/fecha en Atlas evita jornadas duplicadas. Una salida exige una entrada presente de la misma fecha y no puede repetirse.
- Cada solicitud tiene un UUID que se conserva al reintentar. Un reintento confirmado devuelve el resultado sin crear otra asistencia ni cambiar automáticamente de entrada a salida.
- El historial registra usuario responsable, fecha, acción, revisión y campos modificados. Puede consultarse desde la tabla de Asistencia; se guarda relacionado en `pagina_historialasistencia`, en la misma base Atlas.
- La sesión y CSRF existentes protegen los endpoints. Los QR y sus imágenes no se almacenan en la caché pública de la PWA.

Un código mostrado en pantalla puede copiarse: la verificación presencial de identidad sigue siendo necesaria. El código QR no reemplaza esa comprobación.

## Conexión interrumpida

En la configuración aislada `config.settings_demo`, el escaneo registra entrada y salida en la base de pruebas, con auditoría y protección contra duplicados, y muestra **Registro local de prueba**. No intenta enviar esos datos ficticios a Atlas. El encargado dispone del acceso **Escanear QR** al comenzar su panel. El comportamiento de sincronización descrito a continuación corresponde al entorno habitual con Atlas habilitado.

En la versión oficial, Atlas debe estar disponible para confirmar una marcación. El escáner solo muestra **Asistencia registrada correctamente** después de que la transacción termine. Si se interrumpe la respuesta, **Reintentar la misma marcación** conserva el UUID de solicitud y evita duplicados. No existe una segunda copia SQLite activa que reciba las marcaciones oficiales.

La tabla oficial muestra **Guardada en Atlas**. Para instalaciones antiguas que mantengan SQLite como base principal y Atlas como copia, sigue disponible el comando de envío de pendientes:

```text
.venv/Scripts/python.exe manage.py asistencias_sincronizar
```

La configuración aislada del puerto 8001 continúa sin acceso a Atlas. Los registros manuales oficiales conservan su formulario y permisos y requieren conexión con la base principal.

El documento oficial contiene `_id` (ObjectId), `trabajador_id`, `fecha`, `entrada`, `salida`, `estado`, `registrada_por_id`, `actualizada_por_id`, `actualizada_en`, validación, observaciones y revisión. La auditoría y los comprobantes idempotentes se guardan en colecciones relacionadas. Las fechas y horas se convierten con el backend oficial y Django las muestra en Chile (`America/Santiago`). El UUID `atlas_id` anterior se conserva para compatibilidad.

## Instalación y migración

```text
.venv/Scripts/python.exe -m pip install -r requirements-atlas.txt
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py atlas_comprobar
```

Las credenciales se toman de las variables de entorno existentes o de `.env` mediante `config.atlas`. La base configurada para esta entrega es `agrokodit`. Nunca deben colocarse credenciales en el navegador o en el QR.

La migración SQLite `0007_asistencia_qr_atlas` conservó los registros y asignó UUID únicos. Las migraciones equivalentes de MongoDB utilizan ObjectId. La migración MongoDB `0004_tabla_asistencia` establece la colección `asistencias`. El traslado general conserva una copia unificada y respaldos de ambas bases originales; el origen exacto figura en `API_Y_ATLAS.md`.

## Verificación

```text
.venv/Scripts/python.exe manage.py test pagina --noinput
node --test tests/asistencia-qr.test.cjs tests/nombres-trabajador.test.cjs tests/offline-worker.test.cjs tests/offline-store.test.cjs
.venv/Scripts/python.exe manage.py check
```

La prueba real adicional requiere herramientas opcionales:

```text
.venv/Scripts/python.exe -m pip install -r requirements-verificacion-qr.txt
.venv/Scripts/python.exe scripts/verificar_oficial_atlas.py
```

La prueba oficial comprueba cuentas y QR servidos por Django, entrada y salida en Atlas, lectura de los documentos, reintentos, duplicados, correcciones y revocación. Todas las escrituras sintéticas se revierten mediante transacciones del backend MongoDB, sin borrar datos existentes. El script anterior `verificar_qr_atlas.py` se conserva exclusivamente para instalaciones con SQLite principal y espejo Atlas; rechaza su ejecución con Atlas principal.

Dependencias: [qrcode 8.2](https://pypi.org/project/qrcode/8.2/) genera el SVG en Python 3.11 sin depender de la versión de Django; [html5-qrcode 2.3.8](https://scanapp.org/html5-qrcode-docs/docs/intro) decodifica en el navegador. El escáner y su licencia se sirven desde los archivos estáticos del proyecto, sin CDN en tiempo de ejecución.
