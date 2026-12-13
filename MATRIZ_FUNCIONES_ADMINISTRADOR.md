# Matriz de funciones del Administrador

## Actualización Fase 12

| Módulo | Estado posterior | Evidencia | Límite |
|---|---|---|---|
| Tareas/incidencias | Implementado con límites | `pagina/administrador_tareas_incidencias.py`, `/administrador/tareas-incidencias/` | Estados terminales inmutables; transferencia solo de registros abiertos |
| Transferencia de responsabilidad | Implementada | `TransferenciaResponsabilidad`, migración 0043, historial y auditoría | Jefe activo responsable formal; no reasigna trabajadores |
| Reportes | Implementado | Exportador CSV/XLSX/PDF | Filtros backend, máximo 5.000, privado/no-store y auditoría |

Estado: Fase 13 implementada con límites. Esta matriz no concede permisos; las vistas validan rol, permiso, filtros y auditoría.

| Módulo | Estado actual | Modelos | Vistas/servicios/rutas | Permiso efectivo observado | Reutilización | Riesgo principal |
|---|---|---|---|---|---|---|
| Usuarios y permisos | Parcial | `User`, `Group` | `admin.py`, `roles.py`, `/admin/`, `/administrador/` | Administrador mediante `SoloAdministradorMixin`; `auth.*` en matriz | `asignar_rol`, auditoría | Grupos múltiples, permisos directos, staff/superuser |
| Trabajadores | Parcial | `Trabajador`, `HistorialTrabajador` | `operaciones.py`, RR. HH., `/gestion/trabajadores/` | CRUD general en rol, alcance a revisar | `trabajadores_visibles`, historiales | RUT, eliminación y datos privados |
| Asistencia | Parcial | `Asistencia`, `HistorialAsistencia` | `operaciones.py`, `recursos_humanos_asistencia.py`, QR | `view/add/change`, validación separada | `registros_visibles`, auditoría | Modificar histórico o validar fuera de alcance |
| Cosechas/producción | Parcial | `Cosecha`, `EntregaCapacho`, `VariedadManzana` | `produccion.py`, `planillero_cosechas.py`, `qr_cosechas.py` | Consulta/gestión según permiso; administración futura | `guardar_produccion`, QR | Duplicación Cosecha/EntregaCapacho |
| Planillas | Parcial | `Planilla` | `planillas.py`, `planillero_cosechas.py` | CRUD genérico autorizado; flujo operativo restringido | inicio/cierre, bloqueo | Planilla cerrada y offline |
| Bodega e inventario | Implementada/parcial | `RecepcionBodega` y modelos de inventario Fase 9 | `administrador_bodega.py`, `inventario.py`, `/administrador/bodega/` | Administrador con `gestionar_bodega`; otros perfiles sin acceso nuevo | recepción existente, auditoría, transacciones | Concurrencia Atlas y flujos visuales restantes |
| Huertos/cuadrillas | Parcial | `Huerto`, `Cuadrilla`, `HistorialAsignacion` | `asignaciones.py`, `/recursos-humanos/asignaciones/` | `gestionar_asignaciones` actual en Administrador/RR. HH. | `aplicar_asignacion` | Pérdida de evidencia histórica |
| Precios/tarifas | Completo con límites | `PrecioFruta`, `HistorialPrecioFruta`, `PrecioFrutaVigencia`, `TarifaProduccion` | `precios.py`, `administrador_precios_tarifas.py`, `/administrador/precios-tarifas/` | Administrador activo; Gerencia y perfiles operativos sin escritura | `guardar_precio`, vigencias atómicas, auditoría | Tarifas nuevas no conectadas a producción/offline |
| Tareas/incidencias | Implementado con límites | `TareaLaboral`, `IncidenciaLaboral`, `TransferenciaResponsabilidad` | `jefe.py`, `administrador_tareas_incidencias.py` | Gestión del Administrador y Jefe en alcance | historiales y transferencias auditadas | Concurrencia Atlas pendiente |
| Reportes | Implementado con límites | modelos autorizados y `AuditoriaAccion` | `administrador_reportes_generales.py`, `/administrador/reportes/` | `consultar_reportes_generales`, Administrador activo | `exportar_tabla` y CSV seguro | 13 reportes, 50 por página, máximo 5.000, sin Gerencia |
| Auditoría/historial | Parcial | `AuditoriaAccion` y historiales | `auditoria.py`, módulos históricos, `/auditoria/` | Consulta Administrador | `registrar_accion_segura` | Edición/eliminación, fuga global |
| Configuración | Inexistente | settings/variables, sin modelo administrativo | `config/*.py`, comandos | No existe permiso de configuración de negocio | No aplica | Secretos y cambios no auditados |

## Capacidades separadas a diseñar

Para cada módulo, la futura matriz deberá separar **consultar, crear, editar, validar, exportar y eliminar**. La administración no debe inferirse de `is_staff`, cargo laboral, grupo antiguo o URL. Historiales y auditoría serán solo lectura; eliminación debe ser inexistente o explícitamente denegada.

## Funciones antiguas

Encargados de cosecha/producción/asistencia/bodega y Supervisor están parcialmente cubiertos por Planillera, RR. HH., Jefe y servicios existentes. Solo la coordinación transversal, usuarios, configuración autorizada, bodega futura, reportes generales y transferencia administrativa deben planificarse para Administrador. No se debe duplicar ningún flujo QR, offline, producción o asistencia automática.

## Fase 9 — Bodega e inventario

La recepción existente se conserva. Las existencias solo se crean por movimientos confirmados; las recepciones anteriores permanecen sin stock atribuido. Despachos, transferencias, ajustes y préstamos tienen modelos/servicios auditables; las pantallas completas de despachos y préstamos quedan parciales. Configuración y Gerencia continúan futuras. No se recupera el perfil Encargado de bodega.

## Fase 8 — Gestión de planillas

| Función | Estado | Ruta | Permiso/límite |
|---|---|---|---|
| Consulta, filtros e indicadores | Implementada | `/administrador/planillas/` | Administrador activo, `view_planilla`, 50 por página |
| Detalle e inconsistencias | Implementada | `/administrador/planillas/<id>/` | Solo evidencia persistida; no crea estados nuevos |
| Reportes | Implementada | `/administrador/planillas/reporte/` | CSV/XLSX/PDF, máximo 5.000, auditados y privados |
| Cierre administrativo | Bloqueado | POST `/administrador/planillas/<id>/cierre/` | No se acredita IndexedDB desconectado; no suplanta a Planillera |
| Escritura de cerradas | Bloqueada | Todas las rutas nuevas | Sin reapertura, eliminación ni corrección |
| Bodega relacionada | Consulta | Detalle | Solo `RecepcionBodega` con relación real; sin inventario |
## Actualización Fase 3 — Usuarios y permisos

| Función | Estado | Ruta | Regla |
|---|---|---|---|
| Listado, búsqueda, filtros y paginación | Completa | `/administrador/usuarios/` | Administrador activo; 50 por página |
| Alta de cuenta ordinaria | Completa | `/administrador/usuarios/crear/` | Cosechero, Planillero, RR. HH., Jefe o Gerencia |
| Edición de datos | Completa | `/administrador/usuarios/<id>/editar/` | Sin grupos, permisos, `staff` ni `superuser` |
| Cambio de perfil | Completa | `/administrador/usuarios/<id>/perfil/` | Único perfil, motivo y auditoría |
| Activación/desactivación | Completa | `/administrador/usuarios/<id>/estado/` | No propia, técnica, superusuario ni Administrador ordinario |
| Restablecimiento de contraseña | Completa | `/administrador/usuarios/<id>/password/` | `SetPasswordForm`; contraseña nunca auditada |
| Historial administrativo | Consulta | Detalle de cuenta | `AuditoriaAccion`, append-only |
| Eliminación permanente | Denegada | Consola y Django Admin | No existe operación de eliminación |
## Actualización Fase 4 — Gestión de trabajadores

| Función | Estado | Ruta | Observación |
|---|---|---|---|
| Listado, filtros e indicadores | Implementada | `/administrador/trabajadores/` | 50 por página; cargo separado de perfil |
| Registro y edición de ficha | Implementada | `/crear/`, `/editar/` | Reutiliza `TrabajadorForm` y servicios RR. HH. |
| Consulta individual | Implementada | `/<id>/` | Enlaces a módulos existentes, sin duplicar historiales |
| Estado laboral | Implementada | `/<id>/estado/` | Motivo, confirmación y bloqueo de planilla abierta |
| Cuenta/perfil vinculado | Consulta | Ficha | No eleva permisos ni crea cuenta automática |
| Contratos/documentación/jornadas | Consulta/enlaces | Ficha | Servicios RR. HH. existentes; almacenamiento privado |
| QR administrativo | Implementada con restricción | `/<id>/qr/` | Renovación/revocación excepcional con motivo y versionado |
| Asignaciones | Pendiente de desarrollo completo | RR. HH. existente | Fase 10; no se duplicó el flujo |
| Eliminación permanente | No modificada en compatibilidad histórica | Ruta antigua protegida | La consola nueva no ofrece eliminación |
## Fase 9.1 — Bodega e inventario

| Función | Estado | Ruta | Evidencia |
|---|---|---|---|
| Despachos | Implementada | `/administrador/bodega/despachos/` | Borrador, detalle, confirmación, cancelación, stock y auditoría |
| Préstamos/devoluciones | Implementada | `/administrador/bodega/prestamos/` | Movimientos vinculados, parcial/completa, deterioro bloqueado |
| Transferencias | Implementada | `/administrador/bodega/transferencias/` | Salida/entrada atómicas |
| Ajustes | Implementada | `/administrador/bodega/ajustes/` | Compensatorios, Decimal, motivo y auditoría |
| Alertas | Implementada | `/administrador/bodega/alertas/` | Stock, lotes y préstamos; vencimiento configurable |
| Historial/reportes | Implementada | `/administrador/bodega/historial/` y `/administrador/bodega/reportes/operaciones/` | Solo lectura, privado, auditado |

## Estado tras Fase 5 — Asistencia y validación

| Función | Estado | Ruta | Permiso y alcance |
|---|---|---|---|
| Consulta diaria, semanal, mensual e intervalo | Implementada | `/administrador/asistencia/` | `view_asistencia`; alcance administrativo |
| Registro manual | Implementada | `/administrador/asistencia/registrar/` | `add_asistencia`, motivo y auditoría |
| Corrección | Implementada | `/administrador/asistencia/<id>/corregir/` | `change_asistencia`; invalida validación y conserva origen |
| Validación individual y múltiple | Implementada | rutas `/administrador/asistencia/.../validar/` | `validar_asistencia`, confirmación, transacción y auditoría |
| Calendario e historial | Implementada, solo lectura | rutas de calendario/historial | Sin edición ni eliminación |
| Reportes PDF/XLSX/CSV | Implementada | `/administrador/asistencia/reporte/` | Filtros, límite 5.000, auditoría y `no-store` |
| Asistencia automática | Conservada | Servicios existentes | No participa en esta consola |
### Fase 7 — Gestión y análisis de producción

| Función | Estado | Ruta | Fuente y límites |
|---|---|---|---|
| Producción diaria/semanal/mensual/intervalo | Implementada | `/administrador/produccion/` | Cosecha y filtros backend; máximo 366 días |
| Indicadores de capachos, kilos y bines | Implementada | `/administrador/produccion/` | EntregaCapacho separado de Cosecha; Decimal |
| Rendimiento individual | Implementada | `/administrador/produccion/trabajador/<id>/` | Solo trabajador autorizado; sin ficha editable |
| Productividad por hora | Parcial | Panel e individual | Solo asistencia real con entrada/salida; N/D si falta evidencia |
| Reportes PDF/XLSX/CSV | Implementada | `/administrador/produccion/reporte/` | Privados, auditados, no-store, máximo 5.000 |
| Registro administrativo de capachos | Bloqueada | Sin ruta de escritura | Protege asistencia automática y flujo offline |
| Comparativas y atribución histórica | Parcial | Panel | Períodos equivalentes; no inventa asignaciones ausentes |
# Fase 10 — Huertos y cuadrillas (implementado)

| Función | Estado | Evidencia |
|---|---|---|
| Panel y consulta | Completo | `pagina/administrador_huertos_cuadrillas.py` |
| CRUD no destructivo de huertos/cuadrillas | Completo | Formularios y transacciones |
| Asignación individual | Completo | `aplicar_asignacion()` + historial |
| Indicadores e inconsistencias | Completo | Consultas autorizadas |
| Producción por estructura | Parcial | Solo evidencia textual/FK existente |
| Transferencia de tareas/incidencias | Pendiente | Fase 12 |
| Cuarteles como modelo | Inexistente | El modelo actual usa texto en Planilla |

### Fase 10.1 — ampliacion estructural

| Funcion | Estado | Evidencia |
|---|---|---|
| Asignaciones multiples/reasignaciones | Completo | `pagina/administrador_huertos_cuadrillas.py`, transaccion e HistorialAsignacion |
| Gestion de Planilleras | Completo con observaciones | Vinculos explicitos, padron vigente y auditoria |
| Responsables efectivos | Completo | Jefe activo y rol efectivo; anterior/nuevo auditados |
| Inconsistencias | Completo | Relaciones inactivas o discordantes |
| Transferencia de tareas/incidencias | Pendiente | No implementada por alcance |
| Integridad Atlas | Bloqueada | Requiere acreditacion explicita |

## Fase 14 - auditoria, historial y configuracion

| Funcion | Estado | Evidencia |
|---|---|---|
| Auditoria general | Completo con limites | `/administrador/auditoria/`, `AuditoriaAccion`, permiso especifico, filtros y maximo 5.000 |
| Historial centralizado | Completo con observaciones | `/administrador/historial/`, proyeccion de fuentes historicas originales, solo lectura |
| Exportacion de auditoria/historial | Completo | PDF/XLSX/CSV, formula-safe, private/no-store y auditoria previa |
| Configuracion informativa | Completo | `/administrador/configuracion/`, valores verificables y secretos excluidos |
| Configuracion editable no critica | Bloqueado | No existe almacenamiento seguro con validacion, auditoria y rollback; permanece consulta |
