# Plan de desarrollo del Administrador

Este documento planifica 15 fases. Solo la Fase 1 (auditoría) queda ejecutada mediante los cuatro informes de esta entrega. Las fases siguientes requieren autorización independiente.

| Fase | Objetivo | Dependencias y archivos | Riesgos | Pruebas y aprobación |
|---|---|---|---|---|
| 1. Auditoría inicial | Inventariar funciones, permisos y riesgos | `models.py`, `roles.py`, `admin.py`, `urls.py`, módulos y 51 fallos | Clasificación incompleta | Informe, matriz y riesgos aprobados |
| 2. Panel principal | Navegación de 13 módulos con indicadores reales | `views.py`, templates, navegación, CSS | Indicadores ficticios o fuga | Pruebas de menú, responsive y permisos |
| 3. Usuarios y permisos | Consola segura de cuentas, roles y estados | `admin.py`, `roles.py`, `forms.py`, auditoría | Elevación, staff/superuser | Matriz completa, URL directa, CSRF, rollback |
| 4. Trabajadores | Gestión administrativa acotada | `Trabajador`, formularios, historiales | RUT ambiguo, privados | Aislamiento, historial, eliminación protegida |
| 5. Asistencia y validación | Validación autorizada y auditable | `Asistencia`, jornadas, QR, auditoría | Cambiar históricos, descansos | Denominadores, noches, permisos, auditoría |
| 6. Cosechas | Consulta y corrección administrativa | `Cosecha`, `EntregaCapacho`, QR | Duplicación | Totales y idempotencia |
| 7. Producción | Indicadores y correcciones autorizadas | producción, Planillera, reportes | Alterar registro operativo | Decimal, planilla cerrada, duplicados |
| 8. Planillas | Gestión administrativa de ciclo | `Planilla`, planillero, offline | Reapertura indebida | inicio/cierre/offline/rollback |
| 9. Bodega e inventario | Diseñar e implementar dominio real | `RecepcionBodega` más modelos nuevos solo si se autorizan | Inventario ficticio | stock, movimientos, ajustes, Decimal |
| 10. Huertos y cuadrillas | Administración de estructura y responsables | `Huerto`, `Cuadrilla`, asignaciones | Pérdida de evidencia | traslados, responsable actual/histórico |
| 11. Precios y tarifas | Vigencias e historial económico | `PrecioFruta`, `HistorialPrecioFruta` | Revalorización retroactiva | precios históricos y permisos |
| 12. Tareas e incidencias | Transferencia administrativa segura | `jefe.py`, historiales, nuevos servicios si proceden | borrar responsable previo | evento anterior/nuevo/motivo/fecha |
| 13. Reportes generales | Unificar consultas/exportaciones | reportes, exportaciones, auditoría | fórmulas y privacidad | PDF/XLSX/CSV, límites, auditoría |
| 14. Auditoría, historial y configuración | Solo lectura histórica y configuración controlada | `auditoria.py`, historiales, settings | secretos o mutabilidad | no editar/eliminar, no-store |
| 15. Integración y verificación final | Verificar perfiles y regresiones | todas las fases, SQLite/Atlas/navegador/QR | regresiones ocultas | suite completa, comparación por IDs |

## Dependencias transversales

1. Definir la matriz efectiva antes de escribir vistas.
2. Reutilizar `roles.py`, `acceso.py`, `operaciones.py`, `auditoria.py`, transacciones y exportadores.
3. No duplicar asistencia automática, QR, producción, capachos, offline ni planillas.
4. Cada escritura administrativa debe validar usuario, rol, permiso, alcance, estado actual y evidencia histórica.
5. Cada exportación debe ser privada, limitada, auditada y protegida contra inyección.
6. Los historiales permanentes y auditoría no se editan ni eliminan.

## Criterios generales de aprobación

- `manage.py check` y `makemigrations --check --dry-run` limpios.
- Pruebas focalizadas y suite completa con identificadores comparables.
- Cero elevaciones por URL, grupo múltiple, permiso directo o cargo laboral.
- Cero cambios de datos reales durante pruebas.
- Rollback si falla auditoría obligatoria.
- Evidencia separada para SQLite, Atlas, navegador y QR físico.

## Estado actual

Solo Fase 1: **completa como auditoría documental**. Panel, módulos administrativos, transferencia de tareas/incidencias, migración de cuentas y desarrollo de Gerencia permanecen pendientes. No se inició Fase 2.
