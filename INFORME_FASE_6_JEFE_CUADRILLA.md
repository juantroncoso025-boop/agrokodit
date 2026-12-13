# Informe Fase 6 — Jefe de cuadrilla: Incidencias y observaciones

Fecha: 2026-12-10  
Entorno de validación: SQLite aislada, Python 3.11.0. No se usaron datos reales ni MongoDB Atlas.

## Funcionalidades implementadas

- Panel independiente en `/jefe-cuadrilla/incidencias/`.
- Registro de incidencias generales de cuadrilla e individuales.
- Asociación opcional con trabajador y tarea laboral autorizada.
- Categorías operativas: asistencia, producción, herramientas, seguridad, accidentes, clima, infraestructura, tareas, materiales y observaciones.
- Prioridades baja, media, alta y urgente.
- Estados Pendiente, En revisión, Resuelta y Cancelada, con transiciones backend.
- Seguimientos cronológicos append-only.
- Resolución con solución y confirmación explícita; cancelación con motivo obligatorio.
- Edición limitada de incidencias no finalizadas.
- Indicadores por estado, urgencia, fecha, categoría y cuadrilla.
- Filtros, búsqueda, paginación de 50 registros y orden estable.
- Integración desde panel principal, Mi cuadrilla, ficha individual y detalle de tareas.
- Estados vacíos y compatibilidad con el panel responsive y sus temas.

## Modelos y migración

Se revisaron los modelos existentes y se añadieron únicamente:

- `IncidenciaLaboral`.
- `SeguimientoIncidencia`.
- `HistorialIncidencia`.

La migración [0037_incidencialaboral_historialincidencia_and_more.py](./pagina/migrations/0037_incidencialaboral_historialincidencia_and_more.py) es aditiva y no destructiva. Las incidencias conservan un `solicitud_id` único para impedir duplicados por reenvío.

## Rutas

- `/jefe-cuadrilla/incidencias/`: listado, indicadores y filtros.
- `/jefe-cuadrilla/incidencias/crear/`: creación.
- `/jefe-cuadrilla/incidencias/<id>/`: detalle e historial.
- `/jefe-cuadrilla/incidencias/<id>/editar/`: edición operativa limitada.
- `/jefe-cuadrilla/incidencias/<id>/estado/`: transiciones, resolución y cancelación.
- `/jefe-cuadrilla/incidencias/<id>/seguimiento/`: seguimiento append-only.

## Permisos y seguridad

Se incorporó el permiso específico `pagina.gestionar_incidencias_laborales`, concedido al Jefe de cuadrilla durante esta fase. No se reutilizan permisos de asistencia, producción o trabajadores.

Cada consulta y escritura valida usuario autenticado, rol, cuadrilla activa, responsable actual, pertenencia formal del trabajador y alcance de tareas relacionadas. Los identificadores, filtros, cuadrillas, trabajadores y tareas ajenas se rechazan en backend. Los estados finales no se pueden reabrir ni editar.

La autorización histórica del trabajador se comprueba para la fecha del acontecimiento mediante la evidencia de asignación existente. Después de un traslado se conserva el registro histórico sin autorizar acceso cruzado; después de un cambio de responsable el responsable anterior pierde el acceso actual. La transferencia administrativa de incidencias abiertas queda pendiente para una fase posterior y no se realiza automáticamente.

No se almacenan diagnósticos, antecedentes clínicos ni documentos médicos. El HTML de la vista no incluye remuneraciones, tarifas, ganancias, contratos, tokens, QR privados ni auditoría global.

## Estados y seguimiento

Transiciones válidas:

- Pendiente → En revisión o Cancelada.
- En revisión → Resuelta o Cancelada.

Resuelta y Cancelada son estados finales. Resolver exige solución y confirmación; cancelar exige motivo. Cada seguimiento conserva responsable, fecha y texto, sin sobrescribir observaciones anteriores.

## Auditoría y atomicidad

Creación, edición, cambios de prioridad, cambios de estado, seguimientos, resolución y cancelación generan `HistorialIncidencia` y llaman a `registrar_accion_segura` dentro de una transacción atómica. Si la auditoría falla, se revierte la incidencia, su historial y el seguimiento asociado.

## Integración e independencia

Se actualizaron los enlaces de [jefe.py](./pagina/jefe.py), [urls.py](./pagina/urls.py), las plantillas del panel, Mi cuadrilla, ficha individual y detalle de tareas. Registrar o modificar incidencias no genera asistencia, no altera producción, tareas, inventario, planillas, remuneraciones ni asignaciones de trabajadores. No se modificaron los servicios de asistencia automática, producción ni sincronización offline.

## Archivos modificados o creados

- [models.py](./pagina/models.py).
- [jefe.py](./pagina/jefe.py).
- [roles.py](./pagina/roles.py).
- [urls.py](./pagina/urls.py).
- [0037_incidencialaboral_historialincidencia_and_more.py](./pagina/migrations/0037_incidencialaboral_historialincidencia_and_more.py).
- [jefe_incidencias.html](./pagina/templates/pagina/jefe_incidencias.html).
- [jefe_incidencia_formulario.html](./pagina/templates/pagina/jefe_incidencia_formulario.html).
- [jefe_incidencia_detalle.html](./pagina/templates/pagina/jefe_incidencia_detalle.html).
- Plantillas de Mi cuadrilla, ficha individual y detalle de tareas para los enlaces de integración.
- [tests_jefe_fase6.py](./pagina/tests_jefe_fase6.py).
- [tests_jefe_fase1.py](./pagina/tests_jefe_fase1.py), únicamente para actualizar la expectativa del módulo que dejó de estar pendiente.

## Pruebas y resultados

Los resultados completos están en [RESULTADOS_TEST_JEFE_CUADRILLA_FASE_6.txt](./RESULTADOS_TEST_JEFE_CUADRILLA_FASE_6.txt).

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Roles y Fases 1–6: 66/66.
- Fase 6 específica: 7/7.
- Suite general: 477 pruebas, 427 aprobadas, 50 fallos históricos, 0 errores.
- No apareció ningún identificador de fallo nuevo frente a la referencia anterior.

## Limitaciones

- No se implementan notificaciones automáticas ni nuevas exportaciones.
- No existe todavía transferencia administrativa de incidencias abiertas entre responsables.
- No se inicia Mi asistencia ni la Fase 7.
- La reestructuración futura de 12 a 6 perfiles no fue iniciada.
- Los 50 fallos históricos quedan documentados y no fueron corregidos indiscriminadamente.

## Prueba manual

1. Ejecutar `manage.py migrate --settings=config.settings_sqlite` en un entorno SQLite de pruebas.
2. Iniciar sesión con un usuario del grupo Jefe de cuadrilla responsable de una cuadrilla activa.
3. Abrir `/jefe-cuadrilla/incidencias/` y verificar indicadores, filtros y estado vacío cuando corresponda.
4. Crear una incidencia general y otra asociada a un trabajador propio; comprobar la confirmación por redirección al detalle.
5. Asociar, cuando corresponda, una tarea de la misma cuadrilla.
6. Probar Pendiente → En revisión → Resuelta con solución y confirmación.
7. Probar cancelación sin motivo y con motivo.
8. Añadir un seguimiento y verificar que el historial anterior permanece.
9. Cambiar la cuadrilla o responsable y confirmar que los accesos se retiran según la autorización formal.
10. Verificar que no aparecen campos económicos, médicos, privados ni botones de escritura de asistencia o producción.

La Fase 6 queda finalizada. No se inicia la Fase 7.
