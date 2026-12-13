# Matriz de validacion del historial centralizado

| Fuente | Proyeccion | Solo lectura | Evidencia |
|---|---|---|---|
| AuditoriaAccion | Usuario, rol, modulo, accion, registro y cambios sanitizados | Si | ID `auditoria:<pk>` |
| HistorialTrabajador | Cambios laborales | Si | ID `trabajador:<pk>` |
| HistorialAsistencia | Cambios de asistencia | Si | ID `asistencia:<pk>` |
| HistorialAsignacion | Asignaciones | Si | ID `asignacion:<pk>` |
| HistorialContrato/Documento/Jornada | RR. HH. | Si | IDs por fuente |
| HistorialCosecha/Precio | Produccion y precios historicos | Si | IDs por fuente |
| HistorialTarea/Incidencia | Operacion y seguimiento | Si | IDs por fuente |

Todas las consultas se ordenan por fecha y clave, se paginan a 50, rechazan mas de 5.000 filas y no crean una copia persistente de los eventos originales.
