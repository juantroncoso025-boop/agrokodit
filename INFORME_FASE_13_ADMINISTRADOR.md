# Informe Fase 13 - Reportes generales

## Implementacion

Se creo `/administrador/reportes/` con 13 categorias: resumen, trabajadores, asistencia, cosechas, produccion, planillas, bodega, estructura laboral, precios, tareas, incidencias, RR. HH. e historial de exportaciones. El panel contiene filtros, indicadores, tabla paginada, grafico local y enlaces PDF/XLSX/CSV.

Las consultas reutilizan los modelos existentes. `Cosecha` es la fuente de kilos y bines y `EntregaCapacho` la fuente de capachos. El inventario solo considera existencias inicializadas y no convierte recepciones historicas en stock. Asistencia distingue ausencias registradas de falta de registro y devuelve N/D cuando no existe denominador acreditado.

## Seguridad

El acceso exige Administrador activo, rol unico y permiso especifico `consultar_reportes_generales`. Las exportaciones validan filtros, limitan a 5.000 filas, protegen CSV/XLSX contra formulas, usan respuestas privadas/no-store y crean auditoria obligatoria antes de entregar el archivo. Si falla la auditoria, la respuesta no se entrega.

Gerencia y los otros perfiles no reciben acceso nuevo. No se modificaron QR, asistencia automatica, produccion, `guardar_produccion`, `guardar_offline`, IndexedDB, Service Worker, planillas, precios historicos ni inventario.

## Pruebas

`pagina/tests_administrador_fase13.py`: 7/7 aprobadas, incluyendo firmas reales PDF/XLSX/CSV, proteccion de formulas CSV, auditoria fallida, filtros, aislamiento y ausencia de escrituras.

Comandos de validacion: `manage.py check` correcto; `makemigrations --check --dry-run` sin cambios; suite focal 7/7.

Suite general de referencia de Fase 12: 642 pruebas, 591 aprobadas, 51 fallos, 0 errores. Suite general final de Fase 13: 649 pruebas, 598 aprobadas, 51 fallos, 0 errores. El incremento de siete corresponde a la suite nueva.

Los 51 fallos corresponden a los identificadores historicos disponibles en el inventario. No se identifico un fallo nuevo atribuible a reportes generales. La comparacion esta respaldada por `INVENTARIO_FALLOS_REESTRUCTURACION.txt` y la salida completa de la suite.

## Archivos y migracion

Se agregaron `pagina/administrador_reportes_generales.py`, `pagina/tests_administrador_fase13.py`, la plantilla del panel, cinco documentos de Fase 13 y la migracion aditiva 0044. Se actualizaron rutas, menu, permiso y matrices administrativas.

## Limitaciones

La concurrencia Atlas, pruebas visuales de navegador, operaciones offline pendientes en dispositivos y atribucion historica completa de asignaciones requieren sus entornos especificos. No habia pagina de navegador compartida, por lo que la verificacion visual queda pendiente. Gerencia no se desarrolla en esta fase.

Fase 14 no iniciada.
