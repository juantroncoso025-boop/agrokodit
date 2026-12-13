# Informe Fase 3 — Recursos Humanos: Asignaciones

Fecha de cierre: 2026-12-09.

## Alcance implementado

Se implementó exclusivamente el módulo de **Asignaciones** de Recursos Humanos. No se inició la Fase 4 ni se desarrollaron contratos u otros módulos.

El panel está disponible en `/recursos-humanos/asignaciones/` y contiene las secciones:

- Huertos.
- Cuadrillas.
- Planilleras.
- Trabajadores.
- Personal sin asignación.
- Historial de asignaciones.

Conserva la identidad visual, navegación, tema y adaptación móvil existentes.

## Modelos y relaciones

- `Huerto`: código único, nombre, ubicación, descripción, estado y relación con planilleras.
- `Cuadrilla`: código único, nombre, huerto, responsable autorizado y estado.
- `Trabajador.huerto`: relación estructurada opcional.
- `Trabajador.cuadrilla`: relación estructurada opcional.
- `HistorialAsignacion`: trabajador/responsable afectado, usuario responsable, fecha, vigencia, motivo, asignación anterior y asignación nueva.

Los campos legados `Trabajador.huerto_asignado`, `supervisor` y `planillera` no fueron eliminados. Las operaciones de Fase 3 mantienen sincronizados los valores estructurados y legados para conservar la compatibilidad con Planillera, Cosechero, capachos, producción, offline y filtros existentes.

## Funcionalidades

- Alta, edición y activación/desactivación de huertos.
- Prevención de códigos de huerto duplicados.
- Alta, edición y activación/desactivación de cuadrillas.
- Validación de responsables activos con rol Supervisor, Supervisor de campo o Jefe de cuadrilla.
- Asignación de planilleras activas a huertos.
- Asignación individual y múltiple de trabajadores.
- Filtros por RUT, nombre/apellido, rol, estado, huerto, cuadrilla, planillera y responsable.
- Resumen de trabajadores seleccionados antes de confirmar asignación múltiple mediante confirmación visible del navegador.
- Detección de activos sin huerto, cosecheros sin cuadrilla, cosecheros sin planillera, planilleras sin huerto y relaciones inconsistentes.
- Reasignación con motivo obligatorio y fecha de vigencia.
- Historial append-only; no existe endpoint de eliminación para Recursos Humanos.
- Bloqueo de reasignaciones de trabajadores incluidos en jornadas de producción abiertas.
- Conservación del QR permanente y de los registros históricos.

## Migraciones

Se creó la migración [0026_asignaciones_estructuradas.py](./pagina/migrations/0026_asignaciones_estructuradas.py) y su ajuste de opciones [0027_alter_historialasignacion_options.py](./pagina/migrations/0027_alter_historialasignacion_options.py).

La migración:

1. Crea las entidades estructuradas.
2. Añade relaciones nullable a `Trabajador`.
3. Conserva los campos legados.
4. Crea huertos desde valores legados no vacíos mediante `get_or_create` y asigna la relación estructurada solo cuando está vacía.
5. No elimina ni sobrescribe valores históricos.
6. Tiene reversión no destructiva para conservar los datos legados.

La migración se aplicó en las bases de prueba creadas por la suite. `makemigrations --check --dry-run` informó **No changes detected** en SQLite. No se ejecutó una migración sobre datos reales.

## Auditoría y consistencia

- Toda asignación exige motivo.
- Se guardan valores anteriores y nuevos en `HistorialAsignacion`.
- La auditoría de negocio es obligatoria.
- La operación y su historial se ejecutan dentro de una transacción.
- Un fallo intencional de auditoría revierte todas las modificaciones de una asignación múltiple.
- La asignación múltiple se procesa como una unidad transaccional: no quedan modificaciones parciales confirmadas.
- No se modifica ningún grupo, permiso, rol de acceso ni cuenta de usuario.

## Integración con Planillera y Cosechero

- La ficha de la planillera se sincroniza con el nombre del huerto legado cuando existe una ficha vinculada.
- El padrón actual de Planillera continúa resolviéndose mediante los campos legados, ahora actualizados por el módulo estructurado.
- No se modificaron capachos, kilos, bines, códigos QR ni jornadas de producción.
- Los cambios de huerto o planillera no eliminan asistencia ni producción histórica.
- Las jornadas de producción abiertas bloquean la reasignación del trabajador para evitar cambios retroactivos de responsabilidad.
- El servidor no puede conocer un pendiente offline que aún permanece únicamente en el dispositivo; esta limitación de visibilidad se conserva y se documenta. La operación offline persistida en servidor sigue siendo idempotente.

## Permisos

Se agregó únicamente el permiso específico `pagina.gestionar_asignaciones` al rol Recursos Humanos y al rol Administrador. No se ampliaron permisos de otros roles.

Recursos Humanos sigue sin poder crear cuentas, cambiar roles/permisos, validar asistencia, modificar producción/precios/bodega, iniciar/cerrar planillas o consultar auditoría administrativa global.

## Archivos creados o modificados

### Creados

- `pagina/asignaciones.py`
- `pagina/migrations/0026_asignaciones_estructuradas.py`
- `pagina/migrations/0027_alter_historialasignacion_options.py`
- `pagina/templates/pagina/recursos_humanos_asignaciones.html`
- `pagina/templates/pagina/recursos_humanos_asignacion_form.html`
- `pagina/templates/pagina/recursos_humanos_asignaciones_historial.html`
- `pagina/static/cartelera/css/recursos-humanos-asignaciones.css`
- `pagina/tests_recursos_humanos_asignaciones.py`

### Modificados

- `pagina/models.py`
- `pagina/roles.py`
- `pagina/urls.py`
- `pagina/templates/pagina/recursos_humanos.html`

## Pruebas ejecutadas

| Suite | Resultado |
|---|---:|
| `manage.py check` | Aprobada |
| `makemigrations --check --dry-run` en SQLite | Sin cambios pendientes |
| Pruebas propias de Fase 3 | **26/26** |
| Fase 1 Recursos Humanos | **15/15** |
| Fase 2 Recursos Humanos | **23/23** |
| Regresión offline, Planillera/Cosechas, capachos y roles laborales | **56/56** |
| Pruebas focalizadas de auditoría | **7/7** |

Las pruebas de rollback generan deliberadamente un error sanitizado en los logs; no se expone el detalle sensible y la transacción se revierte correctamente.

## Limitaciones

- MongoDB Atlas continúa bloqueado por resolución DNS/SRV en este entorno. Las pruebas se ejecutaron en SQLite aislado; no se sustituye Atlas de producción.
- No se ejecutó Playwright porque no había una página del navegador compartida.
- No se corrigieron las 50 pruebas históricas ni se modificaron funcionalidades fuera de Fase 3.
- La existencia de registros offline pendientes solo en otro dispositivo no puede comprobarse desde el servidor. Por eso no se inventan bloqueos ni asignaciones; sí se bloquean jornadas abiertas visibles en la base.

## Prueba manual

1. Iniciar el entorno de pruebas y autenticar una cuenta Recursos Humanos.
2. Abrir `/recursos-humanos/` y seleccionar **Asignaciones**.
3. Crear un huerto y comprobar que repetir su código es rechazado.
4. Crear una cuadrilla con huerto y responsable autorizado.
5. Asignar una planillera activa a un huerto y comprobar su ficha.
6. Filtrar trabajadores y seleccionar varios; revisar el resumen antes de confirmar.
7. Asignar huerto/cuadrilla/planillera con motivo y revisar el historial.
8. Intentar asignar un responsable inactivo o una cuadrilla de otro huerto.
9. Asociar temporalmente un trabajador a una jornada abierta e intentar reasignarlo: debe rechazarse.
10. Confirmar que QR, producción, capachos, kilos, bines, asistencia e historial del trabajador permanecen intactos.

## Cierre

La Fase 3 queda finalizada exclusivamente dentro del módulo de Asignaciones. La Fase 4 requiere autorización explícita.
