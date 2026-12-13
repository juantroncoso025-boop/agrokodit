# Informe Fase 9 — Bodega e inventario

## Implementación

Se implementó `/administrador/bodega/` como panel exclusivo del Administrador. Reutiliza `RecepcionBodega`, `guardar_producto()`, `Cosecha`, `VariedadManzana`, `AuditoriaAccion` y exportadores existentes. Incluye consulta de recepciones, existencias confirmadas, productos, bodegas, movimientos, indicadores y reportes CSV/XLSX/PDF privados.

La migración `0040_bodegainventario_categoriainventario_loteinventario_and_more.py` agrega modelos de inventario sin migrar datos reales ni convertir recepciones antiguas en stock.

## Funciones

- Bodegas y productos con códigos únicos.
- Unidades independientes: no se mezclan kilos, litros, unidades, bins ni capachos.
- Entradas y salidas auditadas con saldo anterior/posterior.
- Saldo inicial solo por conteo físico confirmado.
- Recepción parcial integrada con movimiento idempotente.
- Transferencias atómicas con salida y entrada vinculadas.
- Ajustes compensatorios con motivo.
- Despachos y préstamos representados en modelos; la interfaz completa de despacho/préstamo queda parcial para la siguiente iteración del alcance administrativo.
- Historial de movimientos de solo lectura.

## Seguridad y privacidad

El backend exige usuario activo, rol Administrador y permiso efectivo. Todas las escrituras usan POST/CSRF, transacciones, auditoría obligatoria e idempotencia. No se habilitan accesos nuevos a Cosechero, Planillera, RR. HH., Jefe ni Gerencia. No se inventa stock inicial ni se genera asistencia, producción, QR u operaciones offline.

## Validación final

- `check`: aprobado.
- `makemigrations --check --dry-run`: sin cambios.
- Pruebas específicas de Fase 9: 12/12.
- Regresión Bodega existente: 15/15.
- Suite general: 596 pruebas, 545 aprobadas, 51 fallos, 0 errores.
- Referencia previa: 584 pruebas, 533 aprobadas, 51 fallos, 0 errores.
- El incremento corresponde exactamente a las 12 pruebas nuevas; no apareció un identificador de fallo nuevo atribuible a esta fase.

## Estado y limitaciones

Panel, modelos, movimientos, recepción integrada y exportaciones: implementados. Gestión visual completa de despachos, préstamos, alertas por vencimiento, ajustes y transferencias: parcial mediante servicios/modelos, con ampliación posterior pendiente. SQLite no prueba por sí sola concurrencia de MongoDB Atlas. No hubo navegador compartido para prueba visual. No se inicia Fase 10.
