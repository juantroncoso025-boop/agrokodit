# Modelo de Huertos y Cuadrillas AgroKODIT — Fase 10

## Alcance implementado

- Se reutilizan `Huerto`, `Cuadrilla`, `Trabajador`, `HistorialAsignacion`, `Planilla`, `Cosecha` y `EntregaCapacho`.
- Ruta principal: `/administrador/huertos-cuadrillas/`.
- La autoridad efectiva es Administrador + `pagina.gestionar_asignaciones`; cargos, grupos antiguos, `is_staff` y URL directa no conceden acceso.
- Las asignaciones pasan por `aplicar_asignacion()` y generan `HistorialAsignacion` y `AuditoriaAccion` dentro de una transacción.
- Huertos y cuadrillas no se eliminan. La desactivación se bloquea cuando existen trabajadores/equipos activos o planillas abiertas.
- El responsable de cuadrilla debe ser una cuenta activa cuyo rol efectivo sea Jefe de cuadrilla.
- La producción se consulta por evidencia: kilos y bins desde `Cosecha`; capachos desde `EntregaCapacho`. No se crea stock ni se mezclan unidades.

## No implementado en esta fase

- Transferencia administrativa de tareas o incidencias abiertas (Fase 12).
- Modificación del protocolo offline, QR, asistencia automática, contratos, perfiles o datos históricos.
- Cuarteles como entidad nueva: el sistema actual conserva `Planilla.cuartel` textual.

## Rutas

### Fase 10.1

Se incorporaron asignaciones multiples, reasignaciones con fecha y motivo, gestion de Planilleras, responsables efectivos, historial paginado e inconsistencias. Las operaciones multiples son atomicas y usan una referencia comun. Retirar una Planillera limpia el padron vigente; no se transfieren tareas o incidencias abiertas. Las fichas laborales no se eliminan permanentemente.

Además del panel, se habilitaron CRUD de huertos y cuadrillas, asignación individual, detalles y exportación CSV/XLSX/PDF privada con auditoría obligatoria.
