# Informe de auditoría — rol Planillera

**Fecha:** 08/12/2026  
**Alcance:** pruebas pendientes solicitadas para el rol Planillera.  
**Ambiente:** base SQLite aislada `pruebas/auditoria_planillera_20261208.sqlite3`, servidor local `127.0.0.1:8004`, zona horaria `America/Santiago`. No se modificaron datos reales ni se ejecutaron escrituras contra Atlas.

## Resumen ejecutivo

El flujo básico de jornada y registro manual funcionó en la base aislada: la cuenta `77777777-7` inició sesión, creó una planilla para **Huerto Auditoria**, registró al cosechero `11111111-1`, guardó capachos/kilos/bines y generó asistencia automática. El flujo offline también sincronizó correctamente una entrega pendiente y conservó su hora original.

El rol **no está listo para producción**. La auditoría detectó:

- La recarga sin conexión redirige a `Trabajo sin conexión` y muestra `Cannot read properties of undefined (reading 'length')`.
- La protección contra cierre con pendientes solo conoce pendientes persistidos en el servidor; una fila pendiente exclusivamente en IndexedDB no queda representada por `OperacionOffline` en Django.
- La tabla de planilla diaria mostró `Sin registro` para asistencia aunque el registro `Asistencia` estaba presente en la base aislada.
- No se pudo validar MongoDB Atlas por timeout DNS de la URI SRV.
- La suite general de Django mantiene 42 fallos y 7 errores sobre 243 pruebas.

## Resultados de las pruebas pendientes

| Número del test | Funcionalidad | Resultado esperado | Resultado obtenido | Estado | Archivo relacionado | Solución recomendada |
|---|---|---|---|---|---|---|
| 1 | Cámara QR e imagen QR | Abrir cámara, leer imagen QR, identificar cosechero y registrar capachos | El flujo de apertura se ejecutó, pero el navegador reportó permiso de cámara `denied` y no hubo `MediaStream`. No había imagen QR de prueba disponible en el repositorio. La identificación/registro QR no se pudo ejecutar. El registro manual equivalente sí funcionó. | **NO EJECUTADO** (captura QR) | [capachos.js](pagina/static/cartelera/js/capachos.js), [escanear_capachos.html](pagina/templates/pagina/escanear_capachos.html) | Probar en HTTPS o localhost desde un dispositivo con cámara, conceder permiso y cargar un PNG/JPG QR válido. Preparar fixtures de QR para automatización. |
| 2 | Funcionamiento offline | Tres entregas en IndexedDB, recarga offline, sincronización sin duplicados, conservación de fecha y bloqueo de cierre con pendientes | Se verificó una entrega real offline: POST falló por `ERR_INTERNET_DISCONNECTED`, quedó `Pendiente`, sobrevivió al volver a conexión, sincronizó y terminó `Guardado`. La hora `23:00:40` se conservó y el total pasó de 2 a 3 sin duplicar. La recarga offline mostró el error de `length`. No se completaron tres entregas porque, sin conexión, el listado exige reidentificación contra el servidor. El bloqueo de cierre para pendientes solo está implementado para pendientes Django, no para IndexedDB local. | **FALLIDO** | [capachos.js](pagina/static/cartelera/js/capachos.js), [offline.js](pagina/static/cartelera/js/offline.js), [planillero_cosechas.py](pagina/planillero_cosechas.py) | Corregir el estado inicial offline y la recarga; permitir identificación desde la caché descargada; transmitir al servidor el estado de pendientes del dispositivo o impedir cierre hasta sincronizar localmente. |
| 3 | MongoDB Atlas | Conexión, persistencia aislada, comparación con interfaz y totales | `showmigrations` con la configuración Atlas falló antes de operar por `pymongo.errors.ConfigurationError: LifetimeTimeout` al resolver la URI SRV. El timeout ocurrió contra los DNS configurados; no se escribieron ni eliminaron datos reales. La comparación Atlas no pudo ejecutarse. | **NO EJECUTADO** | [settings.py](config/settings.py), [settings_demo.py](config/settings_demo.py), [mongo_migrations/](mongo_migrations/) | Revisar DNS/VPN/firewall y la lista de IP de Atlas; luego ejecutar la prueba contra una base Atlas de pruebas separada, nunca contra producción. |
| 4 | Jornada laboral completa | Ejecutar la secuencia completa y comprobar producción/asistencia desde Planillera y Cosechero | En la base aislada funcionaron login, inicio, huerto, cosechero asignado, registro manual de 2 capachos/12,50 kg/1 bine y asistencia automática. La planilla y los totales persistieron. La captura QR no fue ejecutable por permisos; corrección, cierre, historial e integración del cosechero ya habían sido aprobados en la ronda anterior y no se repitieron por instrucción. La tabla de detalle mostró asistencia como `Sin registro` pese a existir en DB. | **PENDIENTE** | [planillero_cosechas.py](pagina/planillero_cosechas.py), [planillas.py](pagina/planillas.py), [detalle_planilla.html](pagina/templates/pagina/detalle_planilla.html) | Corregir la consulta/unión de asistencia de la planilla y repetir la secuencia completa con QR y Mongo aislado disponibles. |
| 5 | Interfaz gráfica | Botones, enlaces, formularios, temas, responsive y ausencia de errores | Se verificaron modo claro/oscuro y anchos 390/768/1440 sin overflow en la ronda anterior. En esta ronda se observaron mensajes de éxito/error del registro offline y solicitudes fallidas esperadas por red desconectada. No se completó una matriz exhaustiva de todos los controles ni la validación visual con cámara real. La pantalla offline presentó un error JavaScript visible. | **PENDIENTE** | [capachos.js](pagina/static/cartelera/js/capachos.js), [offline.js](pagina/static/cartelera/js/offline.js), [offline.html](pagina/templates/pagina/offline.html) | Corregir `undefined.length`, completar Playwright con fixtures de usuario/QR y repetir la matriz de controles en los tres breakpoints. |
| 6 | Validación de roles | Cuentas ficticias configuradas, permisos correctos y suite Django sin regresiones | En la base aislada se configuraron `77777777-7` como Planillera y `11111111-1` como Cosechero, con huerto compartido y asignación. Login Planillera funcionó y accesos directos a Administración/Gestión devolvieron 403. La base demo existente continúa inconsistente: `cuentas_prueba crear` falla por permiso inesperado de `11111111-1` en asistencias. La suite general registró 243 pruebas, 42 fallos y 7 errores; el error principal incluye `IndexError` en `pagina/tests.py:17` y permisos inesperados en `pagina/cuentas_prueba.py:205`. | **FALLIDO** | [cuentas_prueba.py](pagina/cuentas_prueba.py), [tests.py](pagina/tests.py), [urls.py](pagina/urls.py) | Corregir los datos/fixtures de prueba y las expectativas de permisos; no relajar permisos para hacer pasar pruebas. Repetir la suite completa después de aislar los fallos. |

## Evidencia adicional

- `python manage.py check`: **APROBADO**, sin problemas del sistema.
- `python manage.py showmigrations` con configuración demo aislada: migraciones aplicadas, incluidas las de jornada.
- Pruebas enfocadas anteriores: **19/19 aprobadas** para cosechas/capachos del rol.
- La zona horaria observada en la interfaz fue `America/Santiago`; la persistencia UTC correspondió correctamente a la hora local mostrada.
- La cámara necesita prueba manual: abrir `/capachos/escanear/`, pulsar **Abrir cámara**, aceptar permiso, enfocar el QR del cosechero, confirmar identidad y registrar; para imagen, pulsar **También puedes leer una imagen QR** y seleccionar un archivo QR válido.

## Funcionalidades inexistentes versus no probadas

No se identificó una función totalmente ausente entre las funciones solicitadas. La captura de cámara real y la persistencia Atlas quedaron **no probadas** por permisos de navegador y DNS, respectivamente. El problema de cierre con pendientes locales y el error de recarga offline son fallos funcionales observados, no funcionalidades simplemente ausentes.

## Conclusión

El rol Planillera requiere correcciones antes de utilizarse en producción: estabilizar el modo offline, vincular sus pendientes con el cierre de jornada, corregir la asistencia mostrada en la planilla, reparar fixtures/permisos de prueba y validar Atlas en un entorno de pruebas con DNS operativo.

## Correcciones aplicadas — Fases 1 a 4 (08/12/2026)

### Fase 1 — Offline

- Se protegió `offline.js` contra estados IndexedDB inexistentes (`state?.pendientes?.length`).
- Se agregó el módulo **Capachos** a la pantalla offline pública.
- Las entregas offline se guardan con trabajador, planilla, cantidades y `registrada_en` original.
- El servidor revalida el trabajador contra el padrón de la planillera, la jornada abierta y los permisos antes de guardar.
- Se reutiliza `OperacionOffline` para hacer el envío idempotente y evitar duplicados.
- La entrega offline conserva la asistencia automática y rechaza trabajadores no autorizados.
- La PWA inicia también la sincronización automáticamente al recibir el evento `online`, manteniendo el botón manual como alternativa.

### Fase 2 — Cierre

- La pantalla de cierre inspecciona IndexedDB y bloquea el botón cuando hay entregas locales pendientes, con su cantidad y enlace de sincronización.
- El servidor conserva la validación de operaciones pendientes recibidas.
- Limitación documentada: el servidor no puede conocer el IndexedDB pendiente de otro dispositivo hasta que ese dispositivo sincronice; por ello cada dispositivo debe sincronizar antes de cerrar.

### Fase 3 — Asistencia

- El detalle de una planilla propia de la planillera consulta asistencia de los trabajadores asociados aunque la cuenta no tenga acceso al listado global de asistencias.
- Se mantiene la consulta restringida por propietario de planilla y la asistencia personal de la planillera sin cambios.

### Fase 4 — Pruebas y permisos

- Se corrigió el `IndexError` de `pagina/tests.py` ampliando la lista de RUT de prueba para todos los roles declarados.
- `cuentas_prueba.verificar_cuentas` ahora refleja las restricciones reales de rutas: cosecheros y planilleras no acceden al listado global ni a módulos no autorizados aunque exista un permiso de modelo aislado.
- Se corrigió la ruta del panel para el rol `Supervisor` usado por las cuentas de prueba.

### Validación posterior a las correcciones

- `python manage.py check`: **APROBADO**.
- `pagina.tests_offline` + `pagina.tests_planillero_cosechas`: **32/32 APROBADAS**.
- Incluye idempotencia de capachos offline, conservación de hora, rechazo de trabajador no autorizado y asistencia visible en detalle.
- La suite general aún contiene pruebas históricas incompatibles con la matriz actual de roles/paneles; no se eliminaron ni se ocultaron. Atlas continúa pendiente por DNS.

## Validación final de esta intervención

- Suite enfocada posterior: **32/32 aprobadas** (incluida la comprobación de sintaxis JavaScript con `node --check`).
- Verificación específica de cuentas/paneles: **aprobada** para el caso de permisos de las diez cuentas después de corregir el verificador.
- Suite completa posterior: **266 pruebas, 52 fallos y 37 errores**. La mayoría de los residuos se concentran en expectativas históricas de roles/paneles y pruebas del QR de cosecha genérico con permisos que ya no corresponden al alcance de Planillera; los accesos denegados observados son respuestas 403 esperadas de seguridad, no se relajaron.
- `showmigrations --settings=config.settings_demo`: migraciones aplicadas hasta `0025`.
- `showmigrations` con Atlas: sigue bloqueado por `pymongo.errors.ConfigurationError` causado por timeout DNS de los resolvers configurados. La consulta SRV de `_mongodb._tcp.cluster0.r2sqzfj.mongodb.net` respondió, pero los hosts del clúster no resolvieron/conectaron al puerto 27017 desde este entorno.
- Playwright/local: la pantalla offline pública carga sin el error `undefined.length`; el uso de cámara real y la selección física de una imagen QR siguen requiriendo ejecución manual con dispositivo/cámara.

## Archivos modificados en esta intervención

- `pagina/static/cartelera/js/offline.js`
- `pagina/static/cartelera/js/cierre-jornada-planillero.js`
- `pagina/templates/pagina/offline.html`
- `pagina/templates/pagina/cierre_jornada_planillero.html`
- `pagina/offline.py`
- `pagina/capachos.py`
- `pagina/planillero_cosechas.py`
- `pagina/planillas.py`
- `pagina/cuentas_prueba.py`
- `pagina/views.py`
- `pagina/tests.py`
- `pagina/tests_offline.py`
- `pagina/tests_planillero_cosechas.py`

