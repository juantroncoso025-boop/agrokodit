# Informe Fase 9.1 — Finalización de Bodega e Inventario

## Estado

Fase 9.1 implementada. No se inicia la Fase 10. Se reutilizó el inventario de Fase 9 y `RecepcionBodega`/`guardar_producto()`; no se reconstruyó el módulo ni se transformaron recepciones históricas en stock.

## Funcionalidades

- Despachos: borrador, detalle, edición mientras están en borrador, confirmación, cancelación, agrupación de líneas repetidas, descuento auditado e historial.
- Herramientas: préstamo con bodega, trabajador, cantidad, estado físico y fecha prevista; devolución parcial/completa con movimiento de entrada vinculado. Deterioradas/cuarentena quedan bloqueadas para reincorporación automática.
- Transferencias: salida y entrada atómicas entre bodegas distintas, sin cambiar el total.
- Ajustes: conteo, merma, deterioro, pérdida y corrección autorizada mediante movimiento compensatorio.
- Alertas: stock bajo/agotado, no inicializado, vencimiento de lotes, préstamos pendientes/atrasados y umbral configurable de 30 días.
- Historial y reportes CSV/XLSX/PDF privados para movimientos, despachos, préstamos, transferencias, ajustes y alertas.

## Rutas y seguridad

Todas las rutas nuevas están bajo `/administrador/bodega/`, exigen Administrador activo y `pagina.gestionar_bodega`, usan POST/CSRF para escrituras, transacciones y `registrar_accion_segura`. Cosechero, Planillera, RR. HH., Jefe y Gerencia no reciben permisos nuevos. No se habilita Encargado de bodega.

## Integridad

Los borradores no afectan existencias. Las salidas validan catálogo, lote, vencimiento y saldo dentro de transacción. Los lotes vencidos quedan excluidos de salidas ordinarias. No se editan movimientos confirmados. No se inventan saldos iniciales, reservas, fechas ni datos reales.

## Recepciones

`guardar_producto()` crea/reutiliza `RecepcionBodega`; `registrar_recepcion_inventario()` asocia la bodega y crea la entrada idempotente. Se conservan parciales, Decimal, límites de cantidad, auditoría y rollback. Las rutas históricas siguen protegidas por su autorización existente; la integración nueva solo se ofrece en la ruta administrativa.

## Migración

Migración aditiva `0041_ajusteinventario_tipo_and_more.py`. No se ejecutó contra datos reales ni Atlas.

## Riesgos y limitaciones

La concurrencia fue validada en SQLite con bloqueos disponibles. No se conectó a MongoDB Atlas; la equivalencia de transacciones multi-documento, `select_for_update` y restricciones únicas requiere un entorno de integración aislado. Hasta esa acreditación no debe habilitarse escritura insegura en producción. No se modificaron asistencia automática, QR, producción, precios, planillas cerradas, IndexedDB, Service Worker ni `guardar_offline()`.

## Archivos principales

`pagina/models.py`, `pagina/inventario.py`, `pagina/administrador_bodega.py`, `pagina/urls.py`, `pagina/migrations/0041_ajusteinventario_tipo_and_more.py`, plantillas administrativas, `pagina/tests_administrador_fase9_1.py` y documentación de inventario/matrices.
