# Informe — Etapa 2 de reestructuración de perfiles

## Alcance

Etapa 2 implementada exclusivamente: centralización compatible de roles, permisos, rutas y paneles para los seis perfiles definitivos. No se inició la Etapa 3.

Perfiles definitivos autorizados: Cosechero, Planillera (identificador histórico `Planillero`), Recursos Humanos, Jefe de cuadrilla, Administrador y Gerencia.

Los nombres, grupos, usuarios, permisos y registros históricos de los perfiles antiguos se conservaron. No se ejecutó migración de usuarios, no se modificaron datos reales ni MongoDB Atlas, y no se generaron migraciones.

## Implementación

- `pagina/roles.py` centraliza los seis perfiles definitivos, los siete roles antiguos de compatibilidad, los permisos y el panel correspondiente. `ROLES` conserva la tupla histórica para no romper fixtures existentes; `ROLES_AUTORIZADOS` y `PERFILES_DEFINITIVOS` son las fuentes de autorización nuevas.
- Se incorporó Gerencia como perfil de consulta con permisos explícitos y sin permisos de creación, edición, validación, eliminación ni administración de cuentas.
- `pagina/views.py` selecciona el panel mediante la función central de rol y añade el panel/ruta inicial de Gerencia. El panel ejecutivo completo queda reservado para la Etapa 5.
- `pagina/urls.py` registra `/gerencia/` y conserva las rutas históricas.
- `pagina/acceso.py` añade el alcance de consulta de Gerencia para trabajadores, asistencia, cosechas y planillas sin habilitar escrituras.
- `pagina/operaciones.py` incorpora el panel de Gerencia a la navegación activa.
- `pagina/admin.py` incorpora la asignación administrativa explícita de Gerencia.
- `pagina/tests_reestructuracion_etapa2.py` agrega pruebas de centralización, compatibilidad, aislamiento y no elevación de privilegios.

## Seguridad y compatibilidad

La autorización continúa basándose en usuario autenticado, rol/grupo y permiso efectivo; el cargo laboral no se usa como perfil de acceso. Usuarios inactivos son rechazados y pertenecer a varios grupos o tener permisos directos incompatibles no permite combinar capacidades para elevar privilegios.

Se conservaron las restricciones de Cosechero, Planillera, Recursos Humanos y Jefe de cuadrilla. Las rutas protegidas de QR, asistencia automática, capachos, producción y sincronización offline no fueron reemplazadas ni alteradas. La nueva ruta de Gerencia es de consulta y no entrega acceso a capachos de Planillera ni a Administración.

## Migraciones y datos

`makemigrations --check --dry-run` no detectó cambios. No se eliminaron perfiles, grupos, permisos, usuarios ni historial. No se modificaron QR permanentes, asistencia automática, producción, planillas, inventario, sincronización offline o datos reales.

## Correcciones finales

- El error de `pagina.tests_eliminar_trabajador.EliminarTrabajadorTests.test_csrf_y_autenticacion_se_comprueban` se reprodujo como un problema de configuración/fixture: la plantilla emitía `{% csrf_token %}`, pero `config/settings.py` no tenía habilitado el context processor CSRF y el test además suponía siempre el nombre de cookie por defecto. Se añadió el context processor y la prueba usa `settings.CSRF_COOKIE_NAME`. No se desactivó CSRF ni se relajó ninguna vista.
- El error de `pagina.tests_qr_asistencia.QRAsistenciaTests.test_revision_antigua_no_sobrescribe_una_copia_mas_reciente` se reprodujo como fixture incompatible: el modo demo impedía la sincronización, aunque la prueba reemplazaba la colección por un mock y necesitaba verificar la revisión remota. El fixture activa la sincronización y desactiva sólo el bypass demo; la lógica `revision`/`DuplicateKeyError` y el bloqueo contra sobrescritura no fueron modificados.
- Los 52 fallos anteriores se compararon con la ejecución posterior. Tras corregir únicamente esos dos errores, permanecen **50 fallos**, por lo que no apareció ningún fallo nuevo neto atribuible a esta corrección. No se eliminaron pruebas ni se modificaron expectativas funcionales.

## Pruebas y resultado

- `manage.py check`: aprobado.
- `manage.py makemigrations --check --dry-run`: aprobado; no hay cambios.
- Pruebas nuevas de Etapa 2: **7/7 aprobadas**.
- Lote exacto de RR. HH., Cosechero, Planillera, offline e integración de Fase 9: **213/213 aprobadas**.
- Bodega: **5/5 aprobadas**.
- Roles y fases 1–8 con las etiquetas disponibles en el repositorio: **59/59 aprobadas**; las ocho fases por sí solas: **56/56**.
- Todas las fases del Jefe disponibles, incluida integración de Fase 9: **64/64 aprobadas**.
- Subconjunto de regresión ejecutado: 50 pruebas, 10 fallos históricos, 0 errores.
- Suite completa `pagina`: **497 descubiertas, 447 aprobadas, 50 fallos y 0 errores**.

La referencia solicitada (490/440/50/0) se reconcilia con el descubrimiento actual: las siete pruebas nuevas elevan el descubrimiento a 497 y las dos correcciones convierten 443/52/2 en 447/50/0. Los 50 fallos restantes coinciden en cantidad con la referencia y no se corrigieron indiscriminadamente. Incluyen expectativas históricas de paneles/perfiles y casos preexistentes de QR, permisos y operaciones; requieren clasificación individual antes de una migración de usuarios. Los informes de referencia disponibles no contienen el inventario completo de los 50 identificadores, por lo que la comparación individual de esos IDs queda explícitamente pendiente y no se afirma una coincidencia no demostrada.

## Limitaciones y pendientes

1. La nomenclatura visible `Planillero` se conserva como compatibilidad del identificador existente; la migración nominativa a “Planillera” queda pendiente y no se ejecutó.
2. Administrador y Gerencia no recibieron todavía los módulos completos de las Etapas 4 y 5.
3. No se migraron cuentas antiguas ni se eliminaron grupos antiguos.
4. La suite completa conserva los 50 fallos históricos; no hay errores de ejecución. Esto permite cerrar la corrección de Etapa 2, pero los fallos siguen bloqueando declarar una validación funcional global sin observaciones.
5. Quedan pendientes validaciones con Atlas, navegador real, QR físico y dispositivos offline.

## Archivos modificados

`pagina/roles.py`, `pagina/views.py`, `pagina/urls.py`, `pagina/acceso.py`, `pagina/operaciones.py`, `pagina/admin.py`, `pagina/tests_reestructuracion_etapa2.py`, `MATRIZ_PERMISOS_6_PERFILES.md`, `MATRIZ_REDISTRIBUCION_FUNCIONES.md` y `PLAN_MIGRACION_PERFILES.md`.

## Cierre de etapa

Se finaliza exclusivamente la Etapa 2. No se inició la Etapa 3.
