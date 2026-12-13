# Modelo de precios y tarifas AgroKODIT — Fase 11

## Fuentes existentes

- `PrecioFruta`: precio actual por variedad/unidad, Decimal y responsable.
- `HistorialPrecioFruta`: historial inmutable de cambios.
- `Cosecha.precio_kilo_produccion`, `Cosecha.valor_produccion` y `Cosecha.version_precio`: snapshot del precio usado en cada producción.
- `Cosecha.tarifa` y `Cosecha.unidad_pago`: tarifa laboral ya persistida, separada del valor productivo.

## Catálogos nuevos

- `PrecioFrutaVigencia`: variedad, unidad, moneda, valor Decimal, inicio, término opcional, responsable y motivo.
- `TarifaProduccion`: catálogo independiente para CLP/kg, CLP/capacho y CLP/bin. No define conversiones entre unidades.

Las vigencias superpuestas para la misma clave se rechazan. Un precio vigente se replica en `PrecioFruta` mediante `guardar_precio()` para nuevas cosechas; esa operación no modifica cosechas anteriores. Las vigencias futuras solo quedan programadas en el catálogo.

## Seguridad y límites

La ruta `/administrador/precios-tarifas/` requiere Administrador activo y efectivo. Las escrituras usan POST/CSRF, validación backend, motivo, transacción y auditoría. Historiales no se editan ni eliminan. PDF/XLSX/CSV son privados, auditados y `no-store`.

No se modificaron `guardar_produccion()`, `guardar_offline()`, IndexedDB, Service Worker, asistencia automática, QR, planillas cerradas ni valores históricos.

La valoración de tarifas nuevas permanece desconectada de producción protegida hasta una autorización específica y evidencia suficiente del protocolo offline.
