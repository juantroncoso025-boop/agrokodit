# Informe Fase 10 — Huertos y cuadrillas

## Estado

Fase 10 implementada exclusivamente. No se inició Fase 11. No se modificaron datos reales, Atlas, QR, asistencia automática, producción histórica ni sincronización offline.

## Implementación

- Panel administrativo integrado en `/administrador/` y ruta `/administrador/huertos-cuadrillas/`.
- Gestión de huertos y cuadrillas con códigos únicos, estado activo, huerto activo y responsable Jefe de cuadrilla efectivo.
- Asignación individual reutilizando `aplicar_asignacion()`; se conservan campos heredados y evidencia histórica.
- Indicadores de estado, asignaciones, trabajadores sin estructura, responsables faltantes, planillas abiertas e inconsistencias.
- Detalle de huerto/cuadrilla con producción acreditada, separando `Cosecha.kilos/bins` de `EntregaCapacho.cantidad`.
- Exportaciones CSV, XLSX y PDF limitadas a 5.000 filas, con encabezado privado, protección de fórmulas del exportador existente y auditoría obligatoria.

## Seguridad

Todas las operaciones requieren usuario activo, rol efectivo Administrador y permiso `pagina.gestionar_asignaciones`. Las escrituras usan POST/CSRF y transacción. Si falla la auditoría, la operación revierte. No hay eliminación de huertos, cuadrillas o historial. La desactivación conserva el estado original antes de validar dependencias, bloqueando trabajadores/equipos activos y planillas abiertas.

## Pruebas

- `manage.py check`: aprobado.
- `manage.py test pagina.tests_administrador_fase10` en `config.settings_sqlite`: **10/10 aprobadas**.
- La prueba inicial con `config.settings` fue bloqueada por la configuración Atlas predeterminada antes de ejecutar casos; se repitió con SQLite aislada.
- Suite general posterior: **615 pruebas, 564 aprobadas, 51 fallos, 0 errores**. Las 10 pruebas nuevas explican el aumento desde 605; el conteo de fallos no aumentó. El detalle de identificadores debe contrastarse con el inventario histórico completo, no con salidas truncadas.

## Limitaciones

No se creó modelo de cuartel porque el modelo actual lo conserva como texto en `Planilla`; no se implementó transferencia administrativa de tareas/incidencias; no se realizaron pruebas de navegador visual ni Atlas.
