# Informe Fase 7 — Jefe de cuadrilla: Mi asistencia

Fecha: 2026-12-11  
Entorno de validación: SQLite aislada, Python 3.11.0. No se usaron datos reales ni MongoDB Atlas.

## Funcionalidades implementadas

- Módulo independiente en `/jefe-cuadrilla/mi-asistencia/`.
- Consulta personal diaria, semanal, mensual e intervalo limitado.
- Indicadores reales de presentes, ausentes registrados, retrasos, días sin registro, permisos, vacaciones, horas trabajadas y registros incompletos.
- Calendario mensual navegable con Presente, Ausente, Retraso, Permiso, Vacaciones, Licencia laboral, Sin registro y Día no laborable.
- Detalle de día sin creación ni modificación de registros.
- Horario y turno vigente con entrada, salida, días laborales y descanso no computable.
- Historial personal de asistencia y correcciones históricas autorizadas.
- QR permanente propio existente con visualización y descarga mediante las rutas ya autorizadas.
- Filtros por estado y origen, validación de fechas y paginación de 50 registros.
- Estados vacíos, mensajes de ficha no vinculada y diseño compatible con panel, tema y móvil.

## Identificación personal

La ficha se resuelve exclusivamente desde la cuenta autenticada: primero por la relación `Trabajador.usuario`; si no existe, se permite únicamente la coincidencia única entre el RUT de usuario y una ficha sin usuario vinculado. No se acepta `trabajador`, `pk` ni identificador equivalente desde el navegador.

Si la relación no es inequívoca, la vista informa que debe contactarse a Recursos Humanos. No se crean trabajadores automáticamente. La consulta funciona sin cuadrillas asignadas.

## Permiso y seguridad

Se añadió el permiso específico `pagina.consultar_asistencia_personal` al modelo [Asistencia](./pagina/models.py), concedido solamente al grupo Jefe de cuadrilla. No se concedieron permisos generales de alta, cambio o validación.

La vista usa `GET` exclusivamente; POST, PUT, PATCH y DELETE son rechazados. No acepta filtros que cambien el trabajador ni parámetros desconocidos. El QR propio pasa por la resolución de ficha existente y el QR ajeno devuelve denegación/no encontrado. No se habilitaron renovación, revocación, corrección, validación ni autorregistro.

No se usa `localStorage`, `IndexedDB` ni caché offline para información personal. No se muestran remuneraciones, contratos, documentos médicos, diagnósticos, credenciales, tokens ni auditoría global.

## Cálculo de horas

Se reutiliza `horas_efectivas` de [jornadas.py](./pagina/jornadas.py), que contempla entradas y salidas nocturnas cruzando medianoche. Las horas se muestran solamente cuando entrada y salida existen. Los descansos no computables se muestran desde el horario y no se presentan como horas efectivamente trabajadas. No se calculan remuneraciones, descuentos ni horas extraordinarias legales.

La ausencia solo cuenta cuando existe un registro explícito `ausente`. Un día laborable programado sin registro se muestra como `Sin registro`; un día fuera del horario, vacaciones, permiso o licencia conserva su estado propio.

## Reutilización e integración

Se reutilizan `Asistencia`, `HistorialAsistencia`, `HorarioLaboral`, `TurnoLaboral`, `AsignacionHorario`, `VacacionLaboral`, `PermisoLaboral`, `LicenciaLaboral`, `ficha_personal`, `horas_efectivas` y las rutas QR existentes. No se creó un segundo sistema de asistencia.

La activación del módulo en el panel no modifica Mi cuadrilla, asistencia de trabajadores, producción, tareas o incidencias. Consultar Mi asistencia no genera asistencia automática ni altera registros offline.

## Rutas

- `/jefe-cuadrilla/mi-asistencia/`: consulta personal y filtros.
- `/trabajadores/<id>/ficha/`: QR propio existente, sujeto a verificación de ficha.
- `/trabajadores/<id>/qr.svg`: descarga del QR propio existente, sujeto a la misma verificación.

## Archivos modificados y creados

- [models.py](./pagina/models.py): permiso `consultar_asistencia_personal`.
- [roles.py](./pagina/roles.py): asignación exclusiva al Jefe de cuadrilla.
- [jefe.py](./pagina/jefe.py): módulo, identificación, períodos, indicadores, calendario y frontera de rutas.
- [urls.py](./pagina/urls.py): ruta `jefe_mi_asistencia`.
- [0038_alter_asistencia_options.py](./pagina/migrations/0038_alter_asistencia_options.py): migración aditiva del permiso.
- [jefe_mi_asistencia.html](./pagina/templates/pagina/jefe_mi_asistencia.html): interfaz de consulta.
- [tests_jefe_fase7.py](./pagina/tests_jefe_fase7.py): suite específica.
- [tests_jefe_fase1.py](./pagina/tests_jefe_fase1.py): expectativa del panel actualizada porque Mi asistencia dejó de estar pendiente.

## Pruebas y resultados

Los resultados completos, incluidos los identificadores de fallos históricos, están en [RESULTADOS_TEST_JEFE_CUADRILLA_FASE_7.txt](./RESULTADOS_TEST_JEFE_CUADRILLA_FASE_7.txt).

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Roles y Fases 1–7: 71/71.
- Fase 7 específica: 5/5.
- Suite general: 482 pruebas, 432 aprobadas, 50 fallos históricos, 0 errores.
- No apareció ningún identificador de fallo nuevo respecto de Fase 6.

Tras la ejecución general se realizó una corrección interna acotada para que aplicar filtros no oculte un registro real del calendario ni lo convierta en “Sin registro”; también se limitaron los conjuntos de fechas administrativas al intervalo consultado. Las validaciones estructurales y la suite específica se repitieron y pasaron.

## Limitaciones

- El Jefe no puede registrar, corregir ni validar asistencia.
- No puede solicitar permisos ni editar horarios, turnos, vacaciones, permisos o licencias.
- No se crean QR ni se renuevan o revocan QR existentes.
- No se implementan reportes generales ni nuevas exportaciones.
- Los 50 fallos históricos permanecen sin corrección indiscriminada.
- No se inició la Fase 8 ni la reestructuración de 12 a 6 perfiles.

## Instrucciones de prueba manual

1. Aplicar la migración en una SQLite de pruebas.
2. Usar un usuario del grupo Jefe de cuadrilla con una ficha laboral inequívoca; no es necesario asignarle cuadrillas.
3. Abrir `/panel/` y seleccionar “Mi asistencia”.
4. Consultar día, semana, mes e intervalo; comprobar que no existe selector de trabajador.
5. Crear en Recursos Humanos datos de prueba de presencia, ausencia explícita, retraso, permiso, vacaciones, licencia y un día laborable sin registro.
6. Verificar que “Ausente”, “Sin registro” y “Día no laborable” se diferencian.
7. Crear una jornada nocturna con entrada y salida al día siguiente y comprobar el cálculo.
8. Consultar el horario, turno, descanso y calendario mensual.
9. Abrir y descargar el QR propio; intentar el QR de otra ficha y una operación POST.
10. Confirmar que no se crean asistencias al navegar ni se modifican tareas, incidencias, producción o sincronización offline.

La Fase 7 queda finalizada. No se inicia la Fase 8.
