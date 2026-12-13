# Informe Fase 8 — Jefe de cuadrilla

Fecha: 2026-12-11  
Entorno: SQLite aislada, Python 3.11.0. No se usaron datos reales ni MongoDB Atlas.

## Implementación

- Se añadieron los módulos de solo lectura `/jefe-cuadrilla/reportes/` y `/jefe-cuadrilla/historial/`.
- El panel del Jefe enlaza ambos módulos y se añadió historial individual en `/jefe-cuadrilla/historial/trabajador/<id>/`.
- Se implementaron los doce reportes: trabajadores, asistencia, ausencias, retrasos, producción, rendimiento, tareas, cumplimiento, incidencias, resolución/seguimiento, resumen operativo y Mi asistencia.
- La autorización se resuelve exclusivamente con el usuario autenticado, permisos específicos y cuadrillas activas cuyo responsable actual es ese usuario.
- La evidencia histórica se obtiene de `HistorialAsignacion`; los registros sin evidencia se excluyen.
- `Mi asistencia` se resuelve con la ficha personal autenticada y no depende de cuadrillas.

## Indicadores y fórmulas

- Asistencia: `100 × (presentes + retrasos) / (trabajadores autorizados × días del intervalo)`. Ausencias explícitas y días sin registro se mantienen separados.
- Días sin registro: denominador anterior menos pares trabajador/día con registro; no se cuentan como ausencia.
- Cumplimiento: `100 × tareas completadas / tareas no canceladas`; con denominador cero se muestra N/D.
- Rendimiento: kilos por trabajador con producción autorizada, conservando `Decimal`.
- Capachos proviene únicamente de `EntregaCapacho`; kilos y bines provienen únicamente de `Cosecha`. No se duplican entre ambos modelos.
- Se muestran activos/inactivos, presentes/ausentes/retrasos, producción, estados de tareas, tareas vencibles por fecha, estados/prioridades de incidencias y resoluciones cuando existen.

## Filtros, tablas y gráficos

Se validan en backend período, intervalo, cuadrilla, trabajador/RUT, nombre, cargo, planillera, asistencia/origen, categoría/estado/prioridad. Las tablas usan paginación estable de 50. Los datos de gráfico se derivan de las mismas consultas filtradas y no usan servicios externos ni datos ficticios.

## Exportaciones y privacidad

PDF, XLSX y CSV reutilizan `exportar_tabla`. Se excluyen tarifas, precios, remuneraciones, contratos, documentos, diagnósticos, credenciales, tokens y auditoría global. CSV antepone apóstrofe a valores que puedan interpretarse como fórmulas; XLSX fuerza las celdas de texto. La exportación está limitada por `REPORTES_MAX_EXPORT`, es privada/no-store y registra auditoría obligatoria antes de entregar el archivo; si la auditoría falla, la respuesta no se entrega.

## Historial

El historial central combina únicamente historiales existentes de asistencia, producción, asignaciones, tareas e incidencias. Se ordena cronológicamente y no reconstruye acontecimientos sin evidencia. El historial individual aplica la misma comprobación de pertenencia y conserva la evidencia de asignación.

## Permisos y archivos

Permisos nuevos: `pagina.consultar_reportes_jefe` y `pagina.consultar_historial_jefe`, otorgados únicamente al grupo Jefe de cuadrilla. Migración aditiva: `pagina/migrations/0039_alter_trabajador_options.py`.

Archivos principales: `pagina/jefe_fase8.py`, `pagina/urls.py`, `pagina/jefe.py`, `pagina/models.py`, `pagina/roles.py`, `pagina/templates/pagina/jefe_reportes.html`, `pagina/templates/pagina/jefe_historial.html`, `pagina/templates/pagina/jefe_historial_individual.html`, `pagina/templates/pagina/panel_jefe.html` y `pagina/tests_jefe_fase8.py`.

## Pruebas

- `check`: OK.
- `makemigrations --check --dry-run`: OK.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Roles y Fases 1–7 más Fase 8: 74/74.
- Fase 8 aislada: 3/3.
- Suite general posterior: 485 pruebas, 435 aprobadas, 50 fallos, 0 errores.
- Los 50 fallos coinciden con los identificadores históricos de la referencia de 482 pruebas; no se modificaron expectativas ni se eliminaron pruebas.

## Limitaciones

No se inicia la Fase 9, la transferencia administrativa de tareas/incidencias abiertas ni la reestructuración de perfiles. No se modificaron asistencia automática, QR, capachos, kilos/bines, planillas, inventario, Atlas ni sincronización offline. La consulta de seguimiento usa los historiales de incidencia existentes; no crea eventos faltantes.

## Prueba manual

Usar una cuenta Jefe con una o más cuadrillas formalmente asignadas, abrir el panel, consultar cada tipo de reporte con intervalo y filtros, revisar que trabajador/cuadrilla ajenos devuelvan únicamente datos vacíos o 404, descargar los tres formatos, comprobar la auditoría y abrir el historial central e individual. Repetir con un Jefe sin cuadrillas y con `Mi asistencia` sin asignaciones.

La Fase 8 queda finalizada. No se inicia la Fase 9.
