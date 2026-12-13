# Informe final — Recursos Humanos AgroKODIT

Fecha: 10/12/2026  
Alcance: evaluación y estabilización de las Fases 1 a 9. No se inició otro rol.

## Resumen ejecutivo

El lote específico de Recursos Humanos, asistencia automática, Cosechero, Planillera y offline terminó con **213/213 pruebas aprobadas** sobre SQLite aislada. La suite general del proyecto ejecutó 423 pruebas y terminó con **370 aprobadas, 52 fallos y 1 error**, todos fuera del lote específico de Recursos Humanos.

El estado de Recursos Humanos es **apto para continuar en entorno de pruebas**, pero **no se declara listo para producción** porque Atlas no pudo resolver DNS/SRV, no se ejecutaron pruebas visuales Playwright y la suite general mantiene fallos históricos y un error funcional de Bodega fuera del alcance autorizado.

## Estado por módulo

| Módulo | Estado | Evidencia y límites |
|---|---|---|
| Trabajadores | Aprobada | Suite RR. HH. y pruebas de permisos; registro, edición, filtros, activación, QR/historial y restricciones backend. |
| Asistencia | Aprobada | Pruebas de RR. HH., asistencia automática, correcciones, calendario, duplicados y separación Ausente/Sin registro. |
| Asignaciones | Aprobada | 26 pruebas previas, historial, motivos, asignación múltiple, responsables y protección de jornadas abiertas. |
| Contratos | Aprobada | 26 pruebas previas, tipos, vencimientos, anexos, documentos privados, auditoría y rollback. |
| Jornadas laborales | Aprobada | 19 pruebas previas, horarios, turnos, descansos, jornadas nocturnas, asignaciones múltiples y permisos/licencias. |
| Documentación | Aprobada | 11 pruebas específicas, validación PDF interna, imágenes, versiones, archivado, privacidad y rollback. Limitación antimalware documentada. |
| Reportes | Aprobada | 12 pruebas específicas, 16 reportes, filtros, gráficos, exportaciones y auditoría. |
| Historial | Aprobada | 12 pruebas finales: historiales integrados, filtros laborales, actividad reciente, ficha individual, privacidad y exportación. |

## Correcciones realizadas en Fase 9

- Filtros de Historial por rol laboral, huerto, cuadrilla y planillera.
- Indicadores de actividad de los últimos 30 días y actividad por módulo.
- Acceso directo al historial individual desde la ficha del trabajador.
- Suite de integración aislada para asistencia automática, reportes e historial.
- Confirmación de que la exportación de Historial convierte cambios protegidos a texto para XLSX sin exponer estructuras sensibles ni romper la descarga.

No se modificaron QR, producción, capachos, kilos, bines, planillas, sincronización offline ni reglas de asistencia automática.

## Seguridad y permisos

El Historial utiliza `pagina.consultar_historial_rrhh`, restringido a Administrador y Recursos Humanos. No existen endpoints de edición o eliminación. Se bloquean URLs directas de otros roles, exportaciones no autorizadas y acceso a auditoría administrativa global.

Los valores históricos filtran remuneraciones, credenciales, tokens, documentos, archivos y diagnósticos. Las exportaciones se generan en memoria, son privadas y requieren auditoría obligatoria.

## Integración entre roles

La suite de integración Fase 9 verificó en base aislada la generación de asistencia automática por producción, la referencia de origen, la consulta desde Reportes e Historial, la idempotencia básica y las restricciones de Recursos Humanos. Las suites anteriores cubren los flujos QR, primer capacho, umbral de diez capachos, offline y Planillera.

No se validó Atlas ni dispositivos reales; por tanto, la integración productiva continúa pendiente.

## Interfaz

| Evaluación | Estado |
|---|---|
| Rutas y plantillas del panel RR. HH. | Parcialmente verificada mediante pruebas Django |
| Formularios, filtros, paginación y descargas | Verificados por pruebas automatizadas focalizadas |
| Tema claro/oscuro y responsive | No ejecutado visualmente |
| Móvil y escritorio con Playwright | No ejecutado: no había navegador compartido |
| Errores JavaScript y enlaces rotos | Pendiente de prueba visual |

## Suite general y problemas históricos

La suite completa del proyecto terminó con 52 fallos y 1 error. El error observado corresponde a Bodega: serialización directa de `Decimal` en JSON al registrar una recepción. Está fuera del alcance autorizado y no fue modificado.

Los fallos restantes se concentran en expectativas históricas de paneles de roles, sesiones offline y permisos/QR de cosecha. Se clasifican como **pruebas históricas incompatibles o problemas de configuración de prueba**, pendientes de investigación separada. No se alteraron pruebas antiguas para ocultarlos.

## Atlas MongoDB

El ping usando la configuración existente falló por `pymongo.errors.ConfigurationError`: expiró la resolución SRV DNS en los servidores configurados. No se expusieron credenciales, no se sustituyó Atlas y no se modificaron datos reales.

## Porcentaje de aprobación

- Alcance Recursos Humanos y sus integraciones: **213/213 = 100%**.
- Suite general del proyecto: **370/423 = 87,47%**.
- Interfaz visual: no se calcula porcentaje porque Playwright no fue ejecutado.

## Archivos principales modificados

- [historial_rrhh.py](./pagina/historial_rrhh.py)
- [tests_recursos_humanos_historial.py](./pagina/tests_recursos_humanos_historial.py)
- [tests_integracion_fase9.py](./pagina/tests_integracion_fase9.py)
- [recursos_humanos_historial.html](./pagina/templates/pagina/recursos_humanos_historial.html)
- [ficha_trabajador.html](./pagina/templates/pagina/ficha_trabajador.html)
- [models.py](./pagina/models.py), [roles.py](./pagina/roles.py), [urls.py](./pagina/urls.py)
- [RESULTADOS_TEST_FASE_9.txt](./RESULTADOS_TEST_FASE_9.txt)

## Pruebas manuales pendientes

1. Ejecutar Playwright en escritorio y móvil.
2. Verificar tema claro/oscuro y ausencia de errores JavaScript.
3. Confirmar enlaces y descargas en navegador real.
4. Ejecutar el flujo completo con Atlas disponible.
5. Investigar por separado el error de Bodega y los 52 fallos generales.

## Conclusión

Recursos Humanos queda **estable y aprobado en el entorno aislado para sus 213 pruebas específicas**, con limitaciones explícitas de Atlas, interfaz visual y suite general. Las funcionalidades no probadas visualmente o contra producción no se declaran aprobadas.
