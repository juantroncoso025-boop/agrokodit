# Informe Fase 5 - Jefe de cuadrilla: Gestión de tareas laborales

## Funcionalidades y rutas

Se activó el módulo independiente `/jefe-cuadrilla/tareas/` y se integró con
el panel principal, Mi cuadrilla y la ficha operativa.

- `/jefe-cuadrilla/tareas/`: indicadores, filtros, listado y paginación de 50.
- `/jefe-cuadrilla/tareas/crear/`: creación individual o grupal.
- `/jefe-cuadrilla/tareas/<id>/`: detalle, asignaciones e historial.
- `/jefe-cuadrilla/tareas/<id>/editar/`: edición controlada.
- `/jefe-cuadrilla/tareas/<id>/estado/`: iniciar, finalizar o cancelar.

Incidencias y Mi asistencia continúan pendientes y no fueron implementados.

## Modelos y migraciones

Se añadieron tres modelos sin duplicar modelos existentes:

- `TareaLaboral`: definición, cuadrilla formal, huerto, jefe responsable,
  fechas, categoría, prioridad, estado, avance y observaciones.
- `AsignacionTareaLaboral`: relación histórica entre tarea y trabajador, con
  estado activo/retiro y restricción única tarea-trabajador.
- `HistorialTareaLaboral`: historial append-only de cambios operativos.

Categorías: Cosecha, Poda, Riego, Limpieza de terreno, Mantenimiento,
Preparación de herramientas, Traslado de materiales y Otras actividades.

Las migraciones `0035_asignaciontarealaboral_tarealaboral_and_more.py` y
`0036_tarealaboral_solicitud_id.py` son aditivas y no destructivas. La segunda
incorpora un identificador de solicitud único para prevenir reenvíos duplicados.

## Permisos y seguridad

Se añadió el permiso específico `pagina.gestionar_tareas_laborales`, concedido
únicamente al grupo Jefe de cuadrilla. No se reutilizan permisos de trabajadores,
asistencia o producción.

Cada GET y POST valida nuevamente usuario, rol, permiso, cuadrilla activa,
responsable actual y pertenencia de trabajadores. Los trabajadores deben estar
activos y pertenecer formalmente a la cuadrilla seleccionada. Identificadores,
cuadrillas ajenas, trabajadores inactivos y filtros no autorizados se rechazan.

Tras un traslado, la asignación histórica de la tarea permanece; no se modifica
la ficha laboral ni se permite agregar al trabajador desde la nueva cuadrilla.
Tras un cambio de responsable, el jefe anterior pierde inmediatamente el acceso
de gestión y consulta a la tarea. El nuevo responsable no recibe
automáticamente tareas históricas del jefe anterior: las tareas permanecen
almacenadas, pero quedan fuera de su alcance hasta una política histórica futura.
Así no se producen accesos cruzados ni se pierden registros.

## Estados, avance y edición

Transiciones permitidas:

- Pendiente → En progreso o Cancelada.
- En progreso → Completada o Cancelada.
- Completada y Cancelada son finales.

Iniciar registra fecha real de inicio. Completar exige confirmación explícita,
registra fecha real de finalización y fija 100%. Cancelar exige motivo y registra
fecha de finalización. Las tareas vencidas solo se cuentan como indicador; no
cambian automáticamente de estado.

Las tareas pendientes permiten editar instrucciones, fechas, prioridad y
asignaciones. En progreso permite instrucciones, observaciones, prioridad y
avance, sin reabrir ni cambiar silenciosamente su padrón. Los cambios relevantes
exigen motivo. Completadas y canceladas no se editan ni eliminan.

## Historial y auditoría

Creación, asignaciones, edición, inicio, avance, finalización y cancelación
generan `HistorialTareaLaboral` con usuario, fecha, valores anteriores, valores
nuevos y motivo cuando corresponde. La misma operación registra
`AuditoriaAccion` mediante `registrar_accion_segura`.

Las operaciones usan transacciones atómicas. Si falla la auditoría se revierte
la tarea, las asignaciones y el historial. El identificador de solicitud único
evita duplicados por reenvío o reintento. El Jefe no accede a la auditoría global.

## Integración y aislamiento

Las tareas aparecen desde Mi cuadrilla y la ficha individual. No modifican
asistencia, producción, capachos, kilos, bines, planillas, jornadas, inventario,
contratos, remuneraciones, QR u operaciones offline. No se modificaron
interfaces de Cosechero ni Operario agrícola y no se crearon notificaciones.

## Archivos modificados

- `pagina/models.py`: modelos de tareas.
- `pagina/migrations/0035_asignaciontarealaboral_tarealaboral_and_more.py`.
- `pagina/migrations/0036_tarealaboral_solicitud_id.py`.
- `pagina/roles.py`: permiso específico del Jefe.
- `pagina/jefe.py`: autorización, CRUD controlado, transiciones, historial y
  auditoría.
- `pagina/urls.py`: rutas del módulo.
- `pagina/templates/pagina/jefe_tareas.html`.
- `pagina/templates/pagina/jefe_tarea_formulario.html`.
- `pagina/templates/pagina/jefe_tarea_detalle.html`.
- `pagina/templates/pagina/mi_cuadrilla.html` y
  `pagina/templates/pagina/ficha_jefe_trabajador.html`: integración.
- `pagina/tests_jefe_fase5.py`: 8 pruebas específicas.
- `pagina/tests_jefe_fase1.py`: expectativa actualizada por activación de
  Tareas laborales.

## Pruebas y resultados

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK, sin cambios.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Roles y Fases 1–4: 51/51.
- Fase 5: 8/8.
- Suite general: 470 pruebas, 420 aprobadas, 50 fallos, 0 errores.

Los 50 identificadores de la suite general son exactamente los de la referencia
412/462. Las nuevas pruebas de Fase 5 no añadieron regresiones. La lista
completa está en `RESULTADOS_TEST_JEFE_CUADRILLA_FASE_5.txt`.

## Limitaciones e instrucciones manuales

El cambio de responsable deja las tareas históricas fuera del alcance del nuevo
responsable; no se reconstruyen permisos históricos. No hay Incidencias,
notificaciones ni consulta desde otros roles.

1. Usar SQLite aislada y una cuenta de prueba Jefe de cuadrilla.
2. Crear dos cuadrillas activas propias y otra del mismo huerto con otro jefe.
3. Abrir `/jefe-cuadrilla/tareas/`, crear una tarea para uno, varios o todos
   los trabajadores activos y confirmar la pantalla de detalle.
4. Probar filtros, cuadrilla, trabajador, estado, prioridad, fechas y vencidas.
5. Iniciar una tarea, editar avance sin completarla, completar con confirmación
   y cancelar otra con motivo.
6. Revisar historial y comprobar que cada cambio tiene auditoría.
7. Reenviar el mismo formulario y confirmar que no duplica la tarea.
8. Trasladar un trabajador o cambiar el responsable y comprobar que no existe
   acceso cruzado.
9. Intentar asistencia, producción, QR, planillas, bodega y auditoría global;
   deben conservar sus restricciones.

La Fase 6 no fue iniciada.
