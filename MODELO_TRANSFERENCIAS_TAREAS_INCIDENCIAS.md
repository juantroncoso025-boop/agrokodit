# Modelo de transferencias de tareas e incidencias — Fase 12

La transferencia es una operación administrativa explícita y auditable sobre registros abiertos. Reutiliza `TareaLaboral`, `IncidenciaLaboral`, sus asignaciones y sus historiales; `TransferenciaResponsabilidad` solo conserva la evidencia del cambio.

## Reglas

- Solo el Administrador activo puede iniciar una transferencia mediante POST/CSRF, motivo y confirmación.
- El nuevo responsable debe ser un Jefe de cuadrilla activo y responsable formal de la cuadrilla del registro.
- Se rechazan registros completados, resueltos o cancelados, responsables ambiguos, IDs ajenos y solicitudes repetidas.
- La transacción actualiza exclusivamente `jefe_responsable`; conserva cuadrilla, trabajadores, progreso, fechas, estado y asignaciones.
- Se crean historial y auditoría obligatorios. Un fallo de auditoría revierte el cambio completo.
- El responsable anterior deja de coincidir con el alcance actual del registro; el nuevo obtiene acceso únicamente por el registro transferido y su cuadrilla formal.
- Los historiales y transferencias no tienen rutas de edición o eliminación. La concurrencia se bloquea con `select_for_update`; la verificación Atlas queda pendiente porque estas pruebas usan SQLite.

## Rutas

`/administrador/tareas-incidencias/`, `/administrador/tareas-incidencias/incidencias/`, `/administrador/tareas-incidencias/transferir/`, `/administrador/tareas-incidencias/historial/` y `/administrador/tareas-incidencias/reporte/`.

La transferencia administrativa no reasigna trabajadores ni tareas abiertas por sí sola y no modifica asistencia, producción, planillas, QR, precios, inventario ni offline.
