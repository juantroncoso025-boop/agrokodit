# Informe Fase 8 — Historial de Recursos Humanos

Fecha: 10/12/2026  
Alcance: módulo Historial. No se inició una Fase 9.

## Funcionalidades implementadas

- Panel independiente en `/recursos-humanos/historial/`.
- Consulta centralizada, de solo lectura, de los modelos existentes: `HistorialTrabajador`, `HistorialAsistencia`, `HistorialAsignacion`, `HistorialContrato`, `HistorialJornadaLaboral` y `HistorialDocumento`.
- Inclusión de eventos de exportación de Reportes desde `AuditoriaAccion`, sin exponer la auditoría administrativa global.
- Información de evento: identificador, fecha, trabajador, RUT, módulo, acción, responsable, rol del responsable, origen, referencia de producción, valores anterior/nuevo y motivo cuando existen.
- Línea de tiempo individual en `/recursos-humanos/historial/trabajador/<id>/`.
- Filtros combinables por trabajador, fechas, módulo, acción, responsable y origen.
- Paginación de 50 eventos, orden cronológico estable y límite configurable `HISTORIAL_MAX_EVENTOS` (5.000 por defecto).
- Exportación PDF, XLSX y CSV mediante el exportador común de AgroKODIT.
- Auditoría obligatoria de exportaciones; si falla, la respuesta no se entrega.
- CSV/XLSX protegidos contra fórmulas y valores históricos sensibles filtrados.
- No se agregaron operaciones de edición o eliminación de historiales.

## Asistencia automática

No se modificaron las reglas de asistencia de Cosechero ni Planillera, ni los flujos de QR, producción, capachos u offline. El historial de asistencia muestra el origen existente (`automatico_produccion`, `qr_asistencia`, `manual` u `offline`) y `origen_produccion_id` cuando está registrado.

## Modelos y relaciones reutilizados

No se creó un sistema histórico paralelo. El panel normaliza únicamente para lectura los modelos de historial ya existentes y conserva sus claves y fechas originales. Las licencias, vacaciones y permisos se representan mediante `HistorialJornadaLaboral` cuando ese evento está registrado.

## Permisos y seguridad

- Nuevo permiso específico: `pagina.consultar_historial_rrhh`.
- Autorizado únicamente para Administrador y Recursos Humanos.
- Backend protegido contra URLs directas y manipulación de identificadores.
- No se exponen contraseñas, tokens, credenciales, remuneraciones, archivos privados, diagnósticos ni documentos médicos.
- Recursos Humanos no puede editar, eliminar, alterar responsables ni consultar la auditoría administrativa global.
- Exportaciones privadas con `Cache-Control: no-store, private`.
- No se usa localStorage, IndexedDB ni caché offline.

## Archivos modificados o creados

- [historial_rrhh.py](./pagina/historial_rrhh.py)
- [recursos_humanos_historial.html](./pagina/templates/pagina/recursos_humanos_historial.html)
- [recursos_humanos_historial_individual.html](./pagina/templates/pagina/recursos_humanos_historial_individual.html)
- [recursos-humanos-historial.css](./pagina/static/cartelera/css/recursos-humanos-historial.css)
- [tests_recursos_humanos_historial.py](./pagina/tests_recursos_humanos_historial.py)
- [models.py](./pagina/models.py), [roles.py](./pagina/roles.py), [urls.py](./pagina/urls.py) y panel de Recursos Humanos.
- [0034_alter_historialtrabajador_options.py](./pagina/migrations/0034_alter_historialtrabajador_options.py), migración no destructiva del permiso.

## Resultados de pruebas

La salida final está en [RESULTADOS_TEST_FASE_8.txt](./RESULTADOS_TEST_FASE_8.txt).

- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: `No changes detected`.
- Historial Fase 8: **10/10**.
- Regresión anterior Fases 1–7: **198/198**.
- Total ejecutado en la corrida final: **208/208 OK**.
- Los mensajes de auditoría corresponden a fallos simulados; las pruebas terminaron OK y verificaron rollback/no entrega.
- Playwright no ejecutado: no había páginas compartidas.

## Limitaciones

- Los historiales antiguos que no contienen responsable, motivo, origen o valores anteriores se muestran como no disponibles; no se inventan datos.
- Los eventos anteriores a la creación de un modelo de historial solo aparecen si están en `AuditoriaAccion` o en otro registro histórico existente.
- Atlas no se probó contra producción por la limitación DNS/SRV documentada. Las pruebas fueron aisladas en SQLite.

## Prueba manual

1. Aplicar la migración en una base de pruebas.
2. Iniciar sesión como Administrador o Recursos Humanos.
3. Abrir Recursos Humanos → Historial.
4. Aplicar filtros por trabajador, módulo, fechas, responsable u origen.
5. Revisar la comparación anterior/nuevo y la línea de tiempo individual.
6. Descargar PDF, XLSX y CSV y verificar que respeten los filtros.
7. Intentar acceder como Cosechero o Planillera y comprobar respuesta 403.
8. Confirmar que no existen botones ni endpoints para editar o eliminar historiales.
