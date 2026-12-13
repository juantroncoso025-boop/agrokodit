# AgroKODIT · Auditoría inicial del Jefe de cuadrilla

**Dictamen:** el rol existe, pero el panel compartido de supervisión no cumple los permisos definitivos. La prioridad no es crear pantallas: es separar la consulta operativa de las remuneraciones y definir qué registros pertenecen a cada cuadrilla. Ocultar enlaces no resolvería ninguno de los dos problemas.

**Alcance:** lectura estática del código. No se consultaron cuentas, grupos ni datos reales; no se ejecutaron pruebas ni se certificó el comportamiento desplegado en Atlas. Este informe es el único entregable; ninguna fase está iniciada.

## Estado de los ocho módulos

| Módulo | Clasificación | Qué existe y qué falta |
|---|---|---|
| Mi cuadrilla | Parcial | El listado de trabajadores muestra identidad, cargo, supervisor y estado. Filtra por supervisor individual, no por las cuadrillas de las que la cuenta es responsable. No distingue dos cuadrillas del mismo jefe. |
| Asistencia de trabajadores | Parcial | Hay listado, estados, entradas, salidas, validación visible e historial por registro. El jefe no tiene permiso para editar ni validar; el filtro de filas sigue la relación individual de supervisor. |
| Producción | Incompatible | Existen kilos, bines, cosechas, entregas de capachos y detalle de planilla. Hay vías de lectura que incluyen ganancias y un total de capachos que abarca toda la planilla. |
| Tareas laborales | Inexistente | No se identificó modelo persistente, servicio, ruta ni interfaz de gestión de tareas de cuadrilla. Una asignación de trabajador u horario no es una tarea. |
| Incidencias | Inexistente | No se identificó un flujo de incidencias operativas de cuadrilla. Licencias, permisos laborales e historial administrativo no son sustitutos. |
| Mi asistencia | Parcial | Existe calendario mensual de solo lectura ligado a la cuenta; su lista de roles admitidos excluye al jefe. |
| Reportes | Parcial | Existen reportes de asistencia y producción con filtros, agregados y exportación. Usan el alcance por supervisor. El permiso de reporte productivo también abre Ganancias, incompatible con la prohibición de consultar remuneraciones. |
| Historial | Parcial | Existen historial de cosechas y trazas por asistencia. No hay una cronología operativa de cuadrilla separada de datos privados ni historial de tareas e incidencias. |

## Panel, navegación y permisos

[La resolución del panel](./pagina/views.py#L78) envía al jefe a `panel_supervisor`. Tanto `/supervisor/` como `/jefe-cuadrilla/` llaman a la misma [vista](./pagina/views.py#L143), compartida con Administrador, Supervisor y Supervisor de campo. [La plantilla del jefe](./pagina/templates/pagina/jefe_cuadrilla.html) hereda el [panel genérico](./pagina/templates/pagina/panel_gestion.html) y cambia el encabezado; no define los ocho módulos. El [menú](./pagina/operaciones.py#L40) deriva de permisos y añade Ganancias al permitir reporte de producción. Los estilos de [navegación](./pagina/static/cartelera/css/navegacion.css) y su [JavaScript](./pagina/static/cartelera/js/navegacion.js) son compartidos: resuelven presentación, apertura y foco, no autorización. Son reutilizables sin cargar controles de captura, cierre de jornada ni escritura offline.

**Existente:** [la matriz Django](./pagina/roles.py#L40) concede al jefe únicamente `view_trabajador`, `view_asistencia`, `view_cosecha`, `view_planilla`, `reporte_produccion` y `reporte_asistencia`. La comprobación [puede](./pagina/roles.py#L70) exige tanto inclusión en la matriz como permiso efectivo Django. Cargo laboral en la ficha y rol de acceso no son equivalentes. Supervisor sí tiene `validar_asistencia`: no heredar sus capacidades por compartir panel. El administrador es un caso distinto.

**Restricciones representadas en la matriz:** sin registro de capachos, kilos o bines; sin modificación ni validación de asistencia; sin reasignación de trabajadores, apertura/cierre de producción, gestión de cuentas, roles, precios o bodega. Sin permisos de contratos, documentación, historial de RR. HH. ni auditoría global. **Incompatible en la práctica con la política de privacidad:** carecer de permisos de RR. HH. no impide leer pagos en superficies operativas. **Inexistente:** autorización específica de gestión de tareas e incidencias. No habilitar permisos genéricos de cambio sobre trabajadores, asistencias o planillas para suplirla.

### Rutas y superficies que deben tratarse por separado

| Superficie actual ([rutas](./pagina/urls.py)) | Control o decisión pendiente |
|---|---|
| `/gestion/{trabajadores,asistencias,cosechas,planillas}/` | Listados por permiso y registros visibles. Verificar también fichas enlazadas, opciones de filtros y columnas, no solo la lista. Las rutas genéricas de registro y edición no forman parte de la gestión del jefe. |
| `/planillas/<pk>/` y descarga CSV | Una planilla visible no autoriza consultar todas sus entregas ni salarios. Aplicar alcance antes de sumar o exportar. |
| `/reportes/{asistencia,produccion}/`, `/ganancias/` | Mantener lecturas operativas acotadas; separar el acceso económico en el servidor y en el menú. |
| `/cosechas/historial/`, `/asistencia/<pk>/historial/` | Fuentes parciales. Un historial por objeto no sustituye un historial de cuadrilla. No conceder acceso global al historial de trabajadores. |
| `/trabajador/asistencia/` | [Vista GET personal](./pagina/views.py#L168): reutilizable con identidad del usuario autenticado; no aceptar un trabajador elegido en la URL. |
| `/asistencia/<pk>/validar/`, rutas de Planillera, asignaciones y módulos privados de RR. HH., `/auditoria/` | No son destinos del nuevo panel. Preservar la denegación también mediante acceso directo; no usar reportes privados de RR. HH. como backend del jefe. |

## Hallazgos prioritarios

1. **Remuneraciones: exposición identificable por código.** [Ganancias](./pagina/ganancias.py#L21) protege su consulta con el mismo permiso que producción y exporta tarifa y ganancia por persona. El [listado genérico de cosechas](./pagina/operaciones.py#L195) también incluye ganancia. El [CSV de detalle de planilla](./pagina/planillas.py#L178) incluye tarifa y pago laboral independientemente de la condición aplicada a precios de producción. Separar destinos y usar una lista explícita de campos operativos; comprobar HTML y descargas de rutas existentes, aunque se cree otro panel.
2. **Cruce de capachos en planillas mixtas.** El [detalle](./pagina/planillas.py#L116) restringe cosechas y trabajadores, pero carga entregas solo por planilla y suma todas sus cantidades. El [HTML](./pagina/templates/pagina/detalle_planilla.html#L4) muestra ese total: se pueden inferir entregas ajenas aunque las filas individuales sí estén restringidas. Requerir el mismo alcance para filas y agregados.
3. **La autoridad actual y la planificada no coinciden.** [Cuadrilla](./pagina/models.py#L41) tiene huerto, estado y cuenta responsable; la ficha tiene cuadrilla, huerto, supervisor, planillera y huerto textual. [Asignaciones de RR. HH.](./pagina/asignaciones.py#L134) copia el responsable al supervisor al asignar la cuadrilla, pero [las consultas](./pagina/acceso.py#L87) deciden por supervisor, no por pertenencia y responsabilidad vigentes. Ante una discrepancia pueden incluir personas ajenas o excluir legítimas. Asimismo, los [filtros](./pagina/forms.py#L348) representan la cuadrilla por usuario responsable: no distinguen varias cuadrillas del mismo jefe. No autorizar por nombre, texto del huerto, planillera ni unión permisiva de ambas relaciones.
4. **Historia tras un traslado.** Filtrar eventos antiguos por la ficha actual puede mostrar al nuevo jefe datos del período anterior. El historial de asignación es evidencia potencial, no garantía de cobertura temporal. Para historia y reportes por fecha, definir pertenencia y jefatura a fecha del hecho; si el origen no es demostrable, excluir el dato, sin inventar asignaciones ni reescribir históricos.

## Reutilización e integraciones

- **Padrón:** [Huerto, Cuadrilla y Trabajador](./pagina/models.py) como fuente relacional; RR. HH. conserva la escritura mediante [asignaciones](./pagina/asignaciones.py). Propuesta: alcance propio del jefe por cuadrilla activa de la cual es responsable, con conjuntos vacíos sin autorización. No modificar la semántica compartida de Supervisor o Planillera.
- **Asistencia:** reutilizar Asistencia y, por campos permitidos, HistorialAsistencia. Para uso personal, [ficha_personal](./pagina/acceso.py#L21) prioriza el vínculo de cuenta y contempla ficha sin cuenta con RUT igual al usuario. Comprobar ficha ausente/inactiva; no usar el padrón de subordinados como sustituto de identidad. No llamar a servicios de marcación, corrección o validación.
- **Planillera y Cosechero:** leer Cosecha, Planilla y EntregaCapacho; no recalcular ni registrar producción. La planillera y su huerto operativo determinan un padrón de captura diferente de la jefatura. La consulta personal del cosechero tampoco autoriza al jefe. Reutilizar filtros de fecha, paginación y exportación solo después de acotar registros y columnas.
- **Historial:** evaluar HistorialAsignacion, HistorialCosecha e HistorialAsistencia como fuentes de eventos mínimos. No entregar valores administrativos completos, observaciones privadas, historiales de contratos/documentos ni [auditoría global](./pagina/auditoria.py). Para futuras tareas e incidencias, mantener trazabilidad de sus propias escrituras sin dar acceso de lectura a toda la auditoría.

## Propuesta de nueve fases (no ejecutadas)

| Fase | Cambio propuesto y criterio de aceptación |
|---|---|
| 1 · Alcance y panel | Separar el destino del jefe sin romper los alias de supervisión. Definir selector de cuadrillas y política histórica; cerrar vías económicas existentes para este rol. Sin cuadrilla autorizada, ninguna fila, opción de filtro o total ajeno. |
| 2 · Mi cuadrilla | Listar varias cuadrillas propias y sus trabajadores con campos mínimos; probar mismo huerto con distinto responsable, cuadrilla inactiva y supervisor heredado discrepante. Sin controles de reasignación. |
| 3 · Asistencia de trabajadores | Consulta por fecha y trabajador autorizado, sin acciones de escritura. Verificar denegación de validación, edición y marcación, incluso fuera del menú. |
| 4 · Producción | Lectura de capachos, kilos y bines con filas, totales y exportaciones del mismo conjunto; usar una planilla mixta para verificar ausencia de aportes ajenos, tarifas y pagos. Sin tocar la captura ni el cierre de jornada. |
| 5 · Tareas laborales | Diseñar modelo y servicio vinculados a cuadrilla, responsable y destinatario autorizado; definir estados y operaciones con negocio. Validar pertenencia en cada escritura y auditar cambios, sin modificar la ficha laboral. |
| 6 · Incidencias | Diseñar registro operativo y seguimiento acotados a cuadrilla. Distinguir incidencias de expedientes privados y de correcciones de asistencia; impedir referencias cruzadas y auditar transiciones. |
| 7 · Mi asistencia | Habilitar consulta personal equivalente al calendario existente sin habilitar el panel de trabajador completo. Probar sin ficha, ficha propia y selección ajena rechazada. |
| 8 · Reportes e historial | Implementar consultas y cronología por cuadrilla/fecha, con proyección operativa común para pantalla y archivos. Probar traslados, cambios de responsable, datos antiguos sin atribución y ausencia de sueldos o datos privados. |
| 9 · Verificación final | Matriz positiva y negativa por rol, método, objeto, filtro, agregado y descarga. Probar dos jefes en un huerto y un jefe con dos cuadrillas. Comparar regresiones por identificador y preservar Atlas, QR, asistencia automática, producción y offline. |

## Pruebas disponibles y límites de evidencia

[Roles y acceso](./pagina/tests_roles_acceso.py) comprueba alcance del jefe, pero la ficha del caso se asigna por supervisor, sin establecer una cuadrilla formal: no prueba aislamiento entre cuadrillas. [Roles laborales](./pagina/tests_roles_laborales.py) y [asignaciones RR. HH.](./pagina/tests_recursos_humanos_asignaciones.py) aportan cobertura de cargo y asignaciones. Las suites de [Planillera](./pagina/tests_planillero_cosechas.py), [capachos](./pagina/tests_capachos.py), [asistencia automática](./pagina/tests_asistencia_automatica.py), [offline](./pagina/tests_offline.py) e [integración de Fase 9](./pagina/tests_integracion_fase9.py) son referencias de no regresión, no certificación del rol nuevo.

**Línea base documental, no reejecutada:** [213/213 de RR. HH. e integraciones](./RESULTADOS_TEST_FASE_9.txt), [5/5 de Bodega y 377/429 generales, 52 fallos y cero errores](./INFORME_CORRECCION_BODEGA.md). Los lotes específicos no se suman al general. La siguiente autorización debería cubrir expresamente la Fase 1; esta auditoría no cambia código, permisos, modelos, QR, sincronización ni datos.
