# AgroKODIT - Informe Fase 2: Mi cuadrilla

## Funcionalidades implementadas

Se implementó el módulo independiente `/jefe-cuadrilla/mi-cuadrilla/` y la
ficha de solo lectura `/jefe-cuadrilla/mi-cuadrilla/<trabajador>/`.

Incluye selector de cuadrilla, consulta de todas las cuadrillas propias,
búsqueda por RUT/nombre/apellidos, filtros por huerto, cuadrilla, rol laboral,
planillera, estado laboral y asistencia, paginación de 50 registros y orden
estable. Los trabajadores activos e inactivos se distinguen en la tabla.

Los indicadores muestran cuadrillas autorizadas, trabajadores asignados,
activos, inactivos, presentes, ausentes, retrasos, sin registro y registros sin
evidencia suficiente. La ficha muestra únicamente identidad laboral, RUT, rol,
huerto, cuadrilla, planillera, estado, asistencia y producción operativa
atribuible del día. No contiene botones de edición.

## Seguridad y autorización

Todas las consultas parten de `cuadrillas_jefe(request.user)`: usuario activo,
rol Jefe de cuadrilla, cuadrilla activa y responsable autenticado. La ficha
vuelve a validar la pertenencia formal por cuadrilla en backend. Supervisor,
planillera, nombre textual de huerto y parámetros enviados por el navegador no
amplían el alcance.

Las opciones de filtro se derivan exclusivamente del padrón autorizado. Los
identificadores inválidos, ajenos, inactivos, parámetros desconocidos y valores
fuera de las opciones se rechazan con 404. El traslado a otra cuadrilla y el
cambio de responsable retiran el acceso actual del jefe anterior.

La asistencia y la producción de la ficha solo se muestran cuando
`HistorialAsignacion` y la vigencia formal permiten demostrar la atribución
según la política conservadora de Fase 1. Sin evidencia se muestra el estado
correspondiente, no una ausencia inventada ni producción ajena.

## Integración con Recursos Humanos

Mi cuadrilla lee los modelos existentes `Huerto`, `Cuadrilla`, `Trabajador`,
`Asistencia`, `Cosecha` y `EntregaCapacho`. Las asignaciones de Recursos
Humanos se reflejan automáticamente por la relación formal `Trabajador.cuadrilla`.
No se duplican trabajadores, no se añadieron modelos ni migraciones y el jefe
no puede crear, editar, activar, desactivar ni reasignar fichas.

## Archivos modificados

- `pagina/jefe.py`: consultas, filtros, autorización individual, indicadores,
  ficha y producción atribuible.
- `pagina/urls.py`: rutas de Mi cuadrilla y ficha.
- `pagina/operaciones.py`: enlace de navegación específico del jefe.
- `pagina/templates/pagina/mi_cuadrilla.html`: interfaz responsive reutilizada.
- `pagina/templates/pagina/ficha_jefe_trabajador.html`: ficha operativa de solo lectura.
- `pagina/tests_jefe_fase2.py`: suite específica.
- `RESULTADOS_TEST_JEFE_CUADRILLA_FASE_2.txt`: resultados completos y regresiones.

No se modificaron modelos de RR. HH. ni reglas de otros roles.

## Pruebas ejecutadas

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK, sin cambios.
- Comando original de Fase 9: 213/213 OK.
- Bodega (`tests_funcionales_roles -k bodega`): 5/5 OK.
- Fase 1: 9/9 OK.
- Roles: 18/18 OK.
- Fase 2: 8/8 OK.
- Suite general: 446 pruebas, 396 aprobadas, 50 fallos, 0 errores.

Los 50 fallos de la suite general son exactamente los identificadores de la
referencia anterior 388/438; no apareció una regresión nueva. Se conservan y
están enumerados en [RESULTADOS_TEST_JEFE_CUADRILLA_FASE_2.txt](./RESULTADOS_TEST_JEFE_CUADRILLA_FASE_2.txt).

## Instrucciones de prueba manual

1. Usar SQLite aislada y una cuenta de prueba del grupo Jefe de cuadrilla.
2. Crear mediante Recursos Humanos dos cuadrillas activas del mismo huerto,
   asignarlas al jefe y agregar trabajadores activos e inactivos.
3. Abrir `/jefe-cuadrilla/mi-cuadrilla/`, consultar todas y luego cada
   cuadrilla; probar tema claro, oscuro y viewport móvil.
4. Probar búsqueda por RUT y apellidos, filtros combinados y paginación.
5. Abrir una ficha autorizada y verificar que no contiene tarifas, ganancias,
   remuneraciones, contratos, documentos, QR ni controles de escritura.
6. Intentar una ficha de otra cuadrilla, cambiar la cuadrilla formal y cambiar
   el responsable; el acceso debe desaparecer inmediatamente.
7. Ingresar como Supervisor y Administrador y comprobar que sus paneles y
   permisos existentes no cambiaron.

## Limitaciones y cierre

La evidencia histórica depende de los historiales existentes; los registros
que no pueden atribuirse se excluyen. Tareas laborales e incidencias siguen
pendientes. No se inició la Fase 3 ni se modificaron datos reales, Atlas, QR,
captura de producción, asistencia automática u offline.
