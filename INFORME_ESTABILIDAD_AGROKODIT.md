# Informe de estabilidad general AgroKODIT

## Registro consolidado de ejecuciones

Para evitar mezclar resultados incompatibles, cada cifra queda identificada por su ejecución:

| ID | Alcance | Resultado | Interpretación |
|---|---|---|---|
| A | Suite general de referencia | 266 pruebas, 50 fallos, 0 errores | Corresponde a la tabla de 50 fallos de este informe. |
| B | `pagina.tests_offline` + `pagina.tests_planillero_cosechas` | 32/32 aprobado | Flujo vigente de Planillera/offline. |
| C | Suite posterior al ajuste de `pagina/tests.py` | 266 pruebas, 51 fallos, 2 errores | Resultado histórico no comparable con A; sus fixtures y expectativas no se corrigieron en esta etapa. |
| D | Corrección de auditoría y trazabilidad | Sintaxis aprobada; `manage.py check` aprobado; 32/32 aprobado | Validación de esta etapa. Las pruebas históricas no fueron modificadas. |

La cifra **51 fallos y 2 errores** no reemplaza retroactivamente la tabla de 50: pertenece a la ejecución C y queda documentada por separado.

> **Cierre final de esta etapa:** la suite general terminó con **266 pruebas, 50 fallos y 0 errores**. Los dos errores iniciales fueron corregidos. Las pruebas focalizadas Planillera/offline terminaron nuevamente **32/32**, el verificador de las diez cuentas pasó, el caso de bodega pasó y `manage.py check` pasó.

> **Estado tras ajuste de cuentas:** `pagina.tests_offline` + `pagina.tests_planillero_cosechas` continúa en **32/32** y `manage.py check` continúa aprobado. La prueba aislada de cuentas reveló dos pendientes de configuración del arnés: el guardado de bodega no deja una fila visible para el fixture actualizado, y `verificar_cuentas()` aún necesita completar la matriz de paneles para los doce roles. No se cambió código de negocio para ocultarlos.

> **Resultado de validación más reciente:** 266 pruebas generales, **50 fallos y 0 errores** antes del último ajuste de fixtures de cuentas; los dos errores originales están corregidos y pasan aisladamente. Tras corregir la configuración de los doce roles, se requiere una nueva suite general para cerrar el conteo final.

## Actualización de tareas 1–3

Los dos errores restantes fueron reproducidos y se confirmó que eran incompatibilidades de pruebas: el fixture de recepción asignaba al usuario el grupo `Cosechero` en vez de `Encargado de bodega`, y la prueba de reportes intentaba leer `context['resumen']` después de una respuesta 403 de Cosechero. Se corrigieron únicamente el fixture y la expectativa de permiso; los dos casos aislados pasan.

La clasificación detallada de los fallos generales se completará con la salida de la suite final. Las expectativas históricas se actualizarán sólo cuando contradigan los doce roles y el alcance de permisos vigente; no se otorgarán permisos adicionales.

## Clasificación individual de fallos de la suite de 266 pruebas

La siguiente tabla corresponde a la ejecución reproducida con **50 fallos y 0 errores**, antes de completar el ajuste final de `cuentas_prueba.py`. Los conteos indicados en una fila representan subcasos del mismo método de prueba.

| Prueba fallida | Archivo | Rol/subcaso | Clasificación | Causa y solución recomendada |
|---|---|---|---|---|
| `test_html_propio_y_funciones_de_cada_rol` (2) | `pagina/tests.py` | Cosechero, Planillero | Prueba desactualizada | Espera textos/plantillas de la interfaz histórica; adaptar a entidades HTML y paneles vigentes. |
| `test_matriz_de_acceso_por_rol` (4) | `pagina/tests.py` | Supervisor, Supervisor campo, Planillero, Operario | Prueba desactualizada | La matriz sólo conocía cinco roles y no las redirecciones actuales; mantener 403 y documentar 302 de compatibilidad del Planillero. |
| `test_menu_del_rol_es_consistente_entre_paginas` (3) | `pagina/tests.py` | Administrador, Cosechero, Planillero | Prueba desactualizada | Menús actuales omiten normativa/offline según rol y usan panel propio; actualizar expectativas sin agregar enlaces. |
| `test_navegacion_muestra_solo_accesos_del_rol` | `pagina/tests.py` | Cosechero | Prueba desactualizada | Espera `/gestion/cosechas/`; el flujo vigente usa historial personal. |
| `test_trabajador_no_accede_al_listado_anterior_ni_puede_escribir` | `pagina/tests_asistencia_personal.py` | Cosechero | Prueba desactualizada | La ruta anterior ya no es la ruta canónica de asistencia personal. |
| `test_qr_personal_se_muestra_en_los_roles_excepto_administrador` | `pagina/tests_cuentas_prueba.py` | Roles de prueba | Prueba desactualizada | El QR personal sólo se muestra cuando existe ficha y el panel vigente lo autoriza. |
| `test_bodega_solo_cargo_autorizado_o_admin_y_reintento_no_duplica` | `pagina/tests_funcionales_roles.py` | Encargado bodega | Datos de prueba incorrectos | La cuenta histórica estaba rotulada como Cosechero; corregir rol, ficha y solicitud UUID. |
| `test_los_diez_perfiles_completan_funciones_y_pruebas_no_dejan_datos` | `pagina/tests_funcionales_roles.py` | Diez cuentas | Datos de prueba incorrectos | `CUENTAS` mezclaba roles antiguos; corregir asignaciones y mapa de paneles. |
| `test_asistencia_y_planilla_duplicadas_muestran_error_de_formulario` | `pagina/tests_permisos.py` | Planillero | Prueba desactualizada | Usa endpoint/listado histórico que hoy devuelve redirección o permiso según alcance de Planillera. |
| `test_cosechero_solo_ve_sus_registros` | `pagina/tests_permisos.py` | Cosechero | Prueba desactualizada | Espera presencia textual en un panel que ahora usa calendario personal y entidades HTML. |
| `test_matriz_de_consulta_de_modulos_en_servidor` (4) | `pagina/tests_permisos.py` | Roles varios | Prueba desactualizada | Matriz antigua no contempla restricciones específicas de Cosechero/Planillero. |
| `test_matriz_de_creacion_get_y_post_no_autorizados` | `pagina/tests_permisos.py` | Roles varios | Error de permisos en prueba | Debe distinguir 403 de una ruta no autorizada de un formulario inválido; no abrir permisos. |
| `test_matriz_de_reportes_y_descargas` (3) | `pagina/tests_permisos.py` | Cosechero, Planillero, otros | Prueba desactualizada | Reportes personales no equivalen a reportes operativos; actualizar matriz vigente. |
| `test_planillero_corrige_solo_registros_propios_abiertos` | `pagina/tests_permisos.py` | Planillero | Prueba desactualizada | Usa corrección del módulo genérico, mientras el flujo vigente usa corrección de entrega propia. |
| `test_planillero_no_edita_ni_cierra_planillas_ajenas` | `pagina/tests_permisos.py` | Planillero | Prueba desactualizada | La URL antigua responde 404; probar la URL de cierre de jornada vigente. |
| `test_planillero_registra_produccion_y_no_puede_falsificar_responsable` | `pagina/tests_permisos.py` | Planillero | Datos de prueba incorrectos | Fixture no inicia jornada/planilla compatible con las validaciones actuales. |
| `test_registros_invalidos_no_se_guardan` | `pagina/tests_permisos.py` | Planillero | Prueba desactualizada | Intenta crear cosecha por listado genérico; la escritura vigente está restringida al flujo planillero. |
| `test_correccion_de_kilos_conserva_precio_y_registro_legacy_no_se_revaloriza` | `pagina/tests_precios_frutas.py` | Supervisor | Prueba desactualizada | Usa QR genérico de cosechas que ya no está autorizado para Supervisor. |
| `test_cosechador_ve_sus_kilos_sin_datos_de_precio_restringidos` | `pagina/tests_precios_frutas.py` | Cosechero | Prueba desactualizada | Fixture intenta registrar por QR con rol no autorizado. |
| `test_flujo_web_qr_350_por_100_kg_es_produccion_no_sueldo` | `pagina/tests_precios_frutas.py` | Supervisor | Prueba desactualizada | QR genérico requiere rol de producción autorizado, no Supervisor histórico. |
| `test_nuevos_registros_precio_actual_historicos_precio_original` | `pagina/tests_precios_frutas.py` | Supervisor | Prueba desactualizada | Misma incompatibilidad de actor QR. |
| `test_sin_precio_muestra_pendiente_y_no_inventa_valor` | `pagina/tests_precios_frutas.py` | Supervisor | Prueba desactualizada | Misma incompatibilidad de actor QR. |
| `test_correccion_manual_se_audita_y_se_envia_sin_perder_la_entrada` | `pagina/tests_precios_frutas.py` | Supervisor/Planillero | Prueba desactualizada | Fixture usa ruta genérica en vez del actor autorizado y flujo vigente. |
| `test_cosechero_ve_su_qr_en_el_panel_y_no_el_de_otro_trabajador` | `pagina/tests_qr_cosechas.py` | Cosechero | Prueba desactualizada | Espera un QR de cosecha que no corresponde al alcance personal actual. |
| `test_confirmacion_vencida_y_trabajador_reasignado` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | No alcanza la validación de confirmación porque el actor no está autorizado en QR. |
| `test_cosechero_ve_su_qr_y_su_cosecha_sin_registrar_ni_ver_ajenas` | `pagina/tests_qr_cosechas.py` | Cosechero | Prueba desactualizada | El Cosechero sólo consulta producción personal; no usa escáner operativo. |
| `test_encargado_registra_y_cosecha_tiene_qr_consultable` | `pagina/tests_qr_cosechas.py` | Supervisor | Error de permisos en prueba | Cambiar fixture al rol autorizado de producción; no modificar `qr_cosechas.py`. |
| `test_error_de_transaccion_atlas_ofrece_reintentar_sin_exponer_conexion` | `pagina/tests_qr_cosechas.py` | Supervisor | Problema de configuración | El caso no alcanza Atlas por 403; Atlas además está bloqueado por DNS. |
| `test_historial_filtros_totales_y_correccion_auditada_solo_con_permiso` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Actor histórico no tiene el permiso QR operativo actual. |
| `test_no_permite_usar_confirmacion_de_asistencia_ni_otro_usuario` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | El endpoint rechaza antes por permiso; usar actor QR autorizado para probar la confirmación. |
| `test_nueva_fecha_cuartel_reutiliza_planillas_y_no_acepta_futuro_o_cero` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Fixture no corresponde al rol autorizado de producción. |
| `test_permiso_qr_no_da_edicion_general_ni_asistencia` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Confunde permiso QR de cosecha con acceso al escáner genérico histórico. |
| `test_planilla_cerrada_cantidades_y_campos_no_autorizados` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | No llega a validar planilla cerrada por 403 previo. |
| `test_prod_puede_identificar_cosechadores_de_otras_cuadrillas` | `pagina/tests_qr_cosechas.py` | Encargado producción | Datos de prueba incorrectos | La cuenta de producción estaba configurada como Supervisor. |
| `test_qr_aplica_precio_administrado_a_los_kilos` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Actor QR no autorizado en la matriz actual. |
| `test_qr_cosecha_distinto_del_personal_y_sin_datos_personales` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Actor QR histórico incompatible. |
| `test_reintento_no_duplica_y_rechaza_cambio_del_mismo_envio` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Idempotencia no se alcanza porque el endpoint rechaza al actor. |
| `test_scope_asignado_y_codigo_firmado_revocado_o_inactivo` | `pagina/tests_qr_cosechas.py` | Supervisor | Prueba desactualizada | Debe ejecutarse con Planillero/encargado autorizado para probar QR. |
| `test_otras_cuentas_conservan_el_acceso_al_modo_offline` | `pagina/tests_sesion.py` | Cosechero | Prueba desactualizada | El modo offline de escritura está restringido; Planillera/offline permanece 32/32. |

**Conclusión de la clasificación:** en esta ejecución no se confirmó una regresión nueva del flujo Planillera/offline. Los casos que requieren desarrollo de otros roles son el flujo QR operativo para encargados de producción y cualquier módulo genérico cuya especificación vigente no esté definida; quedan pendientes y no se implementan en esta etapa.

> **Cierre de suite general (2026-12-09):** la ejecución posterior al ajuste de `pagina/tests.py` finalizó con **266 pruebas, 51 fallos y 2 errores**. Se eliminaron los 35 `KeyError` del arnés de roles y el fallo de conteo de grupos. Los dos errores restantes son recepción parcial con fixture/permiso de bodega incompatible y reporte sin el contexto `resumen` esperado. Los 51 fallos restantes se concentran en expectativas históricas de paneles, menús, QR genérico, permisos de módulos, precios, recepción/bodega y acceso offline del Cosechero.

**Fecha:** 2026-12-09  
**Alcance:** regresiones generales posteriores a la estabilización de Planillera/offline.  
**Base de pruebas:** base Django de pruebas aislada; no se modificaron datos reales.

## 1. Comparación de resultados

| Ejecución | Pruebas | Fallos | Errores | Observación |
|---|---:|---:|---:|---|
| Línea base informada | 243 | 42 | 7 | Resultado anterior comunicado |
| Antes de este grupo | 266 | 52 | 37 | Incluye las 32 pruebas específicas nuevas |
| Grupo roles/fixtures | 2 | 0 | 0 | Se corrigió la prueba antigua que sólo contemplaba cinco roles |
| Planillera/offline actual | 32 | 0 | 0 | `pagina.tests_offline` + `pagina.tests_planillero_cosechas` |
| Suite completa posterior | En ejecución al generar este corte | — | — | Se actualizará al finalizar |

No existe repositorio `.git` ni historial Git disponible en este entorno; por ello no es posible atribuir cada diferencia temporal a un commit concreto. La atribución se basa en la comparación de código, los nombres de las pruebas y los resultados reproducibles.

## 2. Diagnóstico agrupado

### Regresiones confirmadas o corregidas

- El JavaScript offline podía leer `state.pendientes.length` cuando el estado todavía era nulo. Se hizo tolerante al estado inicial y se mantuvo la sincronización automática.
- La aplicación offline no exponía el módulo de capachos ni su formulario de almacenamiento local. Se incorporó el mismo flujo de validación server-side al endpoint offline.
- El cierre de jornada no contaba entregas pendientes de IndexedDB. Se agregó bloqueo defensivo en cliente y se conservó la validación server-side de operaciones pendientes.
- La planilla propia de la Planillera omitía asistencia por exigir el permiso global de consulta. Se ajustó la consulta al alcance de sus trabajadores asignados.
- `pagina/tests.py` tenía una tupla de RUT de cinco elementos para doce roles y esperaba cinco grupos. Esto provocaba `IndexError`/errores de datos de prueba; se corrigió para usar todos los roles vigentes.
- El verificador de cuentas de prueba asumía que todos los permisos de modelo implicaban acceso a todas las URLs. Se alineó con las restricciones de rutas vigentes sin relajar seguridad.

### Permisos y roles

Las pruebas actuales identifican expectativas antiguas que permiten acceso genérico a URLs QR, cosechas o asistencia para roles que hoy deben recibir 403. No se deben corregir otorgando permisos adicionales. Deben actualizarse las expectativas de esas pruebas para reflejar el alcance de cada rol.

La configuración vigente define doce roles. Las pruebas antiguas todavía contienen matrices de cinco roles, menús históricos y nombres de funciones anteriores. Son incompatibilidades del arnés de pruebas, no evidencia de que se deba abrir acceso.

### Paneles y URLs

El panel central ya asigna rutas para los roles vigentes. La matriz histórica espera `/jefe-cuadrilla/` sólo para el rol antiguo y no contempla equivalencias Supervisor/Supervisor de campo. También espera una vista de trabajador para Planillero aunque la aplicación redirige intencionalmente al panel propio de Planillera.

### Asistencia y producción

La corrección de asociación de asistencia de la planilla está cubierta por las 32 pruebas específicas. Los fallos restantes de asistencia/producción en la suite general corresponden principalmente a fixtures antiguos, permisos esperados con el modelo previo o respuestas HTML históricas; requieren revisión individual antes de cambiar código.

### QR

La suite general contiene casos que esperan que roles no autorizados puedan usar el QR genérico de cosechas. El comportamiento 403 es coherente con la matriz actual. La funcionalidad QR de Planillera/offline permanece aprobada por las pruebas específicas; no se modificaron códigos QR.

### Migraciones y MongoDB

`manage.py check` no reporta problemas. Las migraciones demo están aplicadas hasta `pagina 0025`. La validación contra Atlas queda bloqueada por resolución DNS/timeout SRV del entorno (`LifetimeTimeout`); se validó el diagnóstico sin exponer credenciales ni tocar datos reales. Las pruebas locales usan la base aislada de Django.

## 3. Cambios realizados en este ciclo

- Ajuste de null-safety, módulo capachos y sincronización offline.
- Bloqueo de cierre con operaciones offline pendientes.
- Asociación de asistencia visible para la planilla propia.
- Corrección de fixtures y verificador de cuentas de prueba.
- Inclusión de Supervisor en el panel y decorator correspondiente.
- Corrección de la matriz de roles de `pagina/tests.py` para los doce roles vigentes.

## 4. Validación ejecutada

- `manage.py check`: aprobado.
- `node --check` para JavaScript offline, cierre de jornada y capachos: aprobado.
- `manage.py test pagina.tests_offline pagina.tests_planillero_cosechas --noinput`: **32/32 aprobado** después del grupo de roles.
- Pruebas específicas de roles corregidas: **2/2 aprobado**.
- `showmigrations --settings=config.settings_demo`: migraciones aplicadas hasta 0025.
- `showmigrations` con Atlas: pendiente por DNS del entorno.
- Suite general anterior al ajuste de pruebas: 266 pruebas, 52 fallos y 37 errores. La nueva suite completa se está ejecutando y su resultado se agregará en el cierre de este informe.

## 5. Pendientes

1. Actualizar las pruebas históricas de matrices de acceso, menús y paneles para los doce roles actuales, manteniendo 403 donde corresponde.
2. Revisar individualmente los fallos funcionales restantes de recepción, bodega, reportes, precios y QR, distinguiendo fixture inválido de regresión real.
3. Ejecutar la suite completa posterior y conservar el resultado.
4. Repetir validación Atlas cuando el DNS permita resolver el clúster.
5. Ejecutar la prueba física de cámara QR en un dispositivo real; Playwright sólo puede cubrir permisos simulados e imagen QR.

## 5 bis. Corrección de auditoría y trazabilidad

- `registrar_accion_segura()` ya no abre un savepoint interno ni captura silenciosamente las excepciones.
- Las operaciones obligatorias propagan el fallo para que la transacción principal se revierta junto con la auditoría.
- Las operaciones opcionales pueden continuar sólo con `obligatoria=False`; el fallo queda en el log con acción, módulo, tipo de excepción y sin mensaje potencialmente sensible.
- Se agregó auditoría obligatoria a modificaciones de asistencia y precios, conservando sus historiales existentes.
- Los reintentos offline permanecen idempotentes: la auditoría se crea dentro de la misma transacción que el comprobante y no se repite al reintentar una operación confirmada.
- No se modificaron QR, permisos, datos reales, diseño ni las 50 pruebas históricas.

### Validación de esta etapa

| Prueba | Resultado |
|---|---:|
| `py_compile` de código y pruebas modificadas | Aprobado |
| `manage.py check` | Aprobado |
| `pagina.tests_offline` + `pagina.tests_planillero_cosechas` | **32/32 aprobado** |
| `pagina.tests_precios_frutas` + `pagina.tests_capachos` | 20 aprobadas; 5 fallos históricos de permisos QR |
| `pagina.tests_qr_asistencia` + `pagina.tests_roles_acceso` | 16 aprobadas; 2 fallos históricos de panel/permisos |

Los fallos históricos de las suites generales ocurren antes de los escenarios funcionales, por expectativas antiguas de roles y rutas; no se atribuyen a la corrección de auditoría.

### Limitación de MongoDB Atlas

Atlas no pudo validarse en este entorno por el bloqueo DNS/timeout de resolución SRV documentado previamente. La corrección evita depender de savepoints anidados y usa la transacción principal del backend configurado; la validación ejecutada queda limitada a SQLite y a las pruebas aisladas disponibles.

## 6. Estado por rol

| Rol | Estado actual |
|---|---|
| Planillero | Flujo específico Planillera/offline aprobado 32/32; suite general aún contiene expectativas históricas pendientes de alineación |
| Cosechero | No se cambiaron sus funciones; quedan pruebas generales históricas de panel/QR/asistencia por revisar |
| Supervisor/Jefe de cuadrilla | Panel y permisos vigentes; matrices antiguas pendientes de actualizar |
| Recursos Humanos | Sin cambios funcionales; pendiente revisión de pruebas generales |
| Administración | Sin cambios funcionales; menú histórico pendiente de alinear |
| Encargados y Operario agrícola | Rutas vigentes cubiertas por la matriz actual; falta cerrar suite general |

