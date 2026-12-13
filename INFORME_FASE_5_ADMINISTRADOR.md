# INFORME — ETAPA 4, FASE 5: ASISTENCIA Y VALIDACIÓN

## Alcance

Fase 5 implementada exclusivamente para el perfil Administrador. No se inició la Fase 6. La implementación reutiliza `Asistencia`, `HistorialAsistencia`, `HorarioLaboral`, `TurnoLaboral`, `AsignacionHorario`, `VacacionLaboral`, `PermisoLaboral`, `LicenciaLaboral`, `guardar_con_historial`, `AuditoriaAccion` y los exportadores existentes.

## Funcionalidades implementadas

- Consola privada en `/administrador/asistencia/` con consulta diaria, semanal, mensual e intervalo.
- Filtros de fecha, RUT, nombre, cargo, huerto, cuadrilla, planillera, estado laboral, estado de asistencia, validación y origen.
- Paginación estable de 50 registros.
- Registro manual con motivo obligatorio, validación de modelo, origen `manual` y unicidad trabajador/fecha.
- Corrección con valores anteriores visibles, motivo, auditoría e invalidación de la validación previa.
- Validación individual y múltiple únicamente con permiso `pagina.validar_asistencia`, confirmación y motivo.
- Lote atómico: cualquier registro inconsistente o fallo de auditoría revierte el lote completo.
- Calendario individual, historial inmutable y horas trabajadas solo cuando existen entrada y salida válidas.
- Exportación privada PDF/XLSX/CSV con límite de 5.000 filas, filtros aplicados, protección contra fórmulas y auditoría obligatoria.

## Fórmulas y estados

- Denominador: jornadas programadas y acreditadas dentro del intervalo.
- Se excluyen descansos, vacaciones, permisos y licencias del denominador.
- `Sin registro` = jornadas programadas sin asistencia; no equivale a ausencia.
- Ausencia = registro existente con estado `Ausente`.
- `Falta de evidencia` = trabajador sin asignación horaria activa acreditable para ese día.
- Asistencia = 100 × registros presentes o atrasados sobre jornadas programadas no justificadas. Si el denominador es cero se muestra `No disponible`.
- Horas = diferencia entre entrada y salida; si falta cualquiera, se muestra `No disponible`. No se calculan remuneraciones ni horas extraordinarias.

## Asistencia automática protegida

No se modificaron `guardar_produccion()` ni `guardar_offline()`, ni los servicios QR, capachos, kilos, bines, planillas o sincronización. Las pruebas existentes de Cosechero/Planillera continúan ejecutándose en la suite general. La consulta, apertura de panel, identificación QR o inicio de planilla no crean asistencia.

## Seguridad y privacidad

Las rutas comprueban usuario autenticado/activo, rol efectivo Administrador y permiso específico. Las escrituras son POST y utilizan CSRF en las plantillas. Se rechazan registros inexistentes o inconsistentes, se conserva el origen automático y los historiales no se editan ni eliminan. Las exportaciones son privadas y `no-store`; no incluyen documentos, diagnósticos, contraseñas, tokens ni secretos.

La no eliminación permanente sigue aplicándose a la consola. La ruta histórica de eliminación de trabajadores se conserva por compatibilidad de fases anteriores y queda documentada como limitación pendiente de una decisión transversal; no se agregó ningún enlace de eliminación al módulo nuevo.

## Archivos modificados

- `pagina/administrador_asistencia.py`
- `pagina/tests_administrador_fase5.py`
- `pagina/urls.py`
- `pagina/views.py`
- `pagina/templates/pagina/administrador_asistencia.html`
- `pagina/templates/pagina/administrador_asistencia_form.html`
- `pagina/templates/pagina/administrador_asistencia_historial.html`
- `pagina/templates/pagina/administrador_asistencia_calendario.html`
- `MATRIZ_FUNCIONES_ADMINISTRADOR.md`
- `MATRIZ_RIESGOS_ADMINISTRADOR.md`
- `MATRIZ_PERMISOS_6_PERFILES.md`

No hubo migraciones ni modificación de datos reales, Atlas, QR permanentes, producción, inventario, planillas o sincronización offline.

## Pruebas y resultados

Referencia Fase 4: 534 pruebas, 483 aprobadas, 51 fallos, 0 errores.

- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: sin cambios.
- Pruebas nuevas Fase 5: 19/19 aprobadas.
- Administrador Fases 2–5: 46/46 aprobadas.
- Módulos `tests_recursos_humanos*.py`: 144/144 aprobadas.
- Integraciones disponibles ejecutadas: 23/23 aprobadas.
- Jefe/reestructuración ejecutados: 73/73 aprobadas.
- Suite general `pagina`: 553 pruebas, 502 aprobadas, 51 fallos, 0 errores.

La etiqueta histórica de 213 RR. HH. y 67 Jefe agrupa suites que no coinciden exactamente con los patrones de archivos actuales; se informan arriba las cantidades efectivamente descubiertas por cada comando, sin sumar suites repetidas ni inventar pruebas.

Los 51 fallos de la suite general no aumentaron. Se conservan como inventario histórico en `INVENTARIO_FALLOS_REESTRUCTURACION.txt`; no se modificaron expectativas ni se corrigieron fuera del alcance de Fase 5.

## Estado

Fase 5: **implementada con observaciones**. Quedan pendientes la clasificación individual completa de los 51 fallos históricos, la política transversal de eliminación de trabajadores y la Fase 6. No se inició la Fase 6.
