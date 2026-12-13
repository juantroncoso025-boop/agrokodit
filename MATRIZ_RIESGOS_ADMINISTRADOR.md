# Matriz de riesgos del Administrador

## Actualización Fase 12

| Riesgo | Estado | Control |
|---|---|---|
| ADM-11 transferencia destructiva | Mitigado en SQLite | Registro anterior/nuevo, motivo, fecha, estado, asignaciones, historial, auditoría y `transaction.atomic` |
| ADM-14 exportación excesiva | Mitigado en módulo | Máximo 5.000 filas, filtros backend, exportador seguro y no-store |
| ADM-03 rutas antiguas | Observación | Rutas Jefe conservan alcance propio; navegador/Atlas pendientes |
| Concurrencia real | Pendiente | `select_for_update` probado en SQLite; Atlas requiere prueba separada |

| ID | Riesgo | Evidencia | Impacto | Probabilidad | Mitigación requerida | Prioridad |
|---|---|---|---|---|---|---|
| ADM-01 | Elevación por permisos directos o grupos múltiples | `obtener_rol`, `puede`, Django Admin | Acceso administrativo indebido | Media | Pruebas de matriz efectiva y rechazo de rol ambiguo | Crítica |
| ADM-02 | Confusión entre Administrador AgroKODIT y superusuario Django | `obtener_rol` trata superusuario como Administrador | Privilegios técnicos excesivos | Alta | Política separada, auditoría y pruebas de `is_staff`/`is_superuser` | Crítica |
| ADM-03 | Bypass por rutas antiguas | Rutas de perfiles antiguos permanecen | Acceso fuera de matriz | Media | Pruebas URL directa y compatibilidad sin elevación | Alta |
| ADM-04 | Modificación de historiales o auditoría | Auditoría tiene consulta, pero la política futura debe ser explícita | Pérdida de evidencia | Media | Modelo/vistas de solo lectura y pruebas de POST/DELETE | Crítica |
| ADM-05 | Documentos privados expuestos | almacenamiento privado y descargas por módulos | Fuga laboral/médica | Media | Alcance por trabajador, respuestas privadas y no-store | Crítica |
| ADM-06 | Regeneración/revocación QR indebida | `qr_views.cambiar_qr` y QR permanente | Ruptura de identidad/asistencia | Media | Separar gestión QR futura y conservar QR permanente | Alta |
| ADM-07 | Validación de asistencia fuera de alcance | `operaciones.validar_asistencia` | Alteración de asistencia | Media | Permiso dedicado, jornada/evidencia y auditoría | Alta |
| ADM-08 | Alteración de planillas cerradas | flujos de cierre y corrección | Producción inconsistente | Media | bloqueo transaccional y pruebas de cierre | Alta |
| ADM-09 | Duplicación Cosecha/EntregaCapacho | modelos y flujos separados | Totales inflados | Media | fuente única por indicador e idempotencia | Alta |
| ADM-10 | Inventario supuesto sin modelo | Solo `RecepcionBodega` está implementado | Pérdida de stock | Alta | no presentar módulos inexistentes; diseñar dominio antes | Alta |
| ADM-11 | Transferencia destructiva de tareas/incidencias | no existe transferencia | Pérdida de responsable/historial | Media | evento inmutable con anterior/nuevo/motivo/fecha | Alta |
| ADM-12 | Precios históricos modificables | PrecioFruta, snapshots de Cosecha y vigencias | Revalorización incorrecta | Media | Decimal, vigencias sin solapamiento, historial append-only | Mitigado en SQLite; Atlas pendiente |
| ADM-13 | Offline y sincronización | `OperacionOffline`, service worker y sincronización | Precio de sincronización incorrecto | Media | No se modifica guardar_offline ni protocolo; tarifas nuevas bloqueadas | Mitigado por no intervención; Atlas pendiente |
| ADM-14 | Exportaciones administrativas excesivas | `administrador_reportes_generales.py`, exportadores comunes | Fuga de datos o fórmulas | Media | Permiso específico, filtros backend, máximo 5.000, CSV/XLSX seguro, no-store y auditoría previa a entrega | Mitigado en SQLite |
| ADM-15 | Configuración/secretos expuestos | `config/settings*.py`, variables | Compromiso del sistema | Media | no exponer secretos en panel ni localStorage | Crítica |
| ADM-16 | Fallos históricos no clasificados | 51 IDs en inventario | Regresión no detectada | Alta | clasificar por causa antes de implementar módulos | Alta |

## Priorización de los 51 fallos

Estado Fase 13: los 51 identificadores de la suite final coinciden con el inventario histórico; ninguno se declara corregido por esta fase. Atlas, navegador y concurrencia real permanecen pendientes.

Priorizar primero los identificadores del inventario relacionados con permisos, aislamiento, QR, planillas cerradas, producción, precios históricos y offline. Las pruebas de roles antiguos y expectativas de nomenclatura deben separarse de posibles regresiones funcionales. Ninguno se corrige durante esta Fase 1.

## Criterio de riesgo aceptable

No iniciar desarrollo administrativo mientras ADM-01, ADM-02, ADM-04, ADM-05, ADM-08, ADM-09 y ADM-10 no tengan pruebas y diseño aprobados. Una cifra de pruebas verde no sustituye evidencia de autorización por objeto.

## Estado Fase 9

| Riesgo | Estado | Evidencia |
|---|---|---|
| ADM-01/03 permisos y rutas | Mitigado en módulo nuevo | Administrador activo, permiso backend y URL propia |
| ADM-08 planillas cerradas | Conservado | Inventario no modifica producción ni planillas |
| ADM-09 duplicación | Mitigado | Recepción idempotente y movimientos únicos |
| ADM-10 stock ficticio | Mitigado | No se migran recepciones históricas; saldo inicial explícito |
| ADM-13 offline/asistencia | Conservado | No se modifican protocolo ni servicios protegidos |
| ADM-14 exportaciones | Mitigado | Límite, no-store, CSV seguro y auditoría obligatoria |
| Concurrencia Atlas | Pendiente | SQLite no equivale a MongoDB; se documenta limitación |

## Estado Fase 8

| Riesgo | Estado | Evidencia |
|---|---|---|
| ADM-08 planillas cerradas | Mitigado en consulta | El módulo nuevo no escribe ni reabre; el servicio operativo conserva sus revalidaciones |
| ADM-09 duplicación productiva | Mitigado | `EntregaCapacho` y `Cosecha` permanecen como fuentes separadas |
| ADM-13 offline | Mitigación conservadora | No se modifica el protocolo; el cierre administrativo queda bloqueado |
| ADM-14 exportaciones | Mitigado | Límite, `no-store`, CSV seguro y auditoría obligatoria |
| Concurrencia de cierre | Pendiente/bloqueado | SQLite no prueba producción y no se habilita una operación insegura |
## Estado tras Fase 3

- ADM-01: mitigación parcial mediante rol único, formularios sin grupos/permisos directos y rechazo de cuentas ambiguas.
- ADM-02: mitigación parcial; la consola no administra superusuarios ni expone `is_staff`/`is_superuser`.
- ADM-03: pendiente de auditoría global de rutas antiguas.
- ADM-04: mitigación implementada en consola; historial y auditoría solo lectura, eliminación denegada.
- ADM-05: mitigación implementada en consola; no incluye documentos ni secretos.
- ADM-08 y ADM-09: no modificados; planillas cerradas y fuentes de producción permanecen en servicios existentes.
- ADM-10: no modificado; no se crea inventario ficticio.
- ADM-15: mitigación implementada; no se muestran secretos ni se persisten datos en navegador.

La creación de Administrador, la modificación de cuentas técnicas y la política técnica de superusuarios quedan bloqueadas para el flujo ordinario.
## Estado tras Fase 4

- ADM-03: mitigación parcial; la consola nueva tiene autorización propia y la ruta histórica se conserva por compatibilidad.
- ADM-04: historiales laborales y auditoría se consultan sin edición/eliminación desde la consola.
- ADM-05: documentación se reutiliza desde RR. HH. con almacenamiento privado y no-store; la ficha no expone archivos directamente.
- ADM-06: nueva gestión QR exige POST, CSRF, confirmación, motivo, bloqueo transaccional, UUID nuevo e historial. No se regenera al editar.
- Planillas abiertas bloquean desactivación laboral; cuenta de acceso y estado laboral se mantienen separados.
- La suite general conserva los 51 fallos históricos; no se corrigieron indiscriminadamente.
## Estado tras Fase 5

- ADM-03: consola con rol/permiso propio; rutas históricas sin ampliación.
- ADM-04: `HistorialAsistencia` y `AuditoriaAccion` dentro de transacciones; solo lectura.
- ADM-07: validación exclusiva por `pagina.validar_asistencia`, con consistencia, motivo y confirmación.
- ADM-08: la consola no modifica planillas cerradas ni producción.
- ADM-09: los reportes de Fase 5 consultan solo `Asistencia`.
- ADM-13: no se modificaron `guardar_offline()` ni sincronización.
- ADM-14: exportaciones limitadas, filtradas, privadas, seguras contra fórmulas y auditadas.
- Pendiente: la ruta histórica de eliminación de trabajadores conserva compatibilidad previa; la consola nueva no ofrece eliminación.
### Estado Fase 9.1

| Riesgo | Estado | Evidencia |
|---|---|---|
| ADM-10 inventario ficticio/duplicado | Mitigado en SQLite | No se convierten recepciones históricas; movimientos Decimal e idempotentes |
| Despacho parcial o repetido | Mitigado | Agrupación de líneas, bloqueo de saldo y despacho confirmado inmutable |
| Devolución deteriorada | Mitigado | Requiere revisión; no reincorpora automáticamente |
| Concurrencia Atlas | Pendiente/bloqueante para producción | No se conectó Atlas; requiere entorno aislado compatible |
| Rutas antiguas de recepción | Observación | Se conserva compatibilidad; debe validarse integración en backend objetivo |

### Estado Fase 7

| Riesgo | Estado | Evidencia/mitigación |
|---|---|---|
| ADM-03 autorización por URL | Mitigado en módulo | Rol, usuario activo y permiso backend |
| ADM-04 historial mutable | Mitigado | HistorialCosecha solo lectura |
| ADM-08 planilla cerrada | Mitigado | El análisis no escribe ni reabre |
| ADM-09 duplicación productiva | Mitigado | Fuentes separadas y consultas sin relaciones multiplicadoras |
| ADM-12 fórmula productiva | Mitigado | Decimal y denominadores documentados |
| ADM-13 offline/asistencia | Mitigado | No se llaman guardar_produccion ni guardar_offline |
| ADM-14 exportación | Mitigado | Límite, no-store, fórmula segura y auditoría obligatoria |
| ADM-16 fallos históricos | Observación | 18 QR/roles antiguos siguen en inventario; no se corrigieron sin causa confirmada |
# Fase 10 — riesgos y controles

| Riesgo | Control | Estado |
|---|---|---|
| Desactivación con operación activa | Consulta de trabajadores, cuadrillas y planillas antes de guardar | Resuelto |
| Responsable inválido | Rol efectivo Jefe de cuadrilla y cuenta activa | Resuelto |
| Asignación sin evidencia | Reutilización de aplicar_asignacion e HistorialAsignacion | Resuelto |
| Duplicación de producción | Cosecha y EntregaCapacho se agregan por separado | Resuelto |
| Auditoría fallida | Transacción atómica obligatoria | Resuelto |
| Transferencia de tareas/incidencias | No se ofrece en esta fase | Pendiente/Fase 12 |

### Estado Fase 10.1

| Riesgo | Estado | Control |
|---|---|---|
| Padron Planillera ampliado indebidamente | Mitigado | Cuenta activa y retiro limpia relaciones vigentes |
| Responsable anterior conserva acceso | Mitigado | Responsable efectivo actual y auditoria anterior/nuevo |
| Operacion multiple parcialmente aplicada | Mitigado | transaction.atomic y referencia comun |
| Inventario sin integridad Atlas | Bloqueado | Flag de acreditacion falso por defecto |
| Eliminacion laboral permanente | Mitigado | Ruta administrativa bloqueada |

## Fase 14

| Riesgo | Estado | Control |
|---|---|---|
| Auditoria expone secretos | Mitigado | Lista cerrada y sanitizacion recursiva de JSON |
| Exportacion recursiva de auditoria | Mitigado | Instantanea previa y evento de exportacion fuera del conjunto exportado |
| Configuracion afirma Atlas sin evidencia | Mitigado | Indicador No verificado por defecto |
| Configuracion modifica reglas protegidas | Mitigado | Modulo GET de consulta; no hay POST ni editor arbitrario |
| Historial duplicado o editable | Mitigado con observaciones | Proyeccion read-only con IDs de fuente; validar cobertura Atlas pendiente |
