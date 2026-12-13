# Informe de colleras y labores agrícolas — Etapa 6

## Implementación

Se añadieron `Collera`, `HistorialCollera`, `LaborAgricola` y `AsignacionLaborAgricola` sobre los modelos existentes de `Trabajador`, `Huerto`, `Cuadrilla` y `TareaLaboral`. No se creó un padrón paralelo.

Las colleras exigen dos trabajadores activos de la misma cuadrilla, código, nombre, huerto, responsable y motivo. La validación impide que un trabajador pertenezca a dos colleras activas. Las modificaciones y desactivaciones conservan historial y no eliminan datos.

Las labores incluyen cosecha, poda, riego, raleo, limpieza, plantación, fertilización, mantenimiento y otras labores; registran fecha, huerto, cuadrilla, collera opcional, trabajadores, responsable, estado, avance, observaciones e inicio/finalización. La relación opcional con `TareaLaboral` evita duplicar el módulo existente.

## Permisos y aislamiento

- Administrador: gestión completa auditada.
- Recursos Humanos: gestión de colleras y asignaciones laborales.
- Jefe de cuadrilla: consulta de colleras de sus cuadrillas y gestión de labores de sus cuadrillas.
- Planillera: consulta de colleras y labores de trabajadores autorizados.
- Cosechero: consulta sólo de su collera y labores asignadas.
- Gerencia: consulta, indicadores y reportes.

Cada escritura usa POST, transacción, validación backend y auditoría obligatoria. El fallo de auditoría revierte la operación. Crear o completar una labor no genera asistencia, producción, remuneraciones ni movimientos de inventario.

## Rutas

- `/colleras/`
- `/colleras/crear/`, `/colleras/guardar/`
- `/colleras/<id>/editar/`, `/colleras/<id>/desactivar/`
- `/labores-agricolas/`
- `/labores-agricolas/crear/`, `/labores-agricolas/guardar/`
- `/labores-agricolas/<id>/estado/`

## Limitaciones

La cámara QR física, desconexión real, Atlas de pruebas autorizado y validación visual requieren un entorno externo no disponible. No se modificaron QR, asistencia automática, producción, offline ni registros reales.
