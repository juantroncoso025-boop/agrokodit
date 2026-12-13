# AgroKODIT — Informe de auditoría del Administrador

**Alcance:** Etapa 4, Fase 1. Auditoría y planificación exclusivamente. No se modificó código funcional ni se inició la Fase 2.

## Referencia

Se toma como referencia la información entregada para Etapa 3: 507 pruebas, 456 aprobadas, 51 fallos y 0 errores; RR. HH. e integraciones 213/213; Bodega 5/5; Jefe e integración 67/67; Etapa 2 7/7 y Etapa 3 10/10. El inventario de fallos utilizado es [`INVENTARIO_FALLOS_REESTRUCTURACION.txt`](./INVENTARIO_FALLOS_REESTRUCTURACION.txt).

## Conclusión ejecutiva

El Administrador es **parcial**. Existe una base reutilizable, pero no un módulo administrativo completo de los 13 dominios solicitados. La administración actual se divide entre Django Admin, rutas operativas y funciones heredadas. No se debe confundir el rol AgroKODIT `Administrador` con `is_superuser` de Django.

## Auditoría por módulo

| Módulo | Estado | Evidencia actual | Faltantes y cambios necesarios |
|---|---|---|---|
| Usuarios y permisos | Parcial | `pagina/admin.py`, `roles.py`, `forms.py`; creación/edición de usuarios, acciones de rol, grupos y login administrativo | Flujo administrativo propio, revisión de privilegios directos, activación controlada, pruebas de elevación y trazabilidad completa |
| Trabajadores | Parcial | `Trabajador`, `HistorialTrabajador`; CRUD genérico y módulos RR. HH. | Administración completa separada de RR. HH., restricciones de documentos y operación de eliminación protegida |
| Asistencia y validación | Parcial | `Asistencia`, `HistorialAsistencia`, `operaciones.validar_asistencia`, módulos RR. HH. y QR | Validación administrativa explícita, alcance, jornadas nocturnas/descansos y pruebas de historial cerrado |
| Cosechas | Parcial | `Cosecha`, `EntregaCapacho`, `planillero_cosechas.py`, QR y producción | Consola administrativa y separación inequívoca entre consulta, registro operativo y corrección autorizada |
| Producción | Parcial | Producción Planillera, `Cosecha`, reportes y servicios QR | Indicadores administrativos reales, correcciones auditadas y control de planillas cerradas |
| Planillas | Parcial | `Planilla`, `planillas.py`, `planillero_cosechas.py`; inicio/cierre y asistencia | Gestión administrativa explícita, reapertura controlada si se autoriza y pruebas de invariantes |
| Bodega e inventario | Parcial | `RecepcionBodega`, `bodega.py`, `recepciones.py`; recepción básica y recepción vinculada a cosecha | No existen modelos/flujo completo de bodegas, productos, materiales, herramientas, insumos, despachos, existencias, movimientos o ajustes |
| Huertos y cuadrillas | Parcial | `Huerto`, `Cuadrilla`, `asignaciones.py`, `HistorialAsignacion` | Consola administrativa y reglas para cambios de responsable sin ampliar alcance histórico |
| Precios y tarifas | Parcial | `PrecioFruta`, `HistorialPrecioFruta`, `precios.py`; precisión Decimal e histórico | Administración de vigencias, auditoría, permisos y pruebas de impacto económico |
| Tareas e incidencias | Parcial | `TareaLaboral`, `IncidenciaLaboral`, historiales y gestión del Jefe | Transferencia administrativa de abiertos todavía inexistente; debe diseñarse sin borrar responsable ni evidencia |
| Reportes generales | Parcial | reportes RR. HH., Jefe, producción, ganancias y exportador CSV | Consola unificada, PDF/XLSX seguros, límites, auditoría de exportación y alcance administrativo |
| Auditoría e historial | Parcial | `AuditoriaAccion`, historiales por dominio y `auditoria.historial` | Filtros, exportación autorizada, retención/inmutabilidad verificable; Administrador no debe editar/eliminar |
| Configuración | Inexistente como módulo administrativo | Settings, variables y comandos existentes; no hay consola de configuración | Diseñar configuración explícita sin exponer secretos ni permitir mutaciones peligrosas |

## Bodega e inventario: hallazgos concretos

Implementado: recepción de bodega básica y recepción de producto vinculada a `Cosecha`, con `Decimal`, solicitud idempotente, transacción y auditoría obligatoria. La evidencia está en [`bodega.py`](./pagina/bodega.py), [`recepciones.py`](./pagina/recepciones.py) y [`models.py`](./pagina/models.py), principalmente `RecepcionBodega`.

No se encontró evidencia de modelos o servicios independientes para `Bodega`, `Producto`, `Material`, `Herramienta`, `Insumo`, `Despacho`, `Existencia`, `MovimientoInventario` o `AjusteInventario`. No se consideran implementados por existir únicamente términos en plantillas o informes.

## Redistribución de perfiles antiguos

- Encargado de cosecha: funciones operativas ya están principalmente en Planillera; administración general propuesta para Administrador.
- Encargado de asistencia: consulta/gestión laboral está en RR. HH.; validación administrativa futura para Administrador.
- Encargado de producción: registro operativo está en Planillera; supervisión está en Jefe; gestión transversal futura para Administrador.
- Encargado de bodega: la recepción existente debe permanecer reutilizable; gestión general futura para Administrador.
- Supervisor y Supervisor de campo: supervisión formal se conserva en Jefe de cuadrilla; no convertir cuentas automáticamente.
- Operario agrícola: conservar cargo, trabajadores e historial; no usarlo como perfil de acceso administrativo.

## Seguridad

Fortalezas observadas: `obtener_rol()` resuelve rol único; los grupos múltiples resultan en `Sin rol`; `puede()` combina rol y permiso; `asignar_rol()` exige Administrador, elimina grupos de rol autorizados y audita; las operaciones sensibles usan `transaction.atomic` y auditoría obligatoria.

Riesgos pendientes: el formulario de usuario de Django y los permisos directos requieren pruebas específicas de no elevación; las rutas heredadas siguen presentes por compatibilidad; `is_staff`/`is_superuser` necesitan política administrativa separada; la administración de documentos, QR, validación, registros históricos y configuración debe quedar explícitamente fuera de eliminación o modificación histórica. El acceso directo a URL debe probarse para los 13 módulos.

## Transferencia futura de tareas e incidencias

No implementada. La propuesta debe crear una operación administrativa idempotente y auditada que conserve responsable anterior, nuevo responsable, motivo, fecha efectiva, cuadrilla, asignaciones, estado e historial. Debe rechazar cuadrillas inactivas, responsables no autorizados y transferencias ambiguas; nunca sobrescribir el historial existente.

## Panel propuesto

El panel futuro debe agrupar los 13 módulos en: Identidad y permisos; Personas; Asistencia; Operación agrícola; Planillas; Bodega; Organización; Valores; Trabajo e incidencias; Reportes; Historial y auditoría; Configuración. Cada tarjeta debe mostrar solo indicadores derivados de consultas autorizadas. No se inventan indicadores: los disponibles actualmente son conteos de usuarios, trabajadores visibles, asistencias, cosechas, planillas, recepciones, kilos/cajas, tareas/incidencias y totales financieros cuando existen datos reales.

## Plan de fases

Las fases detalladas, dependencias, archivos, riesgos, pruebas y criterios de aprobación están en [`PLAN_DESARROLLO_ADMINISTRADOR.md`](./PLAN_DESARROLLO_ADMINISTRADOR.md). La siguiente acción requiere autorización explícita para la Fase 2.

## Limitaciones

No se ejecutaron cambios de código, migraciones, pruebas nuevas ni modificaciones de datos. La revisión de los 51 fallos es de riesgo y priorización, no una corrección. Atlas real, navegador real y QR físico permanecen fuera de esta auditoría.
