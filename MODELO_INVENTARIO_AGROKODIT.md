# Modelo de inventario AgroKODIT — Fase 9

## Fase 9.1

Se completaron las interfaces y servicios de despachos, préstamos, devoluciones, transferencias, ajustes, alertas, historial y reportes operativos. Los despachos se mantienen en borrador hasta confirmación; las líneas repetidas se agrupan antes de descontar. Préstamos y devoluciones generan movimientos vinculados; devoluciones deterioradas quedan bloqueadas sin reincorporación automática. Transferencias generan salida y entrada atómicas. Ajustes son compensatorios y auditados.

Alertas derivadas: stock bajo/agotado, existencia no inicializada, lotes próximos a vencer o vencidos, préstamos pendientes y atrasados. El umbral de vencimiento es configurable, con 30 días por defecto. Los lotes vencidos no permiten salidas ordinarias.

Se añadió migración aditiva `0041_ajusteinventario_tipo_and_more.py`. No se crean existencias históricas ni reservas ficticias. La concurrencia en SQLite se prueba; la equivalencia completa con MongoDB Atlas permanece pendiente de un entorno aislado compatible y las escrituras inseguras deben mantenerse bloqueadas allí hasta acreditación.

## Modelos reutilizados

- `RecepcionBodega`: recepción existente, conservada; las recepciones históricas no crean stock.
- `Cosecha`, `Planilla` y `VariedadManzana`: origen y trazabilidad de recepciones/variedades.
- `AuditoriaAccion` y `registrar_accion_segura`: historial obligatorio append-only.

## Modelos aditivos

`BodegaInventario`, `CategoriaInventario`, `UnidadMedidaInventario`, `ProductoInventario`, `LoteInventario`, `ExistenciaInventario`, `MovimientoInventario`, `DespachoInventario`, `DetalleDespachoInventario`, `TransferenciaInventario`, `AjusteInventario` y `PrestamoHerramientaInventario`.

Las existencias se distinguen por bodega, producto y lote. Los productos conservan unidad, categoría, mínimo, control de lote y relación opcional con `VariedadManzana`. Los movimientos guardan cantidad Decimal, saldo anterior/posterior, responsable, motivo, referencia e idempotencia única.

## Fórmulas y reglas

- Entrada: `saldo posterior = saldo anterior + cantidad`.
- Salida: `saldo posterior = saldo anterior - cantidad`; si resulta negativa, se rechaza dentro de la transacción.
- Stock disponible = saldo confirmado; no existen reservas implementadas.
- Stock bajo = saldo positivo menor o igual al stock mínimo.
- No se suman kilos, litros, unidades, bins ni capachos entre sí.
- Un saldo inicial solo se crea mediante movimiento confirmado con motivo; ausencia de existencia significa inventario no inicializado, no cero confirmado.

## Recepciones e idempotencia

La entrada de recepción reutiliza `guardar_producto()` y agrega un movimiento solo por la cantidad recibida. El mismo UUID devuelve la operación existente; un UUID con datos distintos se rechaza. Recepción, movimiento, existencia y auditoría comparten transacción. Un fallo de auditoría revierte todo.

## Migración y seguridad

La migración `0040_bodegainventario_categoriainventario_loteinventario_and_more.py` es aditiva y no transforma recepciones antiguas. Solo Administrador con permiso efectivo `pagina.gestionar_bodega` accede al módulo nuevo. Los otros cinco perfiles no reciben permisos nuevos. SQLite no demuestra bloqueos equivalentes a MongoDB Atlas; la operación usa transacciones y `select_for_update` cuando el backend lo permite.

No se modifican asistencia automática, QR, producción, precios históricos, planillas cerradas, IndexedDB, Service Worker ni `guardar_offline()`.
