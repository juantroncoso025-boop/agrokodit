# Informe Fase 4 — Gestión de trabajadores

## Resultado

Se implementó exclusivamente el módulo administrativo de fichas laborales en `/administrador/trabajadores/`. Reutiliza `Trabajador`, `TrabajadorForm`, `guardar_formulario`, contratos, documentación, historial y permisos de Recursos Humanos. No se creó un segundo modelo ni se realizaron migraciones.

## Funcionalidades

- Listado general con búsqueda por nombre/apellido/RUT, estado, cargo laboral, perfil, huerto, cuadrilla y planillera.
- Paginación de 50 registros e indicadores de activos/inactivos, cuenta, huerto, cuadrilla, planillera, contrato vigente y documentación pendiente/vencida.
- Registro sin creación automática de cuenta.
- Edición con validación de RUT y auditoría existente.
- Ficha individual con datos personales, laborales, cuenta, contratos, documentación, QR e historial.
- Activación/desactivación laboral separada de la cuenta de acceso, con motivo y confirmación.
- Bloqueo de desactivación cuando existen planillas abiertas.
- QR administrativo separado: renovación/revocación excepcional mediante POST, CSRF, motivo, confirmación, UUID versionado, historial y auditoría obligatoria.

No se reasignan automáticamente trabajadores, tareas, incidencias, contratos, permisos, producción ni asistencia. No se regeneran QR al editar fichas.

## Seguridad previa

Las rutas nuevas exigen usuario autenticado, activo, rol Administrador efectivo y POST para escrituras. Los formularios reutilizan permisos centralizados y no confían en cargo laboral, grupos antiguos ni parámetros del navegador. La gestión de documentos se mantiene en Recursos Humanos y no expone archivos ni diagnósticos en la ficha. La política global de superusuarios no fue modificada.

La ruta histórica de eliminación de trabajadores se conserva sin cambios para compatibilidad y sus pruebas existentes; la consola administrativa nueva no ofrece eliminación. La eliminación histórica mantiene sus validaciones de registros protegidos, pero requiere revisión posterior para una política única.

## Archivos modificados

- `pagina/trabajadores_admin.py`.
- `pagina/urls.py`.
- `pagina/views.py`.
- `pagina/trabajadores.py` (sin cambios funcionales finales respecto del borrador de bloqueo).
- `pagina/templates/pagina/administrador_trabajadores.html`.
- `pagina/templates/pagina/administrador_trabajador_form.html`.
- `pagina/templates/pagina/administrador_trabajador_detalle.html`.
- `pagina/tests_administrador_fase4.py`.
- Matrices administrativas.

No hubo migraciones ni cambios de datos reales.

## Pruebas

- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: aprobado, sin cambios.
- Fase 4: **8/8 aprobadas**.
- Fases 2, 3 y 4 combinadas: **27/27 aprobadas**.
- Fase 4 + eliminación histórica: **25/25 aprobadas**.
- Suite general final: **534 pruebas, 483 aprobadas, 51 fallos, 0 errores**.

Referencia: 526/475/51/0. Diferencia: +8 pruebas y +8 aprobadas; los fallos y errores no aumentaron. Los 51 identificadores permanecen en el inventario histórico y no se modificaron expectativas.

## Limitaciones

El desarrollo completo de asignaciones corresponde a Fase 10. No se implementó Gerencia, Fase 5, transferencia de tareas/incidencias, migración de cuentas, invalidación explícita de sesiones de terceros ni cambios en el protocolo offline. La visualización en navegador queda pendiente sin página compartida. La ruta histórica de eliminación requiere una decisión posterior para unificar completamente la política de no eliminación sin romper compatibilidad existente.
