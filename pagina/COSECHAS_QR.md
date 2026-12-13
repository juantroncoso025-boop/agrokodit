# Registro de cosechas con QR

Implementado dentro del proyecto Django existente. Reutiliza `Trabajador`, su UUID firmado y el mismo QR de asistencia. Los endpoints y las operaciones de cosecha están separados de la asistencia.

## Uso

1. El cosechador abre su panel y muestra **Mi código QR**. Puede descargarlo o abrir **Ver e imprimir QR**.
2. El encargado abre **Escanear QR de cosecha** y permite usar la cámara. También puede seleccionar una imagen del código.
3. Django comprueba la firma, la vigencia, el rol Cosechador y el estado activo. Devuelve nombre completo, rol y RUT al encargado autorizado.
4. El encargado ingresa fecha, predio, huerto, cuartel, producto (Manzanas por defecto), kilos y observaciones. Los kilos deben ser positivos.
5. **Registrar cosecha** muestra la revisión de datos. **Confirmar y guardar cosecha** envía el registro. La hora y el responsable se asignan en el servidor, en horario de Chile.
6. El cosechador consulta **Mi producción** y **Ver mis cosechas por día**. El encargado consulta **Historial de cosechas**, con filtros de fecha, trabajador, predio, huerto y cuartel, totales diarios y trabajadores con producción.

El historial y los filtros se encuentran en `/cosechas/historial/`. Cada registro permite ver su detalle, QR de consulta y modificaciones. Un QR de cosecha abre una consulta; el QR personal sirve para registrar nuevas cosechas.

La cámara funciona en HTTPS y, en el propio computador, en localhost. La cámara física y sus permisos deben verificarse en el dispositivo que se utilizará. El escáner incluido se sirve localmente, sin CDN.

## Acceso

Se conserva el esquema de cuentas existente: el cargo **Encargado de producción** utiliza acceso **Supervisor**, con una ficha activa del mismo RUT y el cargo `encargado_produccion`. El permiso específico `pagina.registrar_cosecha_qr` habilita el flujo de cosechas y se comprueba en cada solicitud. Otros supervisores conservan sus funciones habituales y no tienen este escáner habilitado.

El encargado puede identificar los trabajadores con cargo Cosechador de las distintas cuadrillas. Administrador y Planillero, que ya registraban cosechas, también pueden utilizar el escáner. No se conceden permisos administrativos a los cosechadores. Cada cosechador solo consulta sus registros; las correcciones siguen exigiendo los permisos existentes de edición. Un encargado con acceso Supervisor no puede corregir kilos por el solo hecho de registrarlos mediante QR.

## Datos y conservación

Se conserva la conexión existente y la base **`agrokodit`**, confirmada por el usuario; no se crea `agrokodit_db` ni se modifica `.env`. La colección existente **`pagina_cosecha`** almacena trabajador, planilla de fecha/cuartel, kilos, predio, huerto, fruta, observaciones, origen, estado y responsables. La hora de creación se guarda en `registrada_en` y el responsable en `registrada_por_id`.

Las planillas de fecha y cuartel se reutilizan o se crean internamente. Una planilla cerrada rechaza nuevos registros. La auditoría relacionada en `pagina_historialcosecha` contiene fecha, responsable, acción y valores anteriores y posteriores; se escribe en la misma transacción que el registro. Las correcciones de los formularios, API y sincronización existentes también pasan por esta auditoría.

Los datos anteriores se conservan. Sus campos nuevos se completan solo cuando están ausentes en MongoDB; no se inventa una hora original para las cosechas antiguas. La migración SQLite equivalente permite crear entornos de prueba completos.

Cada envío lleva un UUID de solicitud. El comprobante en `pagina_operacionoffline` se guarda dentro de la misma transacción: un doble clic o reintento con el mismo UUID devuelve el resultado sin duplicar cosechas. Cambiar los datos de un UUID confirmado se rechaza. Ante una respuesta interrumpida, se conserva el envío y se ofrece **Reintentar la misma cosecha**.

## Preparación y verificación

```powershell
.\.venv\Scripts\python.exe scripts/preparar_cosechas.py
.\.venv\Scripts\python.exe manage.py test pagina --noinput
node --test tests/asistencia-qr.test.cjs
.\.venv\Scripts\python.exe scripts/verificar_cosechas_qr.py
```

`preparar_cosechas.py` respalda cosechas/planillas, aplica las migraciones pendientes y comprueba que los valores anteriores continúan intactos. No cambia la configuración de conexión.

La prueba real necesita las dependencias de `requirements-verificacion-qr.txt`. Obtiene el SVG de la ruta autenticada, lo rasteriza y lo decodifica con ZXing; utiliza ese texto para identificar y registrar una cosecha real, lee el documento de Atlas, prueba reenvíos, consultas, filtros, corrección auditada y revocación. Todas las escrituras sintéticas se revierten al terminar. No borra ni modifica registros legítimos.

El entorno `config.settings_demo` guarda exclusivamente pruebas locales y lo informa en el resultado; no simula un guardado en Atlas. La validación automatizada cubre también la confirmación previa y el comportamiento del escáner, pero no reemplaza una prueba con la cámara física del teléfono o computador.
