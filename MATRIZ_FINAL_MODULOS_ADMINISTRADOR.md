# Matriz final de módulos del Administrador

| # | Módulo | Estado actual | Evidencia / límite |
|---:|---|---|---|
| 1 | Usuarios y permisos | Implementado y verificado | Consola propia, perfiles efectivos y restricciones de privilegio. |
| 2 | Trabajadores | Implementado y verificado | Reutiliza modelos y servicios de RR. HH.; sin borrado permanente. |
| 3 | Asistencia y validación | Parcial / protegido | Consulta y validaciones existentes; operaciones no garantizadas permanecen bloqueadas. |
| 4 | Cosechas | Implementado | Reutiliza QR, precios históricos y producción existentes. |
| 5 | Producción | Implementado para consulta/gestión autorizada | Se conserva Decimal y no duplicación. |
| 6 | Planillas | Parcial | Consulta y exportación; planillas cerradas no admiten escritura/reapertura indebida. |
| 7 | Bodega e inventario | Implementado con observaciones | Movimientos auditados; validación Atlas/publicación pendiente. |
| 8 | Huertos y cuadrillas | Implementado | Asignaciones e historial; se conservan alcances formales. |
| 9 | Precios y tarifas | Implementado | Valores históricos protegidos; no se recalculan registros antiguos. |
| 10 | Tareas e incidencias | Implementado con observaciones | Transferencias auditadas; validación concurrente externa pendiente. |
| 11 | Reportes generales | Implementado | Filtros/exportaciones autorizados; privacidad y límites existentes. |
| 12 | Auditoría e historial | Implementado, sólo consulta | No se editan ni eliminan registros permanentes. |
| 13 | Configuración | Implementado sólo consulta | Disponible sin enlace de escritura; edición de configuración pendiente/bloqueada. |

No se encontró modelo ni flujo operativo real para colleras o labores agrícolas; sólo referencias textuales públicas. No se declara implementado.
