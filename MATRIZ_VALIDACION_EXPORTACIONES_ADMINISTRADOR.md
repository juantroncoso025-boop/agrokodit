# Matriz de validación de exportaciones — Fase 13

| Control | Implementación | Prueba |
|---|---|---|
| Autenticación/rol/permiso | `_exigir_admin()` y `consultar_reportes_generales` | acceso autorizado, otros roles e inactivo |
| Filtros | `_rango()` y validación de IDs/fechas | filtros válidos e inválidos |
| Límite | `MAX_FILAS = 5000`; se rechaza exceso | límite de exportación |
| CSV | UTF-8 BOM y prefijo `'` para `=`, `+`, `-`, `@` | lectura y fórmula segura |
| XLSX | `exportar_tabla`, celdas textuales seguras | lectura de firma XLSX |
| PDF | `exportar_tabla`/ReportLab | lectura de firma PDF |
| Privacidad | `private, no-store`, sin almacenamiento local | cabeceras y ausencia de contenido sensible |
| Auditoría | `registrar_accion_segura` antes de devolver respuesta | fallo de auditoría bloquea entrega |
| Historial | solo metadatos en `AuditoriaAccion` | reporte de exportaciones |

La auditoría no guarda el archivo ni sus filas completas. No se usa localStorage, IndexedDB ni Service Worker para persistir reportes.
