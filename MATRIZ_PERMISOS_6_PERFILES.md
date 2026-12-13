# Matriz definitiva de permisos — seis perfiles

## Fase 12 — permisos efectivos de tareas e incidencias

| Operación | Cosechero | Planillera | Recursos Humanos | Jefe de cuadrilla | Administrador | Gerencia |
|---|---|---|---|---|---|---|
| Consultar tareas/incidencias | Sin acceso | Sin acceso | Consulta autorizada | Gestión dentro de cuadrillas propias | Gestionar y consultar general | Consulta autorizada |
| Crear/editar tareas e incidencias | Sin acceso | Sin acceso | Sin acceso nuevo | En alcance formal | Sí, auditado | Sin acceso |
| Transferir responsable | Sin acceso | Sin acceso | Sin acceso | Sin acceso | Solo abiertos, Jefe activo y cuadrilla formal | Sin acceso |
| Exportar | Sin acceso | Sin acceso nuevo | Reportes RR. HH. | Según alcance | CSV/XLSX/PDF privado y auditado | Consulta autorizada |
| Historial/auditoría | Solo lectura | Solo lectura | Solo lectura | Solo lectura | Solo lectura | Solo lectura |

Esto no habilita capachos administrativos, asistencia automática, producción, QR, precios, planillas, inventario ni offline. Gerencia continúa en consulta; Administrador no modifica historiales ni auditoría.

Esta es la matriz efectiva de la Etapa 3. No concede permisos por sí misma: la fuente ejecutable es [`pagina/roles.py`](./pagina/roles.py), y cada vista valida usuario activo, rol único, permiso efectivo y alcance de datos. El cargo laboral nunca sustituye al perfil de acceso.

`Gestionar` se desglosa en crear/editar; `Validar`, `Eliminar` y `Exportar` son capacidades separadas. Los historiales permanentes y la auditoría no se editan ni eliminan.

| Funcionalidad | Cosechero | Planillera | Recursos Humanos | Jefe de cuadrilla | Administrador | Gerencia |
|---|---|---|---|---|---|---|
| Asistencia propia | Consultar; sin crear/editar | Consultar; flujo automático protegido | Consultar autorizada | Consultar propia | Gestionar general | Consultar agregada autorizada |
| Asistencia de trabajadores | Sin acceso ajeno | Consultar y registrar por flujo de producción autorizado; sin validar | Gestionar registros autorizados; sin validar | Consultar cuadrillas autorizadas; sin modificar/validar | Gestionar y validar general | Consultar autorizada |
| QR permanente | Consultar propio | Usar QR de trabajadores autorizados; no renovar/revocar | Consultar según alcance; no renovar/revocar | Consultar sólo alcance autorizado | Gestionar | Consultar sin exponer QR ajenos |
| Capachos, kilos y bines | Sin crear/editar | Crear/editar en planillas propias y padrón autorizado | Consultar autorizadamente | Consultar atribuible | Gestionar general | Consultar autorizadamente |
| Cosechas | Consultar propias; sin crear/editar | Crear/editar propias, abiertas y autorizadas | Sin crear/editar; consulta autorizada | Consultar; sin modificar | Gestionar general | Consultar/exportar autorizada |
| Planillas de producción | Sin acceso ajeno | Crear/editar propias abiertas; iniciar/cerrar por flujo existente | Sin crear/editar producción; consultar jornadas laborales | Consultar alcance acreditado; sin abrir/modificar/cerrar | Consultar general; cierre administrativo bloqueado por offline no acreditable | Consulta futura autorizada |
| Jornadas laborales | Sin acceso ajeno | Consulta operativa | Gestionar jornadas laborales RR. HH. | Consultar evidencia | Consultar autorizadamente | Consultar |
| Trabajadores | Consultar ficha propia | Consultar padrón autorizado | Crear/editar/consultar | Consultar cuadrillas autorizadas | Gestionar general | Consultar no privada |
| Asignaciones | Sin acceso | Consultar alcance operativo | Gestionar asignaciones | Consultar evidencia histórica | Gestionar general | Consultar |
| Contratos y documentación | Sin acceso | Sin acceso | Gestionar privada | Sin acceso | Gestionar con límites | Sin acceso a documentación privada |
| Tareas laborales | Sin acceso | Sin acceso | Consultar autorizado | Crear/editar/actualizar estado dentro de cuadrilla propia | Gestionar general futura/Etapa 4 | Consultar |
| Incidencias y seguimientos | Sin acceso | Sin acceso | Consultar autorizado | Crear/editar/actualizar estado dentro de cuadrilla propia | Gestionar general futura/Etapa 4 | Consultar sin datos médicos |
| Bodega e inventario | Sin acceso | Sin acceso | Sin acceso | Sin acceso | Gestionar autorizada Fase 9; movimientos auditados | Consulta ejecutiva futura, sin escritura |
| Precios y tarifas | Sin acceso nuevo | Sin acceso administrativo | Sin acceso nuevo | Sin acceso económico nuevo | Gestionar vigencias y tarifas autorizadas; consultar/exportar historial | Consulta económica futura, sin escritura |
| Reportes | Consultar propios autorizados | Consultar/exportar operación autorizada | Gestionar/exportar RR. HH. | Consultar/exportar cuadrillas autorizadas | Consultar/exportar reportes generales mediante `consultar_reportes_generales` | Sin acceso efectivo en Fase 13 |
| Historial | Consultar propio; sin editar/eliminar | Consultar/exportar autorizado; sin editar/eliminar | Consultar/exportar laboral; sin editar/eliminar | Consultar/exportar cuadrillas autorizadas; sin editar/eliminar | Consultar/exportar autorizada; sin editar/eliminar (Etapa 4) | Consultar/exportar autorizada; sin editar/eliminar |
| Auditoría | Sin acceso global | Sin acceso global | Sin acceso global | Sin acceso global | Consultar auditoría autorizada; sin editar/eliminar (Etapa 4) | Consultar auditoría autorizada; sin editar/eliminar (futura) |
| Usuarios, grupos y configuración | Sin acceso | Sin acceso | Sin acceso | Sin acceso | Gestionar futura/Etapa 4 | Sin acceso |
| Exportaciones | Propias autorizadas | Operativas autorizadas | RR. HH. autorizadas | Cuadrillas autorizadas | PDF/XLSX/CSV filtrados, privados y auditados | Sin acceso efectivo en Fase 13 |

## Reglas no negociables

- Cosechero no registra asistencia propia, capachos, kilos, bines ni producción.
- Planillera no tiene Bodega, inventario, precios, tareas, incidencias, contratos, validación de asistencia ni usuarios/grupos.
- Recursos Humanos no valida asistencia, crea cuentas, administra grupos, gestiona producción, Bodega ni auditoría global.
- Jefe no modifica asistencia o producción, valida asistencia, reasigna trabajadores ni cierra planillas.
- Gerencia es consulta/exportación autorizada; no edita, valida, elimina, administra usuarios ni configura.
- Administrador conserva gestión general existente; el desarrollo completo de sus módulos corresponde a Etapa 4.
- Los grupos antiguos se conservan temporalmente. Grupos múltiples producen `Sin rol`; permisos directos no superan la matriz.

## Fase 8 — precisión de permisos de planillas

El Administrador solo tiene consulta general efectiva en esta fase. No recibe una excepción para planillas cerradas, no puede reabrirlas, eliminarlas ni desbloquear el registro administrativo de capachos. El cierre administrativo queda bloqueado hasta existir un procedimiento que coordine las operaciones offline de la Planillera. La consulta de QR no se amplía al Jefe ni a otros perfiles. Historiales y auditoría son solo lectura. Inventario, configuración, Gerencia ejecutiva y transferencia administrativa siguen siendo funciones futuras o bloqueadas.

En Fase 9, Bodega e inventario es gestionable únicamente por Administrador mediante `pagina.gestionar_bodega`. Recepciones, movimientos, existencias y auditoría se validan en backend. Gerencia mantiene consulta futura sin escritura y los otros cuatro perfiles no reciben permisos nuevos.
## Consola de usuarios y permisos — Fase 3

`/administrador/usuarios/` es una interfaz del perfil Administrador, no una nueva fuente de autorización. Usa `obtener_rol`, `puede`, `asignar_rol`, formularios explícitos y auditoría obligatoria. El Administrador ordinario puede gestionar cuentas ordinarias, pero no crear/asignar Administrador, superusuario, `is_staff`, grupos múltiples ni permisos directos. Gerencia y los cuatro perfiles desarrollados no acceden.

Las cuentas antiguas se muestran como compatibilidad y conflicto; no se convierten automáticamente. La ficha laboral no otorga permisos y solo se vincula cuando se selecciona una ficha libre cuyo RUT coincide exactamente.
## Gestión de trabajadores del Administrador — Fase 4

El Administrador puede consultar y gestionar fichas laborales mediante `/administrador/trabajadores/`, usando permisos y autorización backend. Puede registrar/editar datos de ficha, consultar cuenta, contratos, documentación e historiales autorizados y cambiar el estado laboral con motivo. El estado laboral no cambia automáticamente la cuenta de acceso, el perfil, QR, producción, asistencia, asignaciones, tareas o incidencias.

La renovación/revocación QR administrativa está separada y requiere confirmación, motivo y auditoría; editar una ficha, cambiar perfil, cambiar cuadrilla o desactivar laboralmente no regenera QR. RR. HH., Planillera, Cosechero y Jefe no reciben permisos nuevos. Historiales y auditoría siguen siendo solo lectura. Asignaciones completas, configuración y transferencia administrativa siguen pendientes.
### Fase 5 — Asistencia y validación

| Perfil | Consultar | Crear/corregir | Validar | Exportar | Historial/auditoría | Alcance |
|---|---|---|---|---|---|---|
| Cosechero | Propia | Sin acceso administrativo | Sin acceso | Sin acceso administrativo | Consulta propia | Propio |
| Planillero | Trabajadores autorizados | Flujo operativo existente | Sin acceso | Según flujo aprobado | Solo lectura | Asignados |
| Recursos Humanos | Gestión laboral | Registro/corrección laboral | Sin acceso | Reportes autorizados | Solo lectura | Visibles |
| Jefe de cuadrilla | Cuadrilla acreditada | Sin acceso | Sin acceso | Reportes de alcance | Solo lectura | Cuadrillas formales |
| Administrador | General | Manual/corrección con permisos | `pagina.validar_asistencia` | PDF/XLSX/CSV auditados | Solo lectura | General autorizado |
| Gerencia | Consulta autorizada | Sin acceso | Sin acceso | Exportación autorizada | Solo lectura | Ejecutivo autorizado |

La asistencia automática Cosechero/Planillero permanece en producción aprobada. No se concede validación a RR. HH., Jefe o Gerencia; QR personales ajenos, configuración y funciones futuras siguen bloqueados o diferenciados de los permisos efectivos actuales.
### Fase 6 — Cosechas del Administrador

| Operación | Administrador | Otros perfiles | Alcance efectivo |
|---|---|---|---|
| Consultar cosechas e indicadores | Consultar | Según matriz existente | Registros autorizados; 50 por página |
| Crear/corregir Cosecha | Gestionar con permiso, motivo, auditoría y planilla abierta | Sin ampliación | No reabre planillas; Decimal; conserva precio histórico |
| Registrar capachos | Sin operación administrativa en esta fase | Planillera por flujo QR/manual aprobado | Consulta únicamente para Administrador |
| Exportar cosechas | Exportar CSV/XLSX/PDF auditado y privado | Según matriz existente | Filtros aplicados; límite 5.000 |
| Historial | Consultar | Solo lectura según alcance | No editar ni eliminar |

Los permisos efectivos actuales se distinguen de funciones futuras de inventario, transferencia administrativa y Fase 7. No se conceden accesos nuevos a RR. HH., Planillera, Cosechero, Jefe ni Gerencia.
### Fase 9.1 — permisos efectivos de Bodega e inventario

| Perfil | Bodega e inventario | Escritura de movimientos | Exportación |
|---|---|---|---|
| Administrador | Consultar y gestionar | Sí, con rol, permiso, POST/CSRF, transacción y auditoría | Sí, privada y auditada |
| Cosechero | Sin acceso nuevo | Sin acceso | Sin acceso |
| Planillera | Sin acceso nuevo | Sin acceso | Sin acceso nuevo |
| Recursos Humanos | Sin acceso nuevo | Sin acceso | Sin acceso nuevo |
| Jefe de cuadrilla | Sin acceso nuevo | Sin acceso | Sin acceso nuevo |
| Gerencia | Futuro, solo consulta autorizada | Sin acceso efectivo | Futuro, sin acceso efectivo actual |

Los movimientos confirmados, auditoría e historiales no se editan ni eliminan. Encargado de bodega no se recupera como perfil.

### Fase 7 — Producción y análisis

| Perfil | Consulta producción | Análisis/exportación | Escritura |
|---|---|---|---|
| Administrador | General autorizada | General, auditada y privada | Solo flujos existentes de Fase 6; capachos administrativos bloqueados |
| Cosechero | Propia existente | Sin ampliación | Sin nuevas operaciones |
| Planillera | Operativa autorizada | Sin ampliación administrativa | Flujo QR/manual existente |
| Recursos Humanos | Sin nuevos permisos | Sin acceso nuevo | Sin producción |
| Jefe de cuadrilla | Producción atribuible a cuadrillas acreditadas | Según alcance existente | Sin modificación |
| Gerencia | Futura | Futura consulta ejecutiva | Sin acceso efectivo nuevo |

La productividad por hora solo utiliza horas reales acreditadas. Historial y auditoría siguen siendo de solo lectura. QR personales ajenos, tareas/incidencias, Bodega, configuración y Gerencia permanecen sin ampliación.
# Fase 10 — permisos efectivos

- **Administrador:** consulta y gestión de huertos, cuadrillas y asignaciones mediante `pagina.gestionar_asignaciones`; exportación autorizada. Sin borrado histórico.
- **Recursos Humanos:** conserva su módulo de asignaciones existente; esta ruta administrativa no amplía su acceso.
- **Jefe de cuadrilla, Planillera, Cosechero y Gerencia:** sin acceso de escritura o gestión a este módulo.
- Cargo laboral, grupos antiguos, grupos múltiples, permisos directos, `is_staff` y URL directa no elevan privilegios.
- La transferencia administrativa de tareas e incidencias no es un permiso efectivo de esta fase.

## Fase 10.1 — permisos efectivos estructurales

| Operacion | Administrador | Otros perfiles | Alcance |
|---|---|---|---|
| Asignacion multiple/reasignacion | Gestionar | Sin acceso nuevo | Trabajadores activos, huerto/cuadrilla validos, fecha, motivo, auditoria |
| Planilleras | Gestionar vinculos | Sin administracion | Cuenta Planillera activa; retiro limpia el padron vigente |
| Responsable de cuadrilla | Gestionar | Jefe solo consulta su alcance | Jefe activo y efectivo; no transfiere tareas/incidencias |
| Historial/inconsistencias | Consultar/exportar/corregir autorizado | Solo lectura segun matriz | Nunca editar/eliminar historiales |

No se amplian permisos de RR. HH., Planillera, Cosechero ni Jefe. La configuracion Atlas sigue bloqueada sin acreditacion de integridad.

## Fase 14 - permisos administrativos

| Modulo | Administrador | Gerencia y otros perfiles | Escritura |
|---|---|---|---|
| Auditoria general | Consultar con `pagina.consultar_auditoria_administrador` | Sin acceso nuevo | Ninguna |
| Historial centralizado | Consultar con `pagina.consultar_historial_centralizado` | Sin acceso nuevo | Ninguna |
| Configuracion segura | Consultar con `pagina.consultar_configuracion_sistema` | Sin acceso nuevo | Bloqueada; no existe editor de settings |

Las exportaciones de auditoria e historial se consideran consulta autorizada y registran una auditoria obligatoria. Los eventos y fuentes historicas no se editan ni eliminan.
