# Informe Fase 3 — Usuarios y permisos

## Alcance

Se implementó exclusivamente la consola administrativa de usuarios integrada al panel del Administrador. No se migraron cuentas ni se modificaron datos reales, Atlas, QR, producción, planillas, inventario u offline.

## Rutas y operaciones

- `/administrador/usuarios/`: listado, búsqueda, filtros y paginación de 50.
- `/administrador/usuarios/crear/`: alta de cuentas ordinarias; Administrador está bloqueado.
- `/administrador/usuarios/<id>/`: ficha, permisos efectivos e historial administrativo.
- `/editar/`, `/perfil/`, `/estado/` y `/password/`: POST protegido por CSRF, motivo obligatorio y auditoría.

Se reutilizan `User`, `Group`, `Trabajador`, `asignar_rol()` y `AuditoriaAccion`. No se creó otro sistema de autenticación/autorización.

## Seguridad implementada

- Un único perfil efectivo derivado de grupos centralizados.
- Alta solo de Cosechero, Planillero, Recursos Humanos, Jefe de cuadrilla y Gerencia.
- No se exponen grupos, permisos directos, `is_staff` ni `is_superuser` en formularios ordinarios.
- No se permite editar la propia cuenta, superusuarios, cuentas técnicas ni otros Administradores desde la consola ordinaria.
- No existe eliminación permanente.
- Desactivación mediante `is_active`, con motivo y auditoría.
- Restablecimiento mediante `SetPasswordForm`/`set_password()`; no se guarda ni audita la contraseña.
- Vinculación explícita de una ficha libre con RUT normalizado coincidente; no hay coincidencia automática ambigua.
- Auditoría obligatoria dentro de transacción; un fallo revierte la operación.
- Historial administrativo de solo lectura.

Se corrigió el bypass del Django Admin para administradores ordinarios: no pueden editar cuentas técnicas, su propia cuenta, grupos, permisos directos, `is_staff` o `is_superuser`, ni eliminar usuarios. La asignación de Administrador requiere aprovisionamiento técnico. La política global de superusuarios no fue modificada.

## Riesgos ADM

ADM-01, ADM-02, ADM-04 y ADM-15 tienen mitigaciones implementadas o parciales en esta consola. ADM-03 permanece pendiente de una auditoría global de rutas antiguas. ADM-05 queda protegido en la consola al no incluir documentos ni secretos. ADM-08 y ADM-09 no fueron alterados; ADM-10 no presenta stock ficticio.

## Archivos

`pagina/usuarios_admin.py`, `pagina/forms.py`, `pagina/urls.py`, `pagina/admin.py`, `pagina/views.py`, las tres plantillas `administrador_usuario*`, `pagina/static/cartelera/css/administrador.css`, `pagina/tests_administrador_fase3.py` y las tres matrices administrativas. No hubo migraciones.

## Pruebas

`pagina.tests_administrador_fase3`: **8/8 aprobadas**. Cubren alta, unicidad/validación, vínculo explícito, grupos múltiples y campos manipulados, perfil único, protección técnica, estado, contraseña, CSRF, URL directa, rollback por auditoría, privacidad, denegación a otros perfiles y eliminación bloqueada.

`manage.py check`: aprobado. `makemigrations --check --dry-run`: sin cambios.

La suite general final ejecutó **526 pruebas, 475 aprobadas, 51 fallos y 0 errores**. La referencia era 518/467/51/0; las 8 pruebas nuevas explican el aumento de pruebas y aprobaciones. Los 51 fallos permanecen en la referencia histórica; no se modificaron expectativas ni se eliminaron pruebas. Los fallos del subconjunto histórico corresponden a expectativas/funciones heredadas ya observadas.

## Limitaciones

No se implementó aprovisionamiento privilegiado de Administrador, migración masiva, transferencia de tareas/incidencias, Gerencia ni Fase 4. La invalidación explícita de sesiones de terceros y la revisión visual en navegador requieren una fase específica/entorno disponible.
