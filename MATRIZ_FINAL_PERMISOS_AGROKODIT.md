# Matriz final de permisos efectivos

| Perfil | Alcance | Puede consultar | Puede crear/editar | Puede validar/exportar | Sin acceso / restricciones |
|---|---|---|---|---|---|
| Cosechero | Propia identidad y registros autorizados | Asistencia, QR, producción e historial propios | No registra asistencia ni producción desde consultas | Sólo exportaciones explícitamente autorizadas | Otros trabajadores, administración, bodega y configuración |
| Planillera | Trabajadores y planillas formalmente asignados | Asistencia operativa, cosechas, kilos, bines y planillas propias | Registros operativos autorizados y abiertos | Exportaciones autorizadas; no validación administrativa | Bodega, inventario, precios, tareas, incidencias, cuentas |
| Recursos Humanos | Alcance laboral autorizado | Trabajadores, asistencia, asignaciones, contratos, jornadas, documentación, reportes e historial | Gestión RR. HH. autorizada | Reportes/exportaciones protegidas | Producción operativa, bodega, tareas/incidencias, auditoría global |
| Jefe de cuadrilla | Cuadrillas activas y evidencia histórica acreditada | Mi cuadrilla, asistencia, producción, tareas, incidencias, mi asistencia, reportes e historial | Sólo tareas/incidencias de su alcance | Reportes/exportaciones autorizadas | No modifica asistencia/producción ni QR personales; no reasigna ni cierra planillas |
| Administrador | Gestión general autorizada | 13 módulos según estado de la matriz de módulos | Sólo operaciones implementadas y protegidas por objeto/estado | Exportaciones y auditoría según permisos | No edita/elimina auditoría/historial; no usa cargo, grupo o `is_staff` para elevarse |
| Gerencia | Consulta y supervisión autorizada | Indicadores y reportes publicados para Gerencia | Ninguna edición operativa | Exportaciones autorizadas | Sin usuarios/permisos, configuración, escritura operativa o auditoría global |

Reglas transversales: usuario autenticado y activo, rol efectivo centralizado, permiso específico, objeto autorizado, CSRF en POST, auditoría obligatoria y respuestas privadas. Un cargo laboral, grupo múltiple, permiso directo, ruta antigua, `is_staff` o `is_superuser` no sustituye la política de rol. Auditoría e historiales son inmutables desde la aplicación.
