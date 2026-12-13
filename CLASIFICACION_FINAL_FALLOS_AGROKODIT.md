# Clasificación final individual de fallos

La suite Fase 15 conserva exactamente los 51 identificadores disponibles en el inventario anterior. No existe evidencia de un fallo nuevo de integración. Se listan individualmente; las categorías describen la causa histórica observada y la acción tomada es conservar/corregir en una fase posterior, no ocultar.

| ID | Categoría | Acción/evidencia |
|---|---|---|
| RolesAgroTests.test_html_propio_y_funciones_de_cada_rol (Cosechero) | Expectativa de perfiles antiguos | Revisar contra matriz central; no cambiar permisos por la prueba. |
| RolesAgroTests.test_html_propio_y_funciones_de_cada_rol (Planillero) | Expectativa de perfiles antiguos | Compatibilidad histórica; pendiente. |
| RolesAgroTests.test_matriz_de_acceso_por_rol (Planillero, /trabajador/) | Permisos/compatibilidad | Alcance actual no coincide con matriz antigua; pendiente. |
| RolesAgroTests.test_matriz_de_acceso_por_rol (Operario agrícola, /trabajador/) | Expectativa de perfil retirado | Perfil antiguo conservado temporalmente; no migrar. |
| RolesAgroTests.test_menu_del_rol_es_consistente_entre_paginas (Administrador) | Integración/expectativa antigua | Revisar menú histórico; F15 no lo amplía. |
| RolesAgroTests.test_menu_del_rol_es_consistente_entre_paginas (Cosechero) | Integración/expectativa antigua | Pendiente de reconciliación. |
| RolesAgroTests.test_menu_del_rol_es_consistente_entre_paginas (Planillero) | Integración/expectativa antigua | Pendiente de reconciliación. |
| RolesAgroTests.test_navegacion_muestra_solo_accesos_del_rol | Seguridad/integración histórica | No se relajan denegaciones; requiere revisión de fixtures. |
| AsistenciaPersonalTests.test_trabajador_no_accede_al_listado_anterior_ni_puede_escribir | Seguridad/compatibilidad | Mantener bloqueo; revisar fixture/ruta antigua. |
| CuentasPruebaTests.test_diez_cargos_cinco_accesos_y_solo_admin_es_staff_sin_superusuarios | Expectativa antigua/configuración | No cambiar separación cargo-perfil ni superusuario técnico. |
| CuentasPruebaTests.test_qr_personal_se_muestra_en_los_roles_excepto_administrador | Expectativa de perfiles | Revisar política QR actual; no regenerar QR. |
| FuncionesRolesTests.test_los_diez_perfiles_completan_funciones_y_pruebas_no_dejan_datos | Expectativa de perfiles antiguos | Fixture histórico; pendiente. |
| PermisosOperativosTests.test_asistencia_y_planilla_duplicadas_muestran_error_de_formulario | Fixture/configuración | Pendiente de revisar datos duplicados. |
| PermisosOperativosTests.test_cosechero_solo_ve_sus_registros | Seguridad/fixture | Mantener aislamiento; no ampliar padrón. |
| PermisosOperativosTests.test_matriz_de_consulta_de_modulos_en_servidor (Cosechero, asistencias) | Permisos históricos | Revisar matriz antigua. |
| PermisosOperativosTests.test_matriz_de_consulta_de_modulos_en_servidor (Cosechero, cosechas) | Permisos históricos | Revisar matriz antigua. |
| PermisosOperativosTests.test_matriz_de_consulta_de_modulos_en_servidor (Planillero, trabajadores) | Permisos históricos | Revisar alcance formal. |
| PermisosOperativosTests.test_matriz_de_consulta_de_modulos_en_servidor (Planillero, cosechas) | Permisos históricos | Revisar alcance formal. |
| PermisosOperativosTests.test_matriz_de_creacion_get_y_post_no_autorizados (Planillero, cosechas) | Seguridad/permisos | Mantener denegación; requiere reconciliación de expectativa. |
| PermisosOperativosTests.test_matriz_de_reportes_y_descargas (Supervisor, asistencia) | Perfil antiguo | No conceder acceso por Supervisor histórico. |
| PermisosOperativosTests.test_matriz_de_reportes_y_descargas (Cosechero, producción) | Permisos/privacidad | Mantener alcance personal. |
| PermisosOperativosTests.test_matriz_de_reportes_y_descargas (Planillero, producción) | Permisos históricos | Revisar exportación autorizada. |
| PermisosOperativosTests.test_planillero_corrige_solo_registros_propios_abiertos | Fixture/permisos | Mantener planilla cerrada protegida. |
| PermisosOperativosTests.test_planillero_no_edita_ni_cierra_planillas_ajenas | Seguridad | Mantener bloqueo; revisar fixture. |
| PermisosOperativosTests.test_planillero_registra_produccion_y_no_puede_falsificar_responsable | Seguridad/fixture | Mantener responsable autenticado. |
| PermisosOperativosTests.test_registros_invalidos_no_se_guardan | Regresión funcional posible | Requiere diagnóstico aislado; no tocado en F15. |
| PermisosOperativosTests.test_se_revisa_el_cierre_de_planilla_nuevamente_antes_de_guardar | Integración/seguridad | Mantener doble comprobación. |
| PreciosFrutasTests.test_correccion_de_kilos_conserva_precio_y_registro_legacy_no_se_revaloriza | Precio histórico/fixture | No modificar valores históricos. |
| PreciosFrutasTests.test_cosechador_ve_sus_kilos_sin_datos_de_precio_restringidos | Privacidad/permisos | Mantener ocultamiento de precios restringidos. |
| PreciosFrutasTests.test_flujo_web_qr_350_por_100_kg_es_produccion_no_sueldo | QR/precios | Requiere validación funcional dedicada; QR protegido. |
| PreciosFrutasTests.test_nuevos_registros_precio_actual_historicos_precio_original | Precio histórico | Mantener snapshot original. |
| PreciosFrutasTests.test_sin_precio_muestra_pendiente_y_no_inventa_valor | Datos/fixture | No inventar precio; pendiente de fixture. |
| QRAsistenciaTests.test_codigo_revocado_inactivo_y_confirmacion_vencida_no_marcan | QR/seguridad | Mantener bloqueo; no relajar. |
| QRAsistenciaTests.test_correccion_manual_se_audita_y_se_envia_sin_perder_la_entrada | QR/offline/auditoría | Validación de dispositivo/Atlas pendiente. |
| QRAsistenciaTests.test_cosechero_ve_su_qr_en_el_panel_y_no_el_de_otro_trabajador | Seguridad/privacidad | Mantener aislamiento. |
| QRAsistenciaTests.test_encargado_puede_probar_entrada_y_salida_sin_contactar_atlas | Perfil antiguo/offline | No ampliar acceso del Encargado. |
| QRCosechasTests.test_confirmacion_vencida_y_trabajador_reasignado | QR/asignaciones | Mantener evidencia y revocación. |
| QRCosechasTests.test_cosechero_ve_su_qr_y_su_cosecha_sin_registrar_ni_ver_ajenas | QR/privacidad | Mantener consulta propia. |
| QRCosechasTests.test_encargado_registra_y_cosecha_tiene_qr_consultable | Perfil antiguo/fixture | No crear bypass de Encargado. |
| QRCosechasTests.test_error_de_transaccion_atlas_ofrece_reintentar_sin_exponer_conexion | Configuración/offline | Requiere Atlas controlado; no tocar secretos. |
| QRCosechasTests.test_historial_filtros_totales_y_correccion_auditada_solo_con_permiso | Seguridad/auditoría | Mantener auditoría obligatoria. |
| QRCosechasTests.test_no_permite_usar_confirmacion_de_asistencia_ni_otro_usuario | Seguridad | Mantener identidad inequívoca. |
| QRCosechasTests.test_nueva_fecha_cuartel_reutiliza_planillas_y_no_acepta_futuro_o_cero | Fixture/integración | Requiere datos de jornada válidos. |
| QRCosechasTests.test_permiso_qr_no_da_edicion_general_ni_asistencia | Seguridad | Mantener separación de permisos. |
| QRCosechasTests.test_planilla_cerrada_cantidades_y_campos_no_autorizados | Seguridad/planillas | Mantener inmutabilidad. |
| QRCosechasTests.test_prod_puede_identificar_cosechadores_de_otras_cuadrillas | Seguridad/aislamiento | Mantener alcance formal; no ampliar padrón. |
| QRCosechasTests.test_qr_aplica_precio_administrado_a_los_kilos | QR/precios | Requiere diagnóstico de fixture histórico. |
| QRCosechasTests.test_qr_cosecha_distinto_del_personal_y_sin_datos_personales | QR/privacidad | Mantener minimización de datos. |
| QRCosechasTests.test_reintento_no_duplica_y_rechaza_cambio_del_mismo_envio | Offline/idempotencia | Mantener idempotencia; pendiente de entorno. |
| QRCosechasTests.test_scope_asignado_y_codigo_firmado_revocado_o_inactivo | QR/seguridad | Mantener firma, alcance y revocación. |
| SesionTests.test_otras_cuentas_conservan_el_acceso_al_modo_offline | Offline/configuración | Requiere validación con dispositivo; no modificar Service Worker. |

Conclusión: no se encontró un identificador adicional en Fase 15. Los posibles problemas funcionales o de seguridad permanecen explícitamente pendientes cuando la evidencia no permite atribución segura.
