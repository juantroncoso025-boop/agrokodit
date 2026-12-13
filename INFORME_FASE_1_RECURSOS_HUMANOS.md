# Informe Fase 1 — Recursos Humanos AgroKODIT

**Fecha:** 2026-12-09  
**Estado:** Fase 1 finalizada. Fases 2–8 no iniciadas.  
**Base de validación:** bases de prueba aisladas de Django. No se modificaron datos reales.

## 1. Funcionalidades implementadas

### Panel de Recursos Humanos

- Se mantuvo la ruta existente `/recursos-humanos/`.
- Se reemplazó la herencia del panel genérico por un panel específico de Recursos Humanos.
- Se muestran exactamente los ocho módulos autorizados:
  1. Trabajadores.
  2. Asistencia.
  3. Asignaciones.
  4. Contratos.
  5. Jornadas laborales.
  6. Documentación.
  7. Reportes.
  8. Historial.
- El escáner QR quedó dentro de Asistencia.
- Asignaciones, Contratos y Jornadas laborales se identifican como pendientes cuando todavía no tienen un módulo independiente.
- No se presentan enlaces ficticios a funcionalidades inexistentes.
- Se conservaron la navegación, cierre de sesión, normativa, tema claro/oscuro y estructura visual compartida.

### Trabajadores

- Se conservaron los modelos y formularios existentes.
- Se añadió al listado de RR. HH. búsqueda por RUT, nombre y apellido.
- Se añadieron filtros web por:
  - estado activo/inactivo;
  - huerto;
  - supervisor/cuadrilla;
  - planillera;
  - rol laboral.
- Se mantienen registro, edición, ficha individual, historial y validación de RUT.
- Se mantiene la prevención de RUT duplicados.
- La ficha puede asociarse a una cuenta existente, pero no crea cuentas automáticamente.
- La edición conserva las asignaciones existentes.

### QR permanente

- Recursos Humanos puede visualizar y descargar el QR vigente.
- Recursos Humanos no puede renovarlo ni revocarlo.
- La restricción se aplicó en backend en `qr_views.ficha` y `qr_views.cambiar_qr`, no sólo ocultando botones.
- La edición de datos personales no modifica `qr_uuid`.

### Seguridad y auditoría

- Las rutas continúan verificando autenticación, rol y permisos.
- La edición de trabajadores mantiene historial laboral y auditoría obligatoria.
- Si falla la auditoría obligatoria, la edición se revierte.
- Recursos Humanos no puede crear usuarios, modificar grupos/permisos, eliminar permanentemente trabajadores, validar asistencias, acceder a producción/bodega ni consultar la auditoría administrativa global.

## 2. Archivos creados y modificados

### Creado

- `pagina/tests_recursos_humanos.py`: suite específica de Fase 1.
- `pagina/templates/pagina/recursos_humanos.html`: panel específico con los ocho módulos.
- `INFORME_FASE_1_RECURSOS_HUMANOS.md`: este informe.

### Modificados

- `pagina/forms.py`: nuevo formulario de filtros completos para trabajadores de RR. HH.
- `pagina/operaciones.py`: uso del formulario específico y aplicación de filtros sin alterar los filtros de otros roles.
- `pagina/qr_views.py`: renovación/revocación de QR reservada al Administrador; visualización y descarga permanecen disponibles según alcance.

No se modificaron modelos, migraciones, permisos, códigos QR, datos reales, plantillas compartidas, Cosechero ni Planillero.

## 3. Cambios de permisos

No se modificó la matriz de permisos existente.

Se reforzó el control funcional del endpoint de QR: aunque Recursos Humanos posee `change_trabajador` para editar fichas, la renovación y revocación del QR requieren además el rol Administrador.

El rol Recursos Humanos conserva únicamente:

```text
pagina.view_trabajador
pagina.add_trabajador
pagina.change_trabajador
pagina.view_asistencia
pagina.add_asistencia
pagina.change_asistencia
pagina.reporte_asistencia
pagina.ver_historial_trabajador
```

## 4. Migraciones

No se crearon ni modificaron migraciones. La Fase 1 utiliza los campos y modelos existentes.

## 5. Pruebas ejecutadas

| Comando/alcance | Resultado |
|---|---:|
| `manage.py check` | Aprobado |
| `py_compile` de archivos Python modificados y suite nueva | Aprobado |
| `manage.py test pagina.tests_recursos_humanos --noinput` | **15/15 aprobado** |
| `manage.py test pagina.tests_offline pagina.tests_planillero_cosechas pagina.tests_capachos pagina.tests_roles_laborales --noinput` | **56/56 aprobado** |
| Pruebas focalizadas de auditoría: RR. HH., precios y corrección Planillero | **4/4 aprobado** |
| Diagnósticos de archivos Python modificados | Sin errores reportados |

### Cobertura de la suite RR. HH.

La suite comprueba:

1. Inicio de sesión y redirección al panel correcto.
2. Visualización de los ocho módulos.
3. Registro de trabajadores.
4. Validación de RUT.
5. Prevención de duplicados.
6. Edición de fichas.
7. Búsqueda y filtros.
8. Activación y desactivación de fichas.
9. Conservación del QR.
10. Visualización y descarga del QR.
11. Historial del trabajador.
12. Auditoría obligatoria y rollback ante fallo.
13. Denegación de creación de cuentas.
14. Denegación de modificación de grupos.
15. Denegación de eliminación permanente.
16. Denegación de validación de asistencia.
17. Denegación de producción, capachos, precios, ganancias y bodega.
18. Denegación de auditoría administrativa.
19. Denegación de renovación/revocación de QR.
20. Protección de accesos directos.

No se ejecutó Playwright porque no había páginas del navegador compartidas en el entorno. La interfaz quedó validada mediante renderizado y pruebas HTTP de Django.

## 6. Errores encontrados

- No se encontraron errores nuevos en `manage.py check`.
- No se encontraron errores en la suite propia de RR. HH.
- Los fallos históricos de la suite general no fueron corregidos ni reinterpretados en esta fase.
- MongoDB Atlas no se validó en vivo porque el entorno mantiene la limitación DNS/timeout SRV documentada en `INFORME_ESTABILIDAD_AGROKODIT.md`.

## 7. Funcionalidades pendientes

Quedan explícitamente fuera de la Fase 1:

- Fase 2 y posteriores.
- Gestión estructurada de asignaciones mediante entidades de huerto, cuadrilla y planillera.
- Contratos laborales.
- Jornadas planificadas, turnos y reglas laborales.
- Reportes específicos de contratos, dotación, ausentismo avanzado y asignaciones históricas.
- Cualquier cambio de grupos, permisos o creación de usuarios por RR. HH.

Las tarjetas pendientes del panel no generan enlaces 404/500 ni simulan operaciones inexistentes.

## 8. Instrucciones para prueba manual

1. Iniciar el entorno de prueba aislado configurado para el proyecto.
2. Iniciar sesión con una cuenta perteneciente al grupo `Recursos Humanos`.
3. Abrir `/recursos-humanos/` o `/panel/`.
4. Verificar los ocho módulos y que QR aparezca dentro de Asistencia.
5. Abrir Trabajadores y probar búsqueda por RUT/nombre/apellido.
6. Probar filtros de estado, huerto, supervisor y planillera.
7. Registrar una ficha con RUT válido y confirmar que no se crea una cuenta nueva.
8. Editar datos personales y comprobar que el QR descargado conserva el mismo código.
9. Intentar renovar o revocar el QR mediante POST: debe responder `403`.
10. Intentar abrir Administración, Producción, Bodega, Planillas y Auditoría: deben mantenerse denegados para RR. HH.
11. Revisar el historial desde la ficha del trabajador.
12. Probar el reporte de asistencia y sus filtros/exportaciones disponibles.

## 9. Cierre

La Fase 1 queda finalizada con el panel específico, gestión reforzada de trabajadores, filtros, QR permanente protegido, auditoría obligatoria y suite propia aprobada. No se continúa automáticamente con la Fase 2.
