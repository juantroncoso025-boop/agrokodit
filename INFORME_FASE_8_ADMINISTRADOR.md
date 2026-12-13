# Informe Fase 8 — Gestión de planillas

## Alcance

Se implementó `/administrador/planillas/` como consola administrativa de consulta, reutilizando `Planilla`, `Cosecha`, `EntregaCapacho`, `Trabajador`, `VariedadManzana`, `OperacionOffline`, `RecepcionBodega`, auditoría y exportadores existentes. Incluye filtros diarios/semanales/mensuales e intervalo, listado, detalle, paginación de 50, indicadores, revisión de inconsistencias y exportación CSV/XLSX/PDF.

Capachos se calculan exclusivamente con `EntregaCapacho.cantidad`; kilos y bines exclusivamente con `Cosecha.kilos` y `Cosecha.bins`. No se suman unidades distintas ni se duplican relaciones. Las inconsistencias son indicadores de revisión, no estados persistentes ni reconstrucciones históricas.

## Seguridad y reglas protegidas

- Requiere usuario activo, rol efectivo Administrador y permiso `pagina.view_planilla` en backend.
- Planillas cerradas permanecen de solo lectura: no se agregan, corrigen ni eliminan registros, no se cambian responsables/fechas y no se reabren.
- El cierre administrativo permanece bloqueado porque el servidor no puede acreditar operaciones IndexedDB pendientes en dispositivos desconectados. El cierre operativo sigue en el flujo existente de Planillera.
- No se modificaron `guardar_produccion()`, `guardar_offline()`, asistencia automática, QR, precios históricos, IndexedDB, Service Worker ni protocolo offline.
- Exportaciones: máximo 5.000 planillas, `private, no-store`, auditoría obligatoria y protección de fórmulas CSV.
- Bodega solo se consulta por recepciones relacionadas con evidencia; no se crea stock, inventario ni movimiento.

## Archivos

`pagina/administrador_planillas.py`, `pagina/tests_administrador_fase8.py`, `pagina/urls.py`, `pagina/views.py`, `pagina/templates/pagina/administrador_planillas.html`, `pagina/templates/pagina/administrador_planilla_detalle.html`, matrices e inventario.

## Validación y limitaciones

`manage.py check`: aprobado. `makemigrations --check --dry-run`: sin cambios. Fase 8: 10/10 pruebas aprobadas. Suite completa posterior: **584 pruebas, 533 aprobadas, 51 fallos y 0 errores**. Los 51 identificadores coinciden con el inventario histórico disponible; no apareció uno nuevo de Fase 8. SQLite no demuestra equivalencia de bloqueos concurrentes de producción; por eso el cierre administrativo está bloqueado. No hubo navegador compartido para prueba visual.

La referencia previa es 574 pruebas, 523 aprobadas, 51 fallos y 0 errores. Los identificadores históricos se conservan en `INVENTARIO_FALLOS_REESTRUCTURACION.txt`; no se corrigieron ni se atribuyeron fallos sin evidencia. No se inicia Fase 9.
