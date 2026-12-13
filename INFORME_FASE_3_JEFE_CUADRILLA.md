# Informe Fase 3 - Jefe de cuadrilla: Asistencia de trabajadores

## Alcance implementado

Se implemento un modulo independiente y de solo lectura en
`/jefe-cuadrilla/asistencia/`, integrado al panel del Jefe de cuadrilla y a
Mi cuadrilla. No se iniciaron tareas, incidencias ni exportaciones nuevas.

Rutas principales:

- `/jefe-cuadrilla/asistencia/`: consulta diaria, semanal o mensual.
- `/jefe-cuadrilla/asistencia/<trabajador>/calendario/`: calendario mensual
  individual.
- `/jefe-cuadrilla/asistencia/<asistencia>/detalle/`: detalle operativo e
  historial permitido.
- Mi cuadrilla enlaza cada trabajador autorizado con su calendario.

## Seguridad y autorizacion

El modulo reutiliza `cuadrillas_jefe`, la relacion formal de Cuadrilla y
Trabajador, el responsable autenticado y el estado activo de la cuadrilla.
Cada listado, filtro, calendario y detalle vuelve a validar el alcance en
backend. Una cuadrilla ajena, un trabajador trasladado o una URL manipulada
termina fuera del alcance.

La autorizacion historica usa `inicios_acreditados` y la fecha del evento.
Los registros sin evidencia suficiente de pertenencia y responsabilidad se
excluyen. No se usa supervisor individual, planillera, nombre de huerto ni
huerto textual como sustituto de la relacion formal.

## Indicadores y consultas

Los indicadores se calculan sobre trabajadores y jornadas con evidencia dentro
del periodo seleccionado. El denominador del porcentaje es el total de
`jornadas trabajador-dia con evidencia suficiente` en el intervalo solicitado;
Presente y Retraso son asistencias efectivas. Ausente, Sin registro y Falta de
evidencia historica son categorias distintas.

Se soportan periodos dia, semana y mes; fechas acotadas a un maximo razonable
de 366 dias; filtros autorizados por cuadrilla, huerto, trabajador, RUT,
nombre, rol, planillera, estado y origen; orden estable y paginacion de 50.
Las opciones de estado y origen mostradas se derivan de los registros dentro
del alcance consultado.

La tabla muestra identidad laboral, cuadrilla, huerto, fecha, estado, entrada,
salida, horas solo cuando existen, origen y validacion existente. No inventa
salidas ni horas trabajadas.

## Calendario, detalle e historial

El calendario mensual distingue visualmente Presente, Retraso, Ausente,
Sin registro, Permiso y Sin evidencia. Solo se puede abrir para trabajadores
autorizados. El detalle expone fecha, estado, entrada, salida, origen y
cambios operativos no sensibles de `HistorialAsistencia`.

No se muestran diagnósticos, motivos medicos, documentos, remuneraciones,
tarifas, contratos, tokens, QR privados ni auditoria administrativa global.
No existen botones ni endpoints de escritura, validacion o eliminacion.

## Asistencia automatica e integracion RH

No se modificaron los servicios de asistencia automatica ni sus reglas de
Cosechero, Planillera, QR, produccion confirmada, idempotencia u operaciones
offline. El modulo consulta los registros existentes y las asignaciones de
Recursos Humanos sin duplicar trabajadores ni crear asignaciones.

## Archivos modificados

- `pagina/jefe.py`: alcance, consultas, indicadores, calendario y detalle.
- `pagina/urls.py`: rutas de asistencia.
- `pagina/templates/pagina/jefe_asistencia.html`.
- `pagina/templates/pagina/jefe_asistencia_calendario.html`.
- `pagina/templates/pagina/jefe_asistencia_detalle.html`.
- `pagina/templates/pagina/mi_cuadrilla.html`: enlaces de calendario y
  asistencia.
- `pagina/tests_jefe_fase3.py`: suite especifica de 8 pruebas agrupadas.
- `RESULTADOS_TEST_JEFE_CUADRILLA_FASE_3.txt`: resultados completos.

No hubo cambios de modelo ni migraciones.

## Pruebas y regresiones

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK, sin cambios.
- Recursos Humanos e integraciones original Fase 9: 213/213 OK.
- Bodega: 5/5 OK.
- Fase 1: 9/9 OK.
- Roles: 18/18 OK.
- Fase 2: 8/8 OK.
- Fase 3: 8/8 OK.
- Suite general: 404/454 aprobadas, 50 fallos historicos, 0 errores.

La suite general conserva exactamente los 50 identificadores de la referencia
anterior de 396/446 aprobadas. No se agrego una regresion nueva; el detalle de
identificadores esta en el archivo de resultados.

## Limitaciones

La fase no habilita escritura de asistencia, registro QR, correcciones,
validaciones, exportaciones, tareas ni incidencias. Un registro que no pueda
atribuirse formal e historicamente queda fuera del alcance aunque exista en la
base de datos.

## Prueba manual

1. Ejecutar el proyecto con la configuracion SQLite de pruebas.
2. Ingresar con un usuario Jefe de cuadrilla responsable de una cuadrilla
   activa.
3. Abrir `/jefe-cuadrilla/` y luego `Asistencia de trabajadores`.
4. Probar periodo diario, semanal y mensual; cuadrilla propia; filtros y
   paginacion.
5. Abrir el calendario desde Mi cuadrilla y luego un detalle.
6. Repetir con una cuadrilla ajena, un trabajador trasladado y un usuario sin
   cuadrillas; deben quedar denegados o mostrar estado vacio.
7. Confirmar que no aparecen controles de escritura ni campos economicos o
   privados.

La Fase 4 no fue iniciada.
