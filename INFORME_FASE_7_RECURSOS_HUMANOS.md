# Informe Fase 7 — Reportes de Recursos Humanos

Fecha de ejecución: 10/12/2026  
Alcance: exclusivamente módulo de Reportes. No se inició la Fase 8.

## Implementado

- Panel privado en `/recursos-humanos/reportes/` con indicadores reales de trabajadores, asistencia, porcentaje y denominador, jornadas sin salida, contratos, documentación, huertos y cuadrillas.
- Diferenciación explícita entre **Ausente** (estado registrado) y **Sin registro** (ausencia de registro confirmado por servidor).
- Filtros combinables por rango de fechas, búsqueda laboral, rol, estado de trabajador y estado de asistencia; límite configurable de rango (`REPORTES_MAX_DIAS`) y paginación de 50 filas.
- Exportación en PDF, XLSX y CSV desde los mismos datos filtrados y autorizados. Las exportaciones incluyen título, filtros, responsable y fecha de generación, se generan en memoria y llevan `Cache-Control: no-store, private`.
- Protección de CSV contra inyección de fórmulas mediante neutralización de valores que comienzan por `=`, `+`, `-` o `@`.
- Resumen individual sin archivos, remuneraciones ni diagnósticos médicos.
- Auditoría obligatoria de exportaciones mediante `registrar_accion_segura`; si la auditoría falla no se entrega la exportación.
- Permiso específico `pagina.gestionar_reportes`, asignado únicamente a Administrador y Recursos Humanos.
- Validación interna de PDF reforzada con `pypdf.PdfReader(strict=True)`. Se mantiene la validación de extensión, MIME, tamaño y contenido inicial.

## Archivos creados o modificados

- `pagina/reportes_rrhh.py`
- `pagina/templates/pagina/recursos_humanos_reportes.html`
- `pagina/templates/pagina/recursos_humanos_reporte_individual.html`
- `pagina/static/cartelera/css/recursos-humanos-reportes.css`
- `pagina/tests_recursos_humanos_reportes.py`
- `pagina/migrations/0033_alter_trabajador_options.py` (permiso no destructivo)
- `pagina/models.py`, `pagina/roles.py`, `pagina/urls.py`, `pagina/templates/pagina/recursos_humanos.html`
- `pagina/documentacion.py` y el fixture PDF de `pagina/tests_recursos_humanos_documentacion.py` para comprobar estructura PDF real.

## Seguridad y compatibilidad

El módulo usa `trabajadores_visibles()` y exige rol y permiso en backend, por lo que las URLs directas de usuarios no autorizados devuelven 403. No modifica asistencia, producción, capachos, QR, planillas, contratos, asignaciones ni sincronización offline. Los registros offline pendientes no son consultados como confirmaciones nuevas.

La validación PDF ahora comprueba estructura interna, no solo extensión, MIME y firma inicial. No existe análisis antimalware integrado en el proyecto; por tanto, esta implementación no afirma que un archivo esté libre de malware. En producción debe configurarse un servicio antimalware externo antes de considerar completa esa defensa.

La exportación no se almacena en caché offline, IndexedDB ni localStorage. No se agregaron permisos a otros roles. Los informes individuales muestran únicamente estado documental y no sirven archivos privados.

## Modelos y migraciones

No se crearon modelos de datos paralelos ni se alteraron datos existentes. La migración `0033` registra el permiso `gestionar_reportes` en `Trabajador`. Debe aplicarse con el flujo normal de Django antes de usar el panel en un entorno persistente.

## Pruebas ejecutadas

| Ejecución | Resultado |
|---|---|
| `manage.py check` | Aprobada: 0 problemas |
| `makemigrations --check --dry-run` | Aprobada: sin cambios pendientes |
| Suite propia de Reportes | Aprobada: 8 pruebas |
| Suite de Documentación tras validación PDF | Aprobada: 11 pruebas |
| Suite histórica de regresión completa | Lanzada en base SQLite aislada, pero el ejecutor interactivo truncó la salida antes de entregar el resumen final; no se declara aprobada en este informe |
| Playwright | No ejecutado: no había página de navegador compartida |

La suite propia cubre acceso, indicadores, diferenciación de estados, filtros, exportaciones PDF/XLSX/CSV, cabeceras privadas, neutralización CSV, resumen individual, permisos y conservación de registros originales.

## Limitaciones

- Los gráficos interactivos de evolución mensual no se agregaron como una dependencia nueva; el panel entrega datos agregados reales y tablas para huerto/cuadrilla. La visualización gráfica avanzada queda pendiente de autorización posterior.
- Los reportes de vacaciones, permisos, licencias, horarios/turnos y detalle individual reutilizan los modelos existentes, pero no se añadió un selector de 15 tipos independientes; la consulta se concentra en el panel y el resumen individual.
- MongoDB Atlas continúa sujeto a la limitación DNS/SRV ya documentada. Las pruebas ejecutadas usan SQLite aislado; no se modificó la configuración de producción ni se sustituyó Atlas.
- No hay escáner antimalware integrado.

## Actualización final de completitud

Se completaron las funcionalidades pendientes de la entrega inicial:

- Selector independiente para 16 reportes: trabajadores, roles, asistencia, ausencias, retrasos, sin registro, huertos, cuadrillas, planilleras, contratos, horas, horarios/turnos, vacaciones, permisos, licencias y documentación.
- Cada selección reutiliza la consulta autorizada, muestra filas y total, y conserva exportación PDF/XLSX/CSV con los filtros activos.
- Se agregaron filtros de RUT/nombre/apellido, fechas, rol, huerto, cuadrilla, planillera, responsable, estado laboral, estado de asistencia, tipo/estado de contrato y categoría documental.
- Se agregaron gráficos locales con datos reales y estados vacíos explícitos: asistencia, evolución semanal y mensual, huertos, cuadrillas, roles y estados de asistencia.
- Se mantuvieron auditoría obligatoria, neutralización de fórmulas en CSV/XLSX, control de permisos y no exposición de documentos o diagnósticos médicos.
- La automatización de asistencia de Cosechero/Planillera no fue modificada.

## Resultados completos actualizados

Los resultados completos y el desglose por grupo están en [RESULTADOS_TEST_FASE_7.txt](./RESULTADOS_TEST_FASE_7.txt). Se ejecutaron **186 pruebas de regresión aprobadas** y **12 pruebas de Reportes aprobadas**, total **198 pruebas OK**. `manage.py check` y `makemigrations --check --dry-run` también pasaron.

La suite de Reportes pasó de 8 a 12 pruebas e incluye selector de todos los reportes, gráficos sin datos, fallo de auditoría sin entrega del archivo y exportación XLSX del reporte seleccionado.

Las limitaciones descritas más abajo sobre la ausencia de selector y gráficos corresponden al corte inicial del informe y quedan superadas por esta actualización. La implementación final usa barras HTML/CSS locales y no incorpora dependencias externas.

## Prueba manual

1. Aplicar la migración en una base de pruebas.
2. Iniciar sesión como Administrador o Recursos Humanos.
3. Abrir Recursos Humanos → Reportes.
4. Seleccionar fechas y combinar filtros; comprobar que el denominador aparece junto al porcentaje.
5. Descargar PDF, XLSX y CSV y verificar que contienen únicamente filas filtradas.
6. Intentar la misma URL como Cosechero o Planillera y comprobar respuesta 403.
7. Abrir el resumen individual desde `/recursos-humanos/reportes/trabajador/<id>/` y confirmar que no expone archivos ni información médica.
