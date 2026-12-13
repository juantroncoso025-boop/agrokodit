# Informe Fase 5 — Jornadas laborales

Fecha de ejecución: 2026-12-10  
Alcance: exclusivamente el módulo de Jornadas laborales de Recursos Humanos.

## Funcionalidades implementadas

- Panel `/recursos-humanos/jornadas/` con ocho secciones: horarios laborales, turnos, calendario laboral, horas trabajadas, vacaciones, permisos, licencias médicas e historial.
- Indicadores calculados desde la base de datos para fecha seleccionada: trabajadores programados, sin horario, vacaciones, permisos, licencias y jornadas incompletas.
- Creación y validación de horarios, incluyendo descansos, días laborables y jornadas nocturnas.
- Creación de turnos de mañana, tarde, noche y personalizados, con vigencia.
- Asignación individual de horarios y turnos, con prevención de superposiciones.
- Calendario mensual individual con diferenciación entre jornada programada, asistencia real y día sin planificación.
- Cálculo de horas reales solo cuando existen entrada y salida; contempla jornadas nocturnas y descanso pactado no computable.
- Registro de vacaciones, permisos completos/parciales y licencias con información administrativa mínima.
- Corrección de vacaciones, permisos y licencias con motivo obligatorio.
- Historial laboral y auditoría obligatoria para operaciones implementadas.
- La información de vacaciones, permisos y licencias no sobrescribe asistencia, producción, QR ni planillas.

## Modelos y relaciones

Se agregaron modelos aditivos en `pagina/models.py`:

- `HorarioLaboral` y `TurnoLaboral`.
- `AsignacionHorario` relacionada con `Trabajador`, `HorarioLaboral` y opcionalmente `TurnoLaboral`.
- `VacacionLaboral`, `PermisoLaboral` y `LicenciaLaboral`, relacionadas con `Trabajador`.
- `HistorialJornadaLaboral`, relacionado con trabajador, responsable y entidad afectada.

La integración con `ContratoLaboral` es de consulta/no bloqueo: la ausencia de contrato u horario no impide asistencia o producción. No se modifican contratos ni anexos.

## Archivos modificados y creados

- `pagina/models.py`: modelos y validaciones.
- `pagina/roles.py`: permiso específico `pagina.gestionar_jornadas` para Administrador y Recursos Humanos.
- `pagina/urls.py`: rutas del panel, calendario, registros y correcciones.
- `pagina/jornadas.py`: formularios, vistas, indicadores, cálculos y auditoría transaccional.
- `pagina/templates/pagina/recursos_humanos.html`: habilitación del módulo 5.
- `pagina/templates/pagina/recursos_humanos_jornadas.html`.
- `pagina/templates/pagina/recursos_humanos_jornada_form.html`.
- `pagina/templates/pagina/recursos_humanos_jornadas_calendario.html`.
- `pagina/static/cartelera/css/recursos-humanos-jornadas.css`.
- `pagina/migrations/0029_historialjornadalaboral_horariolaboral_and_more.py`: migración no destructiva.
- `pagina/tests_recursos_humanos_jornadas.py`: suite específica de 16 pruebas.

## Seguridad, permisos y auditoría

- Solo Administrador y Recursos Humanos con `pagina.gestionar_jornadas` pueden acceder a las vistas.
- La restricción se aplica en backend para GET y POST; no depende de ocultar botones.
- Licencias médicas solo se muestran en el panel protegido y almacenan referencia administrativa, sin diagnósticos ni antecedentes clínicos.
- La auditoría utiliza `registrar_accion_segura(..., obligatoria=True)` dentro de la transacción principal.
- El historial se crea dentro de la misma transacción; un fallo de auditoría revierte tanto historial como operación principal.
- Los logs de fallo de auditoría solo contienen acción, módulo, tipo de excepción y obligatoriedad; no contienen motivos sensibles ni contenido médico.
- No se agregaron funciones de eliminación de historial.

## Integración y conservación de funcionalidades anteriores

- Asistencia conserva sus estados y registros; las horas efectivas se calculan desde sus entradas/salidas reales.
- No se modifica el QR permanente.
- No se crean ni cierran planillas de producción.
- No se modifican capachos, kilos, bines, producción, jornadas de cosecha ni sincronización offline.
- Las cuentas, grupos y permisos existentes se conservan.

## Migraciones y Atlas

- `makemigrations --check --dry-run`: **No changes detected**.
- La migración 0029 es aditiva y no elimina campos ni datos.
- Atlas no pudo verificarse: la resolución DNS/SRV expiró durante `makemigrations` (`pymongo.errors.ConfigurationError`, timeout DNS). Las pruebas se ejecutaron con `AGROKODIT_DATABASE_ENGINE=sqlite` sobre bases de prueba aisladas. No se modificaron datos reales ni se sustituyó Atlas en producción.

## Resultados de pruebas

Ejecutadas con la base SQLite aislada:

| Validación | Resultado |
|---|---:|
| `manage.py check` | APROBADA |
| `makemigrations --check --dry-run` | APROBADA |
| Suite Fase 5 | 16/16 |
| Suite Fase 1 | 15/15 |
| Suite Fase 2 | 23/23 |
| Suite Fase 3 | 26/26 |
| Suite Fase 4 | 26/26 |
| Regresión Planillera/offline solicitada | 56/56 |
| Pruebas focalizadas de auditoría | 7/7 |
| Lote final acumulado de fases y regresión | 175/175 |

Los mensajes `Fallo de auditoría` observados durante las pruebas son simulaciones intencionales de fallo y confirman que las operaciones críticas hacen rollback.

Un lote adicional no requerido que incluyó `tests_precios_frutas` mostró 5 respuestas 403 preexistentes/no relacionadas con Jornadas laborales. No se modificaron precios ni producción para ocultar esos resultados.

Playwright no fue ejecutado porque no había una página del navegador compartida en el entorno.

## Limitaciones y pendientes

- No se implementaron liquidaciones, remuneraciones, beneficios legales, horas extraordinarias, sanciones ni decisiones automáticas.
- No se calcularon saldos legales de vacaciones.
- Las reglas legales de jornada permanecen configurables y pendientes de validación normativa.
- La gestión documental de licencias queda para Fase 6.
- La asignación múltiple masiva queda implementada; permanecen pendientes únicamente las reglas legales de jornada indicadas en este informe.
- La sincronización de datos de jornadas con Atlas no pudo probarse por DNS/SRV.

## Corrección posterior: asignaciones múltiples

La revisión posterior identificó que la asignación masiva con resumen previo estaba pendiente. Se implementó y validó:

- Selección múltiple de trabajadores mediante `ModelMultipleChoiceField`.
- Filtros y validación por huerto y cuadrilla.
- Asignación simultánea de horario y turno.
- Resumen previo obligatorio antes de confirmar.
- Prevención de superposiciones para cualquier trabajador seleccionado.
- Motivo obligatorio.
- Historial y auditoría individual por trabajador.
- Transacción única: si falla una auditoría, no queda ninguna asignación ni historial parcial.
- Ruta protegida `recursos-humanos/jornadas/asignaciones/multiples/`.

Archivos adicionales modificados:

- `pagina/jornadas.py`: formulario y vista de asignación múltiple.
- `pagina/urls.py`: ruta `rrhh_asignaciones_multiples`.
- `pagina/templates/pagina/recursos_humanos_jornada_form.html`: resumen y confirmación.
- `pagina/templates/pagina/recursos_humanos_jornadas.html`: acceso al flujo múltiple.
- `pagina/tests_recursos_humanos_jornadas.py`: 3 pruebas adicionales.

La suite de Jornadas laborales queda en **19/19**. El lote final de regresión, incluyendo las 10 pruebas de asistencia automática, quedó en **175/175**. `manage.py check`, `makemigrations --check --dry-run` y los diagnósticos Pylance continúan aprobados.

## Prueba manual

1. Usar una base aislada y asignar a una cuenta el grupo `Recursos Humanos`.
2. Ingresar a `/recursos-humanos/` y abrir **Jornadas laborales**.
3. Crear un horario diurno o nocturno y verificar sus validaciones.
4. Crear un turno y asignarlo a un trabajador.
5. Consultar el panel para una fecha con indicadores y horas trabajadas.
6. Registrar vacaciones, permiso y licencia; verificar que aparecen como información complementaria.
7. Consultar el calendario individual y comprobar que una asistencia sin salida no inventa horas.
8. Simular un fallo de auditoría en pruebas y comprobar que no quedan horario ni historial parcial.

La Fase 5 queda finalizada. No se inició la Fase 6.
