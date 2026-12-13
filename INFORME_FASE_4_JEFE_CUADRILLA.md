# Informe Fase 4 - Jefe de cuadrilla: Supervisión de producción

## Funcionalidades implementadas

Se implementó el módulo independiente y de solo lectura
`/jefe-cuadrilla/produccion/`, integrado al panel principal, Mi cuadrilla y la
ficha operativa.

Rutas:

- `/jefe-cuadrilla/produccion/`: consulta diaria, semanal, mensual o por
  intervalo.
- `/jefe-cuadrilla/produccion/<trabajador>/`: producción individual y
  evolución por fecha.
- `/jefe-cuadrilla/produccion/planilla/<planilla>/`: detalle restringido de
  planilla.

La interfaz incluye selector de cuadrillas, filtros, indicadores, tablas,
gráficos locales de barras, estados vacíos y paginación de 50 registros. No
incluye botones de registro, edición, eliminación ni nuevas descargas.

## Cálculos y atribución

La consulta combina fuentes relacionadas sin duplicar métricas:

- Capachos: suma únicamente `EntregaCapacho.cantidad`.
- Kilos y bines: suma únicamente `Cosecha.kilos` y `Cosecha.bins`.
- Una fila se agrupa por trabajador, planilla y fecha operativa.
- Las entregas vinculadas a una cosecha no vuelven a aportar kilos o bines.
- Los decimales de kilos se mantienen como `Decimal`.

Los promedios se calculan sobre trabajadores con al menos una cantidad
atribuible en el intervalo. Trabajadores con cero explícito, sin registros y
sin evidencia histórica son categorías distintas. El rendimiento mostrado es
una comparación operativa de kilos y capachos; no se calcula productividad por
hora porque esta vista no dispone de horas fiables suficientes.

Los gráficos usan el mismo conjunto filtrado que la tabla y los indicadores:
capachos por trabajador, kilos por trabajador, producción diaria y producción
por cuadrilla. No se usan servicios externos ni datos simulados.

En planillas compartidas se muestran únicamente trabajadores y filas de las
cuadrillas autorizadas. Los totales son las mismas filas restringidas; nunca se
presenta el total global de la planilla ni se reparten cantidades
proporcionalmente.

## Seguridad y privacidad

Se reutiliza `cuadrillas_jefe`, `inicios_acreditados` y la relación formal de
Cuadrilla/Trabajador. Cada consulta, filtro, ficha y detalle vuelve a validar:

- Usuario autenticado y rol Jefe de cuadrilla.
- Cuadrilla activa y responsable autenticado.
- Pertenencia formal del trabajador.
- Evidencia histórica suficiente a la fecha del registro.

Identificadores, filtros, planillas ajenas, trabajadores trasladados y cambios
de responsable fuera del alcance se rechazan en backend. Supervisor,
planillera y huerto textual no sustituyen la autorización formal.

La proyección no incluye tarifas, precios, ganancias, remuneraciones, pagos,
contratos, documentación privada, tokens, QR privados ni auditoría global. La
responsable de planilla se muestra únicamente como identidad de quien creó la
planilla, sin valores económicos.

No se añadieron endpoints de escritura para capachos, kilos, bines, QR,
planillas, jornadas, precios, inventario o bodega.

## Integración y preservación de reglas

El módulo lee `Cosecha`, `Planilla` y `EntregaCapacho` y refleja las
asignaciones de Recursos Humanos sin duplicar trabajadores ni crear relaciones.
No modifica modelos ni migraciones.

Consultar producción no invoca los servicios de asistencia automática, no
crea asistencia, entregas ni operaciones offline y no cambia estados,
idempotencia o fechas históricas.

## Archivos modificados

- `pagina/jefe.py`: alcance, agregación productiva, indicadores, gráficos,
  filtros, ficha individual y detalle de planilla.
- `pagina/urls.py`: rutas de producción del Jefe.
- `pagina/templates/pagina/jefe_produccion.html`.
- `pagina/templates/pagina/jefe_produccion_trabajador.html`.
- `pagina/templates/pagina/jefe_produccion_planilla.html`.
- `pagina/templates/pagina/mi_cuadrilla.html`: enlaces a producción.
- `pagina/templates/pagina/ficha_jefe_trabajador.html`: enlace a evolución.
- `pagina/tests_jefe_fase4.py`: suite específica de 8 pruebas.
- `RESULTADOS_TEST_JEFE_CUADRILLA_FASE_4.txt`: resultados completos.

No se modificaron modelos, servicios de asistencia automática, captura,
offline, QR, cierres ni permisos de otros roles.

## Pruebas y regresiones

- `manage.py check`: OK.
- `makemigrations --check --dry-run`: OK, sin cambios.
- RR. HH. e integraciones: 213/213.
- Bodega: 5/5.
- Roles: incluidos en lote combinado, 51/51 OK.
- Fase 1: 9/9.
- Fase 2: 8/8.
- Fase 3: 8/8.
- Fase 4: 8/8.
- Suite general: 462 pruebas, 412 aprobadas, 50 fallos, 0 errores.

La referencia anterior era 404/454 aprobadas, 50 fallos y 0 errores. Los 50
identificadores de fallo son exactamente los anteriores; las ocho pruebas de
Fase 4 no agregaron regresiones. La enumeración completa está en
`RESULTADOS_TEST_JEFE_CUADRILLA_FASE_4.txt`.

## Limitaciones

Los registros sin evidencia histórica o sin atribución individual suficiente
se excluyen. No se implementan nuevas exportaciones, tareas, incidencias,
evaluaciones, sanciones ni cálculos de productividad por hora. El módulo no
altera las cantidades originales.

## Instrucciones de prueba manual

1. Usar SQLite aislada y una cuenta de prueba del grupo Jefe de cuadrilla.
2. Crear por Recursos Humanos dos cuadrillas activas propias y otra cuadrilla
   del mismo huerto con otro jefe.
3. Crear una planilla compartida con cosechas y entregas de trabajadores de
   ambas cuadrillas. Verificar que el Jefe vea solo sus filas y que kilos,
   bines y capachos no se dupliquen.
4. Abrir `/jefe-cuadrilla/produccion/` y probar día, semana, mes, intervalo,
   filtros, selector y paginación.
5. Abrir producción desde Mi cuadrilla, la ficha individual y el detalle de
   planilla. Confirmar gráficos, precisión decimal y ausencia de economía.
6. Trasladar un trabajador o cambiar el responsable; el acceso anterior debe
   desaparecer, incluso mediante URL directa.
7. Intentar registrar, corregir, eliminar, escanear QR, abrir ganancias,
   contratos o auditoría; todas las superficies prohibidas deben seguir
   denegadas.
8. Repetir con Supervisor y Administrador para confirmar que conservan sus
   permisos existentes.

La Fase 5 no fue iniciada.
