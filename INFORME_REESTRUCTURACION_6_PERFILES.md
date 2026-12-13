# Informe de auditoría y planificación — Reestructuración a 6 perfiles

## Estado

Etapa 1: **Auditoría y planificación**. No se modificó código funcional, grupos, permisos, usuarios, datos, Atlas, QR ni migraciones. La Etapa 2 requiere autorización posterior.

Referencia recibida: 490 pruebas generales, 440 aprobadas, 50 fallos históricos, 0 errores; RR. HH. 213/213; Bodega 5/5; roles/Fases 1–8 74/74; Jefe + Fase 9 61/61; Fase 9 5/5.

## Hallazgos principales

- [roles.py](./pagina/roles.py) todavía declara 12 nombres de rol: Administrador, Supervisor, Supervisor de campo, Jefe de cuadrilla, Cosechero, Planillero, Recursos Humanos, Encargado de cosecha, Encargado de producción, Encargado de asistencia, Encargado de bodega y Operario agrícola.
- [acceso.py](./pagina/acceso.py) contiene ramas directas para los perfiles antiguos, incluida visibilidad por `huerto_asignado`, producción, bodega y asistencia.
- `Trabajador.RolLaboral` contiene cargos laborales como cosechador, encargado de bodega y encargado de producción; son datos laborales y no equivalen a grupos de acceso.
- [admin.py](./pagina/admin.py), [urls.py](./pagina/urls.py), vistas, paneles, plantillas, JavaScript, comandos y pruebas contienen referencias directas o indirectas a roles antiguos.
- Las migraciones históricas conservan nombres y permisos antiguos. No deben editarse destructivamente; los nombres de auditoría deben permanecer.
- No existe todavía un perfil Gerencia centralizado equivalente a los seis perfiles objetivo: debe diseñarse antes de conceder permisos.
- No se encontró una migración idempotente de usuarios a seis perfiles. Debe diseñarse con dry-run, revisión de ambigüedades, auditoría y rollback.

## Dependencias que deben conservarse

### Cosechero y Planillera

Conservar QR permanente propio, asistencia automática al primer capacho válido, idempotencia, fecha/hora offline original, planillas, capachos, kilos, bines, precios históricos y precisión Decimal. Planillera además conserva asistencia de trabajadores, jornadas, asistencia personal y sincronización offline.

### Recursos Humanos

Conservar los ocho módulos existentes: Trabajadores, Asistencia, Asignaciones, Contratos, Jornadas laborales, Documentación, Reportes e Historial. La documentación privada debe seguir fuera de offline y de exportaciones no autorizadas.

### Jefe de cuadrilla

Conservar Mi cuadrilla, Asistencia de trabajadores, Producción, Tareas, Incidencias, Mi asistencia, Reportes e Historial. Mantener responsable actual, evidencia histórica, aislamiento por cuadrilla y bloqueo de lectura/escritura ajena.

### Administrador y Gerencia

Administrador debe reunir gestión general de usuarios, permisos, trabajadores, operaciones, bodega, inventario, huertos/cuadrillas, precios, tareas, incidencias, reportes, auditoría y configuración, pero aún hay funciones parciales o distribuidas. Gerencia debe ser consulta/supervisión y no recibir edición operativa, administración de usuarios ni configuración.

## Plan por etapas

1. **Etapa 1 — Auditoría y planificación:** este informe, matrices, plan de migración y resultados de auditoría.
2. **Etapa 2 — Centralización:** una única fuente de roles, permisos, rutas y menús; sin eliminar compatibilidad hasta tener migración aprobada.
3. **Etapa 3 — Integración:** consolidar Cosechero, Planillera, RR. HH. y Jefe sin perder funciones.
4. **Etapa 4 — Administrador:** integrar funciones generales faltantes, con auditoría y permisos mínimos.
5. **Etapa 5 — Gerencia:** implementar consulta ejecutiva, indicadores y exportaciones autorizadas.
6. **Etapa 6 — Migración y validación:** dry-run, migración reversible, revisión de ambiguos, pruebas SQLite/Atlas/navegador/QR/offline y validación final.

## Riesgos y bloqueos

El principal riesgo es confundir cargo laboral con perfil de acceso o elevar privilegios al convertir cuentas antiguas. También hay riesgo de romper QR/offline, exponer documentación, perder evidencia histórica o transferir indebidamente tareas/incidencias abiertas. La transferencia administrativa de tareas e incidencias sigue pendiente y no se implementa en esta etapa.

## Archivos auditados representativos

[pagina/roles.py](./pagina/roles.py), [pagina/acceso.py](./pagina/acceso.py), [pagina/models.py](./pagina/models.py), [pagina/urls.py](./pagina/urls.py), [pagina/admin.py](./pagina/admin.py), [pagina/jefe.py](./pagina/jefe.py), [pagina/jefe_fase8.py](./pagina/jefe_fase8.py), [pagina/offline.py](./pagina/offline.py), [pagina/auditoria.py](./pagina/auditoria.py), [pagina/exportaciones.py](./pagina/exportaciones.py), [config/urls.py](./config/urls.py), plantillas de paneles, JavaScript offline/QR, migraciones y suites de pruebas.

## Decisión

La base está preparada para diseñar la centralización, pero **no está autorizada la Etapa 2** hasta revisar estas matrices y resolver la estrategia de cuentas ambiguas.
