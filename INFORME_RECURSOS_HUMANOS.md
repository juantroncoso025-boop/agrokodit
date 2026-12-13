# Análisis del rol Recursos Humanos — AgroKODIT

**Fecha del análisis:** 2026-12-09  
**Alcance:** inspección estática del código, plantillas, rutas, permisos y documentación existente.  
**Cambios de código realizados:** ninguno. Este archivo es el único entregable creado.

## 1. Resumen ejecutivo

El rol **Recursos Humanos** existe y puede utilizar un panel funcional compartido con otros roles de gestión. Su alcance actual es:

- administrar fichas de trabajadores;
- consultar y registrar asistencias;
- editar asistencias existentes;
- consultar el historial laboral de trabajadores;
- generar reportes de asistencia.

El rol no administra cuentas de usuario, grupos ni permisos. Tampoco tiene acceso a cosechas, planillas, producción, precios, bodega, ganancias o auditoría administrativa.

No existe un módulo de contratos. La asignación de huerto, supervisor/cuadrilla y planillera está modelada como campos de la ficha `Trabajador`, no como entidades o catálogos independientes.

## 2. Estado por funcionalidad

| Funcionalidad | Estado | Errores o limitaciones conocidas | Archivos principales | Permisos requeridos |
|---|---|---|---|---|
| Panel principal | Existe | Es un panel compartido; no hay panel RR. HH. exclusivo | `pagina/views.py`, `pagina/templates/pagina/recursos_humanos.html`, `panel_gestion.html`, `panel_rol.html` | Rol `Recursos Humanos` mediante `roles_requeridos` |
| Menú de navegación | Existe | Se construye dinámicamente a partir de permisos; no tiene menú RR. HH. separado | `operaciones.py`, `navegacion.html` | Permisos `view_trabajador`, `view_asistencia`, `reporte_asistencia`, `ver_historial_trabajador` |
| Gestión de trabajadores | Existe | El rol laboral de la ficha no puede ser asignado por RR. HH.; la eliminación es sólo de Administrador | `operaciones.py`, `forms.py`, `trabajadores.py`, `formulario_registro.html` | `view_trabajador`, `add_trabajador`, `change_trabajador` |
| Creación de usuarios | No existe para RR. HH. | La creación/edición/desactivación de cuentas está reservada al Administrador | `admin.py`, `forms.py`, `roles.py` | `auth.*` sólo para Administrador |
| Gestión de contratos | No existe | No hay modelo, formulario, URL, vista, plantilla ni permiso de contrato | No hay implementación | No aplica |
| Asignación de huertos | Parcial | Es texto libre en `Trabajador.huerto_asignado`; no existe modelo/catálogo de huertos ni validación referencial | `models.py`, `forms.py`, `acceso.py` | `change_trabajador` |
| Asignación de cuadrillas | Parcial | Se representa como `Trabajador.supervisor`; no existe modelo `Cuadrilla`. El formulario ofrece Supervisor/Jefe de cuadrilla, pero no muestra Supervisor de campo aunque el modelo lo acepta | `models.py`, `forms.py`, `acceso.py` | `change_trabajador` |
| Asignación de planilleras | Existe | Sólo permite seleccionar cuentas activas del grupo Planillero; no crea ni modifica permisos de esas cuentas | `models.py`, `forms.py`, `operaciones.py` | `change_trabajador` |
| Gestión de asistencia | Existe | RR. HH. puede registrar/editar/consultar, pero no validar: `validar_asistencia` exige `pagina.validar_asistencia`, permiso que RR. HH. no tiene | `models.py`, `asistencias_atlas.py`, `operaciones.py`, `qr_views.py`, `forms.py` | `view_asistencia`, `add_asistencia`, `change_asistencia`; QR usa `add_asistencia` |
| Jornadas laborales | Parcial | Hay fecha, entrada, salida, horas calculadas y estado; no hay turnos, calendario laboral, contrato, reglas de jornada ni módulo de planificación para RR. HH. | `models.py`, `asistencias_atlas.py`, `operaciones.py` | Asistencia; RR. HH. no tiene `view_planilla` |
| Documentación | Parcial | Hay documentación transversal de roles, trabajadores, API y asistencia; no hay documento dedicado a RR. HH. | `pagina/ROLES.md`, `API_Y_ATLAS.md`, `pagina/ASISTENCIA_QR.md`, `pagina/NOMBRES_TRABAJADORES.md` | No aplica |
| Reportes | Existe, sólo asistencia | Permite pantalla, CSV, PDF y Excel; no hay reporte de contratos, dotación, huertos, cuadrillas ni ausentismo avanzado | `operaciones.py`, `forms.py`, `lista_registros.html`, `exportaciones.py` | `reporte_asistencia` |
| Auditoría | Parcial para el rol | Las operaciones generan historial laboral y auditoría de acciones; la consulta de auditoría está restringida a Administrador | `auditoria.py`, `models.py`, `operaciones.py`, `auditoria.html` | Consulta: `view_auditoriaaccion`, sólo Administrador |
| Integración con Cosechero | Existe | La ficha puede vincular cuenta, supervisor, huerto y planillera; RR. HH. no registra producción ni modifica funciones del Cosechero | `models.py`, `forms.py`, `acceso.py`, `qr_views.py` | `change_trabajador`, `view_asistencia` |
| Integración con Planillero | Parcial | RR. HH. puede asignar una cuenta Planillero en la ficha, pero no administra planillas ni jornadas de Planillero | `models.py`, `forms.py`, `planillero_cosechas.py` | `change_trabajador`; no `view_planilla` |

## 3. Panel principal

### Ruta y vista

- URL: `/recursos-humanos/`, nombre `panel_recursos_humanos`.
- La vista es `panel_recursos_humanos()` en [pagina/views.py](pagina/views.py), protegida por `@roles_requeridos(ADMINISTRADOR, RECURSOS_HUMANOS)`.
- `/panel/` redirige al panel RR. HH. cuando `obtener_rol(request.user)` devuelve `Recursos Humanos`.
- El panel se renderiza mediante `mostrar_panel()` con `pagina/recursos_humanos.html`.
- `recursos_humanos.html` sólo especializa el encabezado y el bloque de control de asistencia; hereda el contenido operativo de `panel_gestion.html`.

### Módulos que aparecen actualmente

Para una cuenta con el rol Recursos Humanos y la matriz de permisos vigente, `mostrar_panel()` construye estos módulos:

1. **Control de jornada — Escanear el QR del trabajador**.
2. **Trabajadores**.
3. **Asistencia**.
4. **Reporte de asistencia**.

No se muestran módulos de Cosechas, Planillas, Precios, Bodega, Ganancias, Producción QR ni Usuarios y roles.

### Botones y enlaces visibles

Considerando las plantillas compartidas y una cuenta RR. HH. con ficha/permisos normales, aparecen:

- **Cerrar Sesión** — navegación global.
- **Escanear QR** — bloque de control de jornada.
- **Ver asistencias registradas** — bloque de control de jornada.
- **Consultar trabajadores** — módulo Trabajadores.
- **+ Registrar** — módulo Trabajadores.
- **Consultar asistencia** — módulo Asistencia.
- **Escanear QR** — módulo Asistencia.
- **+ Registrar** — módulo Asistencia.
- **Abrir reporte** — módulo Reporte de asistencia.
- **Normativa y privacidad** — navegación/footer.
- **Usar sin conexión** — enlace común si `ofrece_modo_offline()` lo permite; no constituye una función RR. HH. específica.

En la tabla de trabajadores pueden aparecer además **Ficha / QR**, **Editar** e **Historial**. En la tabla de asistencias pueden aparecer **Editar**, **Historial** y **Validar asistencia** sólo si el contexto del objeto y el permiso correspondiente lo permiten. Para RR. HH., la validación no debería aparecer porque no posee `validar_asistencia`.

## 4. Menú de navegación

La función `contexto()` en [pagina/operaciones.py](pagina/operaciones.py) agrega enlaces según permisos reales:

- **Mi panel** → `/panel/`.
- **Trabajadores** → `/gestion/trabajadores/`.
- **Asistencia** → `/gestion/asistencias/`.
- **Reporte de asistencia** → `/reportes/asistencia/`.

`contexto_navegacion()` añade además:

- **Normativa y privacidad** para cuentas autenticadas distintas de Cosechero.
- Enlace de **Usuarios y roles** sólo cuando `gestiona_usuarios` es verdadero. Para RR. HH. es falso.
- **Cambiar contraseña** sólo dentro de la gestión administrativa de usuarios; no corresponde al rol RR. HH. desde este menú.

## 5. Plantillas, JavaScript y CSS

### Plantillas utilizadas

- `pagina/templates/pagina/recursos_humanos.html`: envoltorio específico del rol.
- `pagina/templates/pagina/panel_gestion.html`: métricas, módulos, botones y tarjetas.
- `pagina/templates/pagina/panel_rol.html`: estructura base del panel.
- `pagina/templates/pagina/base.html`: navegación, footer, mensajes y recursos globales.
- `pagina/templates/pagina/navegacion.html`: menú.
- `pagina/templates/pagina/lista_registros.html`: listados, filtros, acciones y exportaciones.
- `pagina/templates/pagina/formulario_registro.html`: creación/edición de trabajadores y asistencias.
- `pagina/templates/pagina/historial_trabajador.html`: historial de ficha y últimos registros de asistencia.
- `pagina/templates/pagina/historial_asistencia.html`: historial de cambios de una asistencia.
- `pagina/templates/pagina/escanear_qr.html`: escáner QR de asistencia.
- `pagina/templates/pagina/ficha_trabajador.html`: ficha, QR y acciones sobre el QR.
- `pagina/templates/pagina/confirmar_eliminar_trabajador.html` y `confirmacion_eliminar_trabajador.html`: eliminación, disponible sólo para Administrador.

### JavaScript

No existe JavaScript específico de Recursos Humanos. Se cargan recursos compartidos:

- `tema.js`: tema claro/oscuro.
- `navegacion.js`: comportamiento del menú.
- `rut.js`: validación/normalización relacionada con RUT.
- `offline-store.js` y `pwa.js`: infraestructura común offline/PWA.
- `roles.js`: búsqueda/filtrado de tarjetas del panel.
- `asistencia-qr.js`: cámara/lectura y flujo de QR de asistencia.
- `trabajador-eliminar.js`: diálogo de eliminación; el botón sólo se entrega al Administrador.

### CSS

- `estilos.css` y `navegacion.css`: base visual y navegación.
- `panel-qr.css`: estilos del panel y zonas QR compartidas.
- `asistencia-qr.css`: ficha/escáner QR.
- `trabajador-eliminar.css`: diálogo de eliminación.
- `asistencia-personal.css`: no es un módulo propio de RR. HH.; corresponde a consultas personales.

## 6. Vistas y URLs

| Área | Vista/función | URL | Estado para RR. HH. |
|---|---|---|---|
| Panel | `views.panel_recursos_humanos` | `/recursos-humanos/` | Permitida |
| Redirección | `views.panel` | `/panel/` | Redirige al panel RR. HH. |
| Trabajadores | `operaciones.lista_modulo` | `/gestion/trabajadores/` | Consulta y filtro |
| Alta trabajador | `operaciones.formulario_modulo` | `/gestion/trabajadores/registrar/` | Permitida |
| Edición trabajador | `operaciones.formulario_modulo` | `/gestion/trabajadores/<id>/editar/` | Permitida |
| Ficha | `qr_views.ficha` | `/trabajadores/<id>/ficha/` | Consulta según `view_trabajador` |
| QR trabajador | `qr_views.imagen` | `/trabajadores/<id>/qr.svg` | Consulta de ficha/QR |
| Cambiar QR | `qr_views.cambiar_qr` | `/trabajadores/<id>/qr/` | La vista comprueba `change_trabajador`; RR. HH. posee ese permiso y, por tanto, puede renovar/revocar el QR de una ficha visible |
| Eliminar trabajador | `trabajadores.eliminar` | `/trabajadores/<id>/eliminar/` | Sólo Administrador |
| Asistencia | `operaciones.lista_modulo` | `/gestion/asistencias/` | Consulta y filtros |
| Alta/edición asistencia | `operaciones.formulario_modulo` | `/gestion/asistencias/registrar/` y `/gestion/asistencias/<id>/editar/` | Permitida |
| QR asistencia | `qr_views.escaner`, `identificar`, `registrar` | `/asistencia/escanear/`, `/asistencia/qr/...` | Permitida por `add_asistencia` |
| Historial asistencia | `qr_views.historial` | `/asistencia/<id>/historial/` | Consulta según alcance de asistencia |
| Reporte | `operaciones.reporte` | `/reportes/asistencia/` | Permitido; CSV/PDF/XLSX |
| Historial trabajador | `operaciones.historial_trabajador` | `/trabajadores/<id>/historial/` | Permitido |
| Validación | `operaciones.validar_asistencia` | `/asistencia/<id>/validar/` | No permitida por la matriz actual |

## 7. Modelos y datos

### `Trabajador`

Es el núcleo actual de RR. HH. Contiene:

- RUT y nombres separados;
- teléfono, correo y fecha de ingreso;
- `activo`;
- `rol_laboral`;
- cuenta asociada `usuario`;
- `supervisor` — responsable usado como cuadrilla;
- `planillera` — responsable de producción;
- `huerto_asignado` — texto operativo;
- `qr_uuid` y `qr_activo`.

El modelo valida que una cuenta asociada sea de trabajador/Cosechero u Operario y que el RUT coincida. También valida que el supervisor tenga rol Supervisor, Supervisor de campo o Jefe de cuadrilla.

### `Asistencia`

Contiene trabajador, fecha, estado, entrada, salida, observaciones, validación, responsable, revisión Atlas y estado de sincronización. Calcula `segundos_trabajados` y `horas_trabajadas` cuando existen entrada y salida válidas.

### `HistorialTrabajador` y `HistorialAsistencia`

Conservan cambios de ficha y cambios de asistencia con responsable, fecha, acción y diferencias.

### Ausencias de modelo

No existen modelos para:

- contrato;
- tipo de contrato;
- cargo contractual separado del rol laboral;
- sueldo o remuneración de RR. HH.;
- jornada/turno planificado;
- huerto como entidad;
- cuadrilla como entidad;
- historial de asignación de huerto o cuadrilla separado de `HistorialTrabajador`.

## 8. Permisos

La matriz está en [pagina/roles.py](pagina/roles.py). Recursos Humanos tiene exactamente:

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

No tiene:

- permisos `auth.*` de usuarios/grupos;
- `delete_trabajador`;
- `validar_asistencia`;
- `view/add/change/delete_planilla`;
- permisos sobre cosechas, producción, precios, bodega o ganancias;
- `view_auditoriaaccion`;
- `registrar_cosecha_qr` o `registrar_capacho_qr`.

El cargo laboral guardado en `Trabajador.rol_laboral` no concede permisos de acceso. Los permisos dependen de los grupos de la cuenta de usuario.

## 9. Gestión de trabajadores

### Existente

RR. HH. puede listar, filtrar, crear y editar fichas. El formulario incluye:

- RUT;
- primer/segundo nombre;
- primer/segundo apellido;
- teléfono;
- correo;
- fecha de ingreso;
- estado activo;
- cuenta Cosechero/Trabajador asociada;
- supervisor;
- huerto asignado;
- planillera.

### Parcialidades

- `rol_laboral` queda deshabilitado para RR. HH.; sólo otro Administrador autorizado puede asignarlo o modificarlo.
- Registrar una ficha no crea una cuenta de usuario.
- La eliminación no está disponible para RR. HH.; si existen referencias históricas, el sistema protege el registro y recomienda desactivarlo.
- La desactivación de la ficha `Trabajador.activo` es diferente de desactivar la cuenta `User.is_active`; RR. HH. no administra esta última.

## 10. Integración con Cosechero y Planillero

### Cosechero

RR. HH. puede:

- asociar una cuenta Cosechero cuyo RUT coincida;
- marcar la ficha activa/inactiva;
- asignar supervisor, huerto y planillera;
- mantener datos personales y fecha de ingreso;
- consultar la asistencia del trabajador mediante los módulos permitidos.

RR. HH. no puede registrar ni editar producción, capachos, kilos, bines, cosechas ni planillas. La visibilidad operativa del Cosechero se resuelve posteriormente mediante [pagina/acceso.py](pagina/acceso.py), usando la ficha y las asignaciones existentes.

### Planillero

RR. HH. puede seleccionar una cuenta activa del grupo Planillero en el campo `planillera` de un trabajador. Esto asigna la responsabilidad de producción del cosechero, pero no cambia grupos ni permisos.

RR. HH. no puede:

- crear o editar planillas;
- iniciar o cerrar jornadas de Planillero;
- registrar cosechas o capachos;
- corregir entregas;
- consultar el panel privado de Planillero.

## 11. Asistencia y jornadas

### Asistencia disponible

RR. HH. puede consultar registros, registrar manualmente, editar estado/horas/observaciones y usar el flujo QR de entrada/salida. El formulario sólo permite seleccionar trabajadores visibles para la cuenta y trabajadores activos, salvo el registro que se está editando.

Editar una asistencia pasa por `guardar_con_historial()` y reinicia la validación para que deba revisarse nuevamente. Las modificaciones se reflejan en `HistorialAsistencia` y en la auditoría general de acciones.

### Validación no disponible

La vista `validar_asistencia` requiere `pagina.validar_asistencia`. Ese permiso está en Administrador y Supervisor, no en Recursos Humanos. La documentación de roles describe RR. HH. como registrador/editor/consultor, no como validador.

### Jornadas

Existe soporte de jornada como consecuencia de asistencia: fecha, entrada, salida, estado y horas calculadas. También existe `Planilla.jornada_iniciada_en`, `jornada_finalizada_en` y `cerrada`, pero esos datos pertenecen al flujo de Planillero y RR. HH. no tiene permisos de planillas. No hay gestión de turnos ni contratos horarios.

## 12. Reportes

RR. HH. tiene `pagina.reporte_asistencia` y puede usar `/reportes/asistencia/` con filtros de:

- fecha desde/hasta;
- trabajador;
- cuadrilla/responsable asignado;
- estado de asistencia.

El reporte muestra registros, presentes, atrasos, ausencias, validados, horas válidas y jornadas sin salida válida. La exportación está disponible como CSV y, mediante los parámetros de formato, PDF y XLSX.

No tiene el reporte de producción ni ganancias. No hay reportes específicos de contratos, dotación, altas/bajas, asignaciones históricas o remuneraciones.

## 13. Auditoría

Las modificaciones de trabajadores generan `HistorialTrabajador`. Las operaciones de asistencia generan `HistorialAsistencia` y `AuditoriaAccion`. La auditoría general se muestra en `pagina/templates/pagina/auditoria.html`, pero la vista `historial_auditoria` exige el rol Administrador.

El mecanismo actual de `registrar_accion_segura()` ya no silencia fallos de auditoría en operaciones obligatorias: propaga la excepción dentro de la transacción principal. RR. HH. no puede consultar directamente la bitácora general con la matriz de permisos vigente.

## 14. Documentación existente

Documentos relevantes:

- [pagina/ROLES.md](pagina/ROLES.md): alcance de Recursos Humanos, rutas y permisos.
- [API_Y_ATLAS.md](API_Y_ATLAS.md): API de trabajadores/asistencia y alcance de datos.
- [pagina/ASISTENCIA_QR.md](pagina/ASISTENCIA_QR.md): QR, entrada/salida, duplicados y permisos.
- [pagina/NOMBRES_TRABAJADORES.md](pagina/NOMBRES_TRABAJADORES.md): nombres separados y conservación de datos.
- [USO_SIN_CONEXION.md](USO_SIN_CONEXION.md): límites de uso offline.
- [INFORME_ESTABILIDAD_AGROKODIT.md](INFORME_ESTABILIDAD_AGROKODIT.md): estado de estabilidad y pruebas históricas.

No existe una especificación dedicada al rol Recursos Humanos, contratos, turnos, catálogo de huertos o catálogo de cuadrillas.

## 15. Errores y riesgos conocidos

1. **No hay pruebas específicas de Recursos Humanos identificadas** en los archivos de pruebas revisados. La suite existente cubre permisos generales y otros roles, pero no constituye una matriz propia de RR. HH.
2. **No hay gestión de contratos** ni datos contractuales persistidos.
3. **Huerto es texto libre**, por lo que no existe integridad referencial ni historial estructurado de reasignaciones.
4. **Cuadrilla no es una entidad**, sino el usuario supervisor asignado. El formulario de supervisor no ofrece explícitamente `Supervisor de campo`, aunque el modelo valida ese rol como aceptable.
5. **RR. HH. no puede validar asistencia**, sólo registrarla y editarla.
6. **RR. HH. no puede administrar usuarios**, pese a que puede asociar una cuenta existente a una ficha.
7. **RR. HH. no puede consultar la auditoría general**, que permanece reservada al Administrador.
8. **Atlas puede estar limitado por DNS/SRV en el entorno de pruebas**, según el informe de estabilidad; esto afecta la validación externa, no la estructura del rol.
9. **No se modificaron ni reinterpretaron las 50 pruebas históricas** en este análisis.

## 16. Conclusión

El rol Recursos Humanos existente es un rol de **fichas laborales y asistencia**, no un sistema completo de Recursos Humanos. Su base funcional está implementada mediante módulos compartidos y permisos específicos, con integración indirecta hacia Cosechero y Planillero a través de la ficha `Trabajador`.

Antes de desarrollar nuevas capacidades será necesario decidir, fuera de este análisis, si contratos, jornadas planificadas, huertos y cuadrillas deben seguir siendo campos simples o convertirse en entidades propias. Esta decisión afectaría modelos, migraciones, permisos, auditoría, reportes e integración con los flujos existentes.

No se desarrolló ninguna de esas capacidades en esta etapa.
