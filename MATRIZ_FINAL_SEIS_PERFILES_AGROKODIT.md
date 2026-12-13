# Matriz final de los seis perfiles

## Etapa 6: colleras y labores

| Perfil | Colleras | Labores agrícolas |
|---|---|---|
| Cosechero | Consulta de su propia collera | Consulta de labores asignadas |
| Planillera | Consulta de trabajadores autorizados | Consulta limitada por trabajadores autorizados |
| Recursos Humanos | Gestiona asignaciones y colleras | Consulta laboral autorizada |
| Jefe de cuadrilla | Consulta de sus cuadrillas | Gestiona labores de sus cuadrillas |
| Administrador | Gestión completa auditada | Gestión completa auditada |
| Gerencia | Estadísticas y reportes | Consulta y reportes |

Estas funciones no crean asistencia, producción, remuneraciones ni movimientos de inventario automáticamente.

| Perfil | Consulta | Escritura | Exportación | Restricciones |
|---|---|---|---|---|
| Cosechero | Asistencia, producción, QR e historial propios | No registra desde consultas | Sólo autorizada | Sin datos de otros trabajadores. |
| Planillera | Trabajadores asignados, planillas, asistencia y producción operativa | Capachos, kilos, bines y planillas abiertas autorizadas | Según permisos existentes | Sin validación administrativa, bodega, precios, tareas o incidencias. |
| Recursos Humanos | Ocho módulos RR. HH. e historial laboral | Gestión RR. HH. autorizada | Reportes protegidos | Sin producción operativa, bodega, tareas/incidencias ni auditoría global. |
| Jefe de cuadrilla | Cuadrilla, asistencia, producción, tareas, incidencias, reportes e historial autorizados | Tareas/incidencias dentro de cuadrilla | Reportes autorizados | Sin modificar asistencia/producción, QR personales, reasignaciones ni planillas. |
| Administrador | 13 módulos según autorización | Gestión general implementada por módulo | Reportes y exportaciones auditadas | Auditoría/historial inmutables; sin privilegio por cargo o grupo. |
| Gerencia | Indicadores, consultas y reportes ejecutivos | Ninguna operación operativa | PDF/XLSX/CSV auditado | Sin edición, validación, configuración, documentos privados, QR ajenos ni auditoría global. |

La autorización efectiva exige cuenta autenticada y activa, un único perfil centralizado, permiso específico y alcance de objeto. Los cargos laborales, grupos múltiples, permisos directos e `is_staff` no elevan privilegios.
