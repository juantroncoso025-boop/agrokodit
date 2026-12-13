# Informe de asistencia automática: Cosechero y Planillera

Fecha: 2026-12-10  
Base de validación: SQLite aislada de pruebas. No se modificaron datos reales.

## Funcionalidades implementadas

- Se conservó el servicio central `guardar_produccion()` para que la asistencia no se duplique ni separe de la confirmación de producción.
- El primer capacho válido confirmado por QR genera asistencia automática del cosechero.
- El primer capacho válido confirmado por lista también genera asistencia del cosechero.
- Un primer capacho QR genera además la asistencia personal de la planillera autenticada.
- Diez capachos válidos acumulados durante el día generan la asistencia de respaldo de la planillera.
- Nueve capachos no activan el respaldo.
- Se contabiliza la suma real de cantidades aceptadas por el servidor, no solicitudes recibidas.
- Reintentos idempotentes mediante `OperacionOffline` no generan entregas ni asistencias duplicadas.
- La fecha y hora de asistencia provienen de `registrada_en`, incluida la sincronización offline.
- Se conserva el origen de la asistencia: manual, QR de asistencia, automático por producción u offline.
- Se conserva la relación con la entrega de capacho mediante `origen_produccion_id`.
- Las asistencias aparecen en las consultas de Recursos Humanos y en los calendarios existentes.

## Protección de datos y reglas de seguridad

- Iniciar sesión no genera asistencia.
- Iniciar una jornada de producción no genera asistencia.
- Identificar un QR sin confirmar producción no genera asistencia.
- QR inválidos, trabajadores no autorizados, capachos rechazados y solicitudes duplicadas no generan nuevas asistencias.
- La planillera se identifica exclusivamente mediante el usuario autenticado y su ficha laboral asociada.
- Una planillera no puede crear asistencia para otra planillera.
- Se mantiene una asistencia única por trabajador y fecha.
- Los estados `Atrasado`, `Presente` y `Permiso` existentes no se reemplazan automáticamente.
- Una asistencia con modificación manual (`actualizada_por`) no se sobrescribe por producción automática.
- No se inventan horas de salida ni se validan oficialmente asistencias de forma automática.
- Los fallos de auditoría obligatoria provocan rollback de entrega, producción, historial y asistencias.

## Funcionamiento online y offline

El flujo online por QR y el registro por lista llaman al mismo servicio central de producción. El flujo offline llama a `guardar_offline()`, que vuelve a validar trabajador, planilla, fecha, responsable y permisos antes de confirmar.

La operación offline conserva el identificador y la huella originales. Un reintento devuelve el resultado existente sin volver a crear registros. La asistencia queda con origen `offline` y conserva la hora original de la operación.

La interfaz offline existente continúa mostrando operaciones pendientes; la confirmación de asistencia solo ocurre después de que el servidor acepta el capacho.

## Archivos modificados y creados

- [pagina/capachos.py](./pagina/capachos.py): asistencia del cosechero, asistencia personal de planillera, umbral de diez capachos, origen y transacción.
- [pagina/asistencias_atlas.py](./pagina/asistencias_atlas.py): historial y documento Atlas incluyen origen y referencia de producción.
- [pagina/recursos_humanos_asistencia.py](./pagina/recursos_humanos_asistencia.py): la consulta de RR. HH. carga también registros sin filtros.
- [pagina/models.py](./pagina/models.py): campos `Asistencia.origen` y `Asistencia.origen_produccion_id`.
- [pagina/planillero_cosechas.py](./pagina/planillero_cosechas.py): el registro por lista marca el origen de producción.
- [pagina/migrations/0030_asistencia_origen_asistencia_origen_produccion_id.py](./pagina/migrations/0030_asistencia_origen_asistencia_origen_produccion_id.py): migración aditiva.
- [pagina/tests_asistencia_automatica.py](./pagina/tests_asistencia_automatica.py): 10 pruebas específicas.

No se modificaron permisos, QR permanentes, contratos, asignaciones, documentación ni datos reales.

## Resultados de pruebas

Con `AGROKODIT_DATABASE_ENGINE=sqlite`:

| Validación | Resultado |
|---|---:|
| Suite de automatización nueva | 10/10 |
| Cosechero, Planillera y capachos existentes | 41/41 |
| Offline existente | incluido en lote, aprobado |
| Recursos Humanos Fases 1–5 | incluido en lote, aprobado |
| Lote final combinado sin precios | 172/172 |
| `manage.py check` | aprobado |
| `makemigrations --check --dry-run` | aprobado |
| Diagnósticos Pylance en archivos modificados | sin errores |

También se ejecutó un lote ampliado que incluía `tests_precios_frutas`; presentó 5 fallos 403 ya observados anteriormente y fuera del alcance de esta modificación. No se tocó el módulo de precios para ocultarlos o corregirlos.

MongoDB Atlas no se pudo probar: la resolución DNS/SRV continúa expirando. La limitación no afecta la validación aislada SQLite, pero debe verificarse en un entorno con DNS operativo antes de desplegar.

## Instrucciones de prueba manual

1. Usar una base de pruebas y una cuenta Planillero con ficha laboral asociada y huerto autorizado.
2. Iniciar una jornada de producción sin registrar asistencia; verificar que no aparece asistencia.
3. Identificar un cosechero por QR sin confirmar producción; verificar que no aparece asistencia.
4. Confirmar el primer capacho; verificar la asistencia del cosechero y de la planillera con la hora de la actividad.
5. Registrar nueve capachos válidos y verificar que no se activa el respaldo de diez.
6. Registrar el décimo capacho y verificar la asistencia de respaldo de la planillera.
7. Reenviar la misma solicitud offline y comprobar que no aumenta el número de entregas ni asistencias.
8. Consultar la asistencia desde Recursos Humanos y desde el calendario personal.
9. Crear una corrección manual autorizada y confirmar que la siguiente producción no la sobrescribe.
10. Simular un fallo de auditoría en pruebas y confirmar que no queda producción ni asistencia parcial.
