# Informe Fase 6 — Gestión de cosechas del Administrador

## Alcance

Se implementó exclusivamente la consola administrativa de cosechas en `/administrador/cosechas/`. Reutiliza `Cosecha`, `EntregaCapacho`, `Planilla`, `Trabajador`, `VariedadManzana`, `HistorialCosecha`, `guardar_con_historial`, `registrar_accion_segura` y el exportador existente.

Incluye consulta paginada de 50 registros, filtros backend por período, trabajador/RUT, huerto, cuadrilla, planillera, variedad, planilla, estado, origen y corrección; indicadores separados de capachos, kilos y bines; detalle, corrección auditada de registros abiertos, consulta de variedades y exportación privada CSV/XLSX/PDF.

## Reglas conservadas

- Capachos se consultan desde `EntregaCapacho`; kilos y bines desde `Cosecha`, sin sumar unidades ni duplicar relaciones.
- Las correcciones conservan el precio histórico de producción, no modifican tarifas, asistencia, inventario ni planillas.
- Planillas cerradas no admiten registro ni corrección y nunca se reabren desde esta consola.
- El registro administrativo de capachos permanece bloqueado: el flujo existente puede activar asistencia automática y no se duplicó ni alteró.
- No se modificaron `guardar_produccion()`, `guardar_offline()`, QR permanentes, sincronización offline ni reglas automáticas Cosechero/Planillera.
- Las exportaciones son privadas, limitadas a 5.000 filas, protegen CSV contra fórmulas y exigen auditoría antes de entregar el archivo.

## Rutas y seguridad

`/administrador/cosechas/`, `/registrar/`, `/<id>/`, `/<id>/corregir/`, `/variedades/` y `/reporte/` son exclusivas del Administrador activo con permisos efectivos. Las escrituras usan POST/CSRF, transacción, bloqueo del registro y motivo obligatorio. No existe eliminación permanente.

## Pruebas

- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: aprobado, sin cambios.
- Fase 6: **11/11 aprobadas**.
- Suite completa SQLite aislada: **564 descubiertas, 513 aprobadas, 51 fallos, 0 errores**. La suite anterior era 553; las 11 nuevas explican el incremento.
- Los 51 fallos permanecen dentro del inventario histórico de reestructuración; no se corrigieron ni se eliminaron pruebas. No se evidenció un fallo nuevo de Fase 6.
- La regresión combinada Admin Fases 2–6, QR y offline ejecutó 109 pruebas y reportó 18 fallos históricos de esos mismos dominios; la nueva suite y las fases administrativas permanecieron aprobadas.

## Limitaciones reales

No se implementó registro administrativo de capachos por el riesgo de alterar la asistencia automática. El modelo de variedad no tiene estado activo, por lo que esta fase solo consulta variedades y enlaza el flujo descriptivo existente. No se ejecutó prueba visual de navegador porque no había páginas compartidas. No se inició la Fase 7.
