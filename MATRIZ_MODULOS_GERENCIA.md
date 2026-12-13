# Matriz de módulos de Gerencia

| Módulo | Estado | Ruta / alcance |
|---|---|---|
| Panel ejecutivo | Implementado | `/gerencia/`; indicadores reales, filtros y gráficos locales. |
| Trabajadores | Implementado | Consulta agregada, sin documentos privados ni edición. |
| Asistencia | Implementado | Consulta de registros, horas acreditadas y porcentaje; sin registrar/corregir/validar. |
| Producción y cosechas | Implementado | Kilos/bines desde `Cosecha`, capachos desde `EntregaCapacho`, sin duplicación. |
| Huertos y cuadrillas | Implementado | Distribución y rendimiento; sin crear, modificar ni reasignar. |
| Planillas | Implementado | Consulta de abiertas/cerradas y producción asociada; sin cambios. |
| Bodega e inventario | Implementado con N/D | Existencias inicializadas, movimientos y alertas consultables; no se inventa stock. |
| Análisis económico | Implementado con observaciones | Precios vigentes/históricos y valorización acreditada; no utilidad ni remuneración. |
| Tareas e incidencias | Implementado | Estados, prioridades y cumplimiento; sólo consulta. |
| Reportes ejecutivos | Implementado | 10 tipos de consulta, filtros, 50 por página y PDF/XLSX/CSV auditado. |

Pendientes: validación visual, Atlas real, QR físico, rendimiento productivo y despliegue HTTPS. No se declara implementada la funcionalidad operativa de colleras/labores agrícolas.
