# Catálogo de reportes generales — Fase 13

Ruta común: `/administrador/reportes/`. Permiso: `pagina.consultar_reportes_generales`; requiere Administrador autenticado, activo y con rol efectivo único. Cada consulta se filtra en backend, pagina a 50 y limita exportaciones a 5.000 filas.

| Reporte | Fuente | Filtros/columnas principales | Fórmula, denominador y unidad | Formatos/limitaciones |
|---|---|---|---|---|
| Resumen general | `Trabajador`, `Asistencia`, `EntregaCapacho`, `Cosecha`, `Planilla`, `RecepcionBodega`, inventario, tareas e incidencias | período; indicadores y fuentes | conteos persistidos; capachos en unidades, kilos Decimal, bines enteros; sin registro = N/D sin jornada acreditada | PDF/XLSX/CSV; no inventa stock |
| Trabajadores | `Trabajador`, `Huerto`, `Cuadrilla`, cuenta vinculada | estado, búsqueda/RUT | conteos de fichas; cargo no equivale a perfil | PDF/XLSX/CSV; sin secretos |
| Asistencia | `Asistencia` | período, trabajador/RUT | presentes/retrasos/ausencias sobre registros reales; horas solo entrada/salida compatible; denominador de jornada no acreditado = N/D | PDF/XLSX/CSV; no modifica |
| Cosechas | `Cosecha`, `EntregaCapacho` | período/trabajador | kilos y bines desde `Cosecha`; capachos desde `EntregaCapacho`, sin conversión | PDF/XLSX/CSV |
| Producción | `Cosecha` | período/trabajador | sumas Decimal por trabajador y planilla; rendimiento horario no se inventa | PDF/XLSX/CSV |
| Planillas | `Planilla`, relaciones de cosecha/entrega | período | abiertas/cerradas y relaciones existentes; offline de otros dispositivos no se presume | PDF/XLSX/CSV; solo lectura |
| Bodega e inventario | `ExistenciaInventario`, `MovimientoInventario` y modelos de bodega | datos confirmados | solo `inicializado=True`; cantidades no se mezclan entre unidades | PDF/XLSX/CSV; recepción histórica no crea stock |
| Huertos/cuadrillas | `Trabajador`, `Huerto`, `Cuadrilla` | estructura actual | atribución actual; historial de asignación permanece separado | PDF/XLSX/CSV; no reconstruye historia |
| Precios/tarifas | vigencias, `HistorialPrecioFruta`, `TarifaProduccion` | período | valor configurado/histórico separado; no es remuneración pagada | PDF/XLSX/CSV |
| Tareas laborales | `TareaLaboral`, transferencias | período | estados y cumplimiento; vencida no equivale a cancelada; denominador de cumplimiento documentado | PDF/XLSX/CSV |
| Incidencias | `IncidenciaLaboral`, seguimientos y transferencias | período | abiertas/urgentes y resolución solo si existen fechas | PDF/XLSX/CSV; excluye datos clínicos |
| Recursos Humanos | contratos y documentos como metadatos | período | conteos de vigencia; contenido privado excluido | PDF/XLSX/CSV; consulta mínima |
| Historial de exportaciones | `AuditoriaAccion` módulo `reportes_generales` | eventos del usuario | cuenta eventos y filas; no almacena archivos | PDF/XLSX/CSV; solo lectura |

Los gráficos locales del panel consumen el mismo resumen filtrado. No usan servicios externos ni datos ficticios.
