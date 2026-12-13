# Informe Fase 10.1 — Administrador

## Alcance

Se completó la gestión estructural sobre los modelos existentes de `Huerto`, `Cuadrilla`, `Trabajador`, `HistorialAsignacion`, `Planilla`, `Cosecha` y `EntregaCapacho`. No se creó un padrón paralelo ni se modificaron QR, asistencia automática, producción, planillas u operaciones offline.

## Implementación

- Asignación múltiple atómica con fecha efectiva, motivo y referencia común de operación.
- Reasignación individual/múltiple conservando historial; el responsable nuevo debe ser un Jefe activo y efectivo.
- Consola de Planilleras: huertos autorizados, trabajadores/cuadrillas, planillas abiertas, asignación y retiro.
- El retiro de una Planillera elimina la relación vigente del padrón de trabajadores afectados y registra auditoría.
- Historial cronológico paginado de asignaciones.
- Detección de huerto/cuadrilla inactivos, inconsistencia de huerto y responsable sin rol efectivo.
- Exportaciones privadas auditadas para trabajadores, cuadrillas, Planilleras, responsables, inconsistencias, historial y producción. Las fuentes de producción permanecen separadas: `EntregaCapacho` para capachos y `Cosecha` para kilos/bines.

## Seguridad corregida

- Las rutas antiguas de recepción y movimientos quedan bloqueadas cuando Atlas está activo y no existe acreditación explícita de integridad de inventario (`INVENTARIO_MONGODB_INTEGRIDAD_ACREDITADA=False`).
- La eliminación permanente de trabajadores queda bloqueada; se conserva la ficha, la cuenta y el historial.
- Cambios de perfil, estado de cuenta y restablecimiento de contraseña invalidan sesiones activas del usuario afectado.
- Todas las escrituras nuevas exigen Administrador efectivo, permiso, POST/CSRF, transacción y auditoría obligatoria.

## Pruebas

- Fase 10: 10/10.
- Fase 10.1: 9/9.
- Ejecución completa posterior: 624 pruebas, 567 aprobadas, 57 fallos, 0 errores.
- Los 51 fallos históricos continúan inventariados. Los 6 adicionales son expectativas antiguas de eliminación permanente de trabajadores, incompatibles con la regla de conservación permanente; no se modificaron las pruebas para ocultarlos.
- Salida completa: [RESULTADOS_TEST_ADMINISTRADOR_FASE_10_1_SALIDA_COMPLETA.txt](./RESULTADOS_TEST_ADMINISTRADOR_FASE_10_1_SALIDA_COMPLETA.txt).
- Repetición final completa: [RESULTADOS_TEST_ADMINISTRADOR_FASE_10_1_SALIDA_COMPLETA_FINAL.txt](./RESULTADOS_TEST_ADMINISTRADOR_FASE_10_1_SALIDA_COMPLETA_FINAL.txt).

## Limitaciones

La transferencia administrativa de tareas/incidencias abiertas, la gestión general de configuración y la acreditación de integridad Atlas siguen pendientes. La visualización de plantilla fue validada por pruebas Django; no hubo navegador compartido para una revisión visual manual.

## No iniciada

La Fase 11 no se inicia.
