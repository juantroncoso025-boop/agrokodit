# Jefe de cuadrilla · Fase 1 de AgroKODIT

## Panel y permisos efectivos

La cuenta con grupo efectivo **Jefe de cuadrilla** entra por `/panel/` a `/jefe-cuadrilla/`. Supervisor, Supervisor de campo y Administrador conservan sus paneles, pero no pueden abrir este panel exclusivo. No se infiere el grupo del cargo de una ficha ni del nombre de una cuenta de demostración.

El panel reutiliza la cabecera, el tema, el buscador de funciones y los componentes adaptables de AgroKODIT. Ofrece Mi cuadrilla, Asistencia de trabajadores, Producción, Reportes e Historial (consulta diaria de producción). Tareas laborales, Incidencias y Mi asistencia están marcados como pendientes y no tienen botones. La consulta diaria y el CSV son de solo lectura. Los indicadores distinguen una ausencia explícita, un atraso, una presencia, la falta de registro y la falta de evidencia de asignación. No se habilitó ningún permiso de escritura.

## Política de acceso y aislamiento

- El servidor obtiene las cuadrillas **activas** cuyo responsable es la cuenta autenticada. La ficha debe tener una referencia formal a una de ellas. El huerto se utiliza para identificar la cuadrilla en el selector, no para conceder acceso. Supervisor individual, planillera y textos heredados no amplían ni reducen el padrón formal.
- Todas las propias es la selección inicial. Un identificador ajeno, inactivo, inválido o repetido se rechaza; tampoco se aceptan parámetros de consulta desconocidos. Una cuenta sin cuadrillas tiene un padrón vacío.
- Una frontera de rutas específica del rol sirve las lecturas antiguas compatibles con la misma vista operativa. Impide acceder directamente a las vistas genéricas no revisadas, API de registros, administración, auditoría, escrituras, bodega, documentación, contratos y ganancias. No cambia la matriz de grupos ni las vistas utilizadas por los demás roles.
- El acceso a Ganancias tiene además una denegación expresa en su vista. La lista de cosechas, el detalle de planilla, los reportes y el historial del jefe ya no emplean las filas genéricas que contienen importes. La proyección de producción, común a HTML y CSV, contiene únicamente **trabajador, kilos, bines y capachos**; las demás proyecciones son trabajador/cuadrilla y trabajador/estado. No se exportan campos por introspección del modelo.
- Las cosechas se filtran por trabajador acreditado y fecha operativa de la planilla; las entregas, por trabajador acreditado y fecha local de registro. El detalle de una planilla restringe además ambas fuentes por su identificador. No reparte cantidades globales: suma las cantidades individuales de las mismas filas que puede consultar el jefe.

## Política histórica y limitaciones

El padrón mostrado es **actual**. La última instantánea de HistorialAsignacion del trabajador debe identificar su cuadrilla formal actual. El período acreditado comienza en la más reciente de estas marcas: grabación de esa instantánea, inicio de su fecha de vigencia cuando exista y última edición o creación de la cuadrilla. La instantánea prueba pertenencia, no jefatura: para esta última se usa solo el período acreditable de la responsabilidad vigente. Las ediciones de la cuadrilla por el modelo actualizan su marca temporal; no se reconstruyen ni se rellenan datos antiguos.

Para entregas y cosechas con hora se compara el instante exacto: una entrega anterior al cambio se excluye y otra posterior puede incluirse ese mismo día. Una cosecha cuya hora contradice la fecha de la planilla queda fuera. Para asistencia y cosechas sin hora se exige evidencia desde el inicio del día. No se autorizan eventos futuros. Se excluyen intervalos anteriores al último cambio aunque pudieran corresponder al mismo jefe, trabajadores trasladados fuera de las cuadrillas actuales y datos heredados sin evidencia. La falta de prueba **no** se presenta como ausencia ni como «Sin registro». Esto puede reducir los indicadores respecto de otros paneles; no cambia las cantidades de origen. La garantía depende de escrituras por los flujos de aplicación, no de ediciones directas de base de datos sin traza. No se aplicaron migraciones a datos reales ni se validó Atlas en vivo. Las comprobaciones de interfaz fueron sobre HTML del cliente Django, no una inspección visual en dispositivos.

## Archivos modificados

| Área | Archivos y cambio |
|---|---|
| Frontera y consultas | [jefe.py](./pagina/jefe.py), [acceso.py](./pagina/acceso.py), [settings.py](./config/settings.py): alcance formal, filtro temporal, rutas permitidas, campos y exportación. |
| Enrutamiento y pantalla | [urls.py](./pagina/urls.py), [views.py](./pagina/views.py), [panel_jefe.html](./pagina/templates/pagina/panel_jefe.html), [operaciones.py](./pagina/operaciones.py): destino, panel y navegación exclusivos. |
| Privacidad y vigencia | [ganancias.py](./pagina/ganancias.py), [models.py](./pagina/models.py): exclusión económica explícita y marca temporal de edición de Cuadrilla, sin cambio de esquema. La ruta de detalle ya no ejecuta el serializador de [planillas.py](./pagina/planillas.py) para el jefe; ese archivo no se modificó. |
| Verificación | [tests_jefe_fase1.py](./pagina/tests_jefe_fase1.py), [tests_roles_acceso.py](./pagina/tests_roles_acceso.py), [tests.py](./pagina/tests.py), este informe y la [salida completa](./RESULTADOS_TEST_JEFE_CUADRILLA_FASE_1.txt). |

**Ajustes a expectativas antiguas:** el caso de acceso por supervisor individual ahora exige resultado negativo sin cuadrilla y positivo con pertenencia formal. En los casos de panel se sustituyeron las expectativas de acceso de administrador/superusuario a la URL exclusiva, plantilla, títulos y destino tras el login del jefe. Para el superusuario se comprueba también que conserva el panel de Supervisor. Tras degradar una cuenta de administrador a jefe, se exige 403 directo en administración en vez de una redirección al login: la escritura continúa prohibida. Se mantienen los casos de Supervisor, Supervisor de campo y demás roles; no se retiraron aserciones para silenciar fallos históricos.

## Prueba manual en un entorno aislado

La [suite específica](./pagina/tests_jefe_fase1.py) agrupa los escenarios de aceptación de la siguiente manera:

| Casos solicitados | Evidencia |
|---|---|
| 1–2, 20 | Redirección del jefe al panel exclusivo, denegación a cuatro roles, panel de Supervisor y su acceso económico preexistente. |
| 3–8 | Padrón vacío, selección individual y múltiple, dos responsables en un huerto, inactividad y supervisor individual contradictorio. |
| 9–10 | Identificadores ajenos, inválidos, duplicados y filtros no admitidos en panel, listados y reportes. |
| 11–15 | Ganancias denegadas; comprobación de contenido y encabezados CSV; cantidades exactas de una planilla compartida en ambos formatos. |
| 16–19 | Sin instantánea, vigencia futura, evento anterior, traslado, cambio de responsable y distinción antes/después del cambio si consta la hora. |
| 21–22 | Rechazo de escrituras y áreas prohibidas; lectura sin alterar una marca automática. Las reglas de generación se verifican además con el lote de 213. |

1. Usar dos cuentas de prueba del grupo Jefe de cuadrilla. Asignar a la primera dos cuadrillas activas y a la segunda otra del mismo huerto. No utilizar cuentas ni asignaciones reales.
2. Entrar con la primera cuenta por `/panel/`. Comparar «Todas mis cuadrillas» con cada selección, también en vista móvil y con ambos temas. Verificar que los tres módulos pendientes no sean enlaces.
3. En un juego de datos con evidencia de asignación **anterior al día consultado**, comparar los estados y las cantidades individuales de una planilla mixta con la pantalla y el CSV. Un trabajador con ausencia explícita no debe contarse como «Sin registro».
4. Abrir con la misma sesión las rutas de Ganancias, administración, capturas y validación: deben denegarse. Repetir la consulta con cuadrilla ajena: no debe devolver filas ni totales.
5. En los datos de prueba, simular una reasignación y un cambio de responsable por RR. HH. Verificar que los registros anteriores no pasen al nuevo jefe por su sola asignación actual. Repetir con un jefe sin cuadrillas.
6. Ingresar como Supervisor y Administrador: comprobar sus destinos existentes y la denegación del panel exclusivo. No usar Atlas de producción para esta prueba.

## Addendum de validación de la implementación

La ejecución final se realizó el 2026-12-10 con SQLite aislada y Python 3.11.
`manage.py check` no encontró problemas y `makemigrations --check --dry-run`
reportó `No changes detected`. La suite específica del jefe pasó 9/9; la suite
de roles pasó 18/18 y el lote de RR. HH., integraciones y Bodega ejecutado pasó
156/156. El detalle reproducible y los nombres de los 50 fallos de la suite
general están en [RESULTADOS_TEST_JEFE_CUADRILLA_FASE_1.txt](./RESULTADOS_TEST_JEFE_CUADRILLA_FASE_1.txt).

La suite general ejecutó 438 pruebas, con 50 fallos y 0 errores. Los fallos
están en pruebas antiguas de roles, permisos operativos, QR, precios y sesión;
ninguno corresponde a `tests_jefe_fase1.py`. Se compararon por identificador,
no por cantidad. No se alteraron pruebas para ocultarlos. La ejecución sin
`--settings=config.settings_sqlite` intentó Atlas y falló por resolución DNS;
no se modificó Atlas ni se consultaron datos reales.

### Limitaciones confirmadas

La responsabilidad histórica solo puede acreditarse desde la evidencia que
conservan los modelos actuales. Cuando no existe historial suficiente, el
registro se excluye; no se reconstruyen asignaciones ni se reparten cantidades
de planillas mixtas. Tareas laborales, incidencias y la consulta personal de
asistencia siguen pendientes, sin enlaces ni permisos de escritura. La Fase 2
no se inició.
