# Plan de migración segura de perfiles

No ejecutar durante Etapa 1.

## Principios

La migración será segura, reversible, idempotente, auditable, no destructiva y sin elevación automática de privilegios. Los nombres históricos se conservarán en auditoría. Un cargo laboral no desencadena conversión automática de cuenta.

## Fases propuestas

1. Inventariar usuarios, grupos, permisos directos, `is_staff`, `is_superuser`, ficha `Trabajador`, RUT, cargo laboral, cuadrilla, huerto, planillera, supervisor y actividad.
2. Ejecutar un comando de **dry-run** que produzca plan candidato, conflictos y cuentas sin destino; no escribir usuarios.
3. Revisar manualmente cuentas ambiguas, cuentas con varios grupos, superusuarios, cuentas inactivas y Operario agrícola.
4. Aplicar migración transaccional por lotes, registrando rol anterior, rol propuesto, actor, motivo y resultado.
5. Verificar permisos efectivos, rutas, menús, QR, offline, auditoría e historial.
6. Habilitar rollback por lote y comparar conteos antes/después.

## Reglas de asignación preliminares

- Los cuatro perfiles desarrollados se conservan solo cuando exista evidencia de cuenta y función.
- Encargado de producción no se convierte automáticamente en Jefe ni Administrador.
- Encargado de bodega se propone Administrador solo con revisión administrativa.
- Supervisor de campo se propone Jefe solo si existe cuadrilla formal y responsable actual compatible.
- Operario agrícola queda pendiente; no se convierte automáticamente en Cosechero.
- Cuentas con múltiples roles, RUT duplicado, ficha ausente o permisos directos incompatibles quedan bloqueadas para revisión.
- Nunca eliminar grupos históricos durante la migración; primero crear compatibilidad y registrar trazabilidad.

## Rollback y auditoría

Cada lote debe tener snapshot lógico de grupos, permisos directos, `is_staff`, activo y relaciones relevantes. La operación debe ser atómica por lote, fallar cerradamente si no puede auditarse y permitir restaurar el estado anterior sin borrar registros históricos.

## Pruebas previas

SQLite aislada; pruebas de matriz de permisos, rutas, exportaciones, QR, asistencia automática, offline, auditoría y privacidad. Después, entorno Atlas controlado, navegador real, QR físico y validación de sincronización. No usar datos reales para simulación.
# Addendum Etapa 2 — preparación sin ejecución

La migración real sigue bloqueada hasta una etapa posterior. La implementación de esta etapa
solo añade el registro central, la compatibilidad explícita, el panel de Gerencia y pruebas.

Casos que deben quedar en revisión manual: múltiples grupos, permisos directos incompatibles,
cuentas sin ficha laboral, RUT duplicados, cuentas inactivas, superusuarios, supervisores sin
cuadrilla formal, operarios agrícolas y privilegios incompatibles. No se ejecutó dry-run sobre
usuarios reales, no se modificaron migraciones históricas y no se eliminaron grupos, usuarios,
permisos ni registros.

La migración futura deberá conservar el rol histórico en auditoría, ser reversible, idempotente,
auditable y repetible en modo dry-run.
## Addendum de validación final de Etapa 2

La migración de cuentas continúa sin ejecutarse. Los siete grupos históricos permanecen, no se elevan privilegios y los nombres históricos deben conservarse en auditoría. La suite final queda en 497/447/50/0; los 50 fallos restantes deben revisarse antes de cualquier migración reversible o dry-run sobre usuarios reales.
## Addendum Etapa 3 — precondiciones de migración

La migración de cuentas sigue sin ejecutarse. Antes de migrar deberán conservarse los nombres históricos de roles, la evidencia de asignaciones, la pertenencia temporal de cuadrillas y los permisos del padrón de Planillera. Los casos con grupos múltiples continúan sin acceso efectivo. La nueva referencia general es 507 pruebas descubiertas, 51 fallos y 0 errores; los fallos deben revisarse antes de cualquier dry-run sobre usuarios reales.
### Dependencia incorporada en Fase 6

La consola de cosechas no migra cuentas ni cambia perfiles. Las operaciones administrativas exigen Administrador activo, permiso efectivo, planilla abierta y auditoría obligatoria. Las cuentas antiguas conservan su comportamiento temporal; no se elevan privilegios ni se reasignan trabajadores, cuadrillas o planilleras.
