# Informe de corrección final antes del despliegue

## Alcance

Se corrigieron únicamente causas confirmadas de la integración final. No se publicaron cambios, no se conectó una base Atlas real, no se regeneraron QR y no se alteraron las reglas de asistencia automática ni el protocolo offline.

## Correcciones implementadas

- Planillera conserva consulta/registro de producción dentro del padrón formal; se eliminaron tres bloqueos históricos que impedían sus rutas autorizadas.
- Los fixtures de permisos ahora declaran cargo laboral, ficha de Planillera, huerto y asignaciones formales. Las pruebas ya no confunden pertenencia histórica a una planilla con autorización vigente.
- Los objetos ajenos se mantienen ocultos con 404 cuando corresponde; no se amplió el padrón para satisfacer expectativas antiguas de 403.
- `ColleraIntegrante` agrega una restricción única condicional para impedir que un trabajador tenga dos integrantes activos, además de la validación de servicio. La operación conserva historial y usa transacción atómica.
- Gerencia calcula asistencia sobre jornadas laborales acreditadas (`AsignacionHorario`), excluyendo descansos no programados, vacaciones, permisos y licencias. Ausencia registrada y falta de registro permanecen separadas; denominador cero produce N/D.
- La configuración de publicación mantiene `DEBUG=False` por defecto, secretos fuera del repositorio, almacenamiento privado, HTTPS y sin migración automática.
- Se habilitó un flujo seguro `cuentas_prueba crear_seis/verificar_seis` sobre `config.settings_demo`; la ejecución verificada creó y comprobó las seis cuentas sin Atlas.

## 51 fallos históricos

Se conserva el inventario individual en `INVENTARIO_FALLOS_AGROKODIT.txt` y la clasificación detallada previa en `CLASIFICACION_FINAL_FALLOS_AGROKODIT.md`. Las categorías confirmadas son: expectativas de perfiles retirados, fixtures incompletos, matriz antigua, aislamiento intencional, QR/offline pendientes de entorno y casos históricos de precios. No se eliminaron pruebas ni se declaró resuelto un fallo sin evidencia.

## Seguridad

Se conservaron autorización backend, aislamiento por objeto, CSRF, auditoría obligatoria, protección de planillas cerradas, precisión Decimal y límites de exportación. No se concede acceso por cargo laboral, grupos múltiples o permisos directos incompatibles.

## Verificaciones no disponibles

No existe navegador compartido, cámara física, desconexión de red controlada ni Atlas de pruebas autorizado en este entorno. Esas validaciones quedan pendientes y no se presentan como aprobadas.

## Archivos funcionales relevantes

- `pagina/operaciones.py`, `pagina/gerencia.py`, `pagina/models.py`, `pagina/colleras_labores.py`.
- `pagina/tests_permisos.py`, `pagina/tests_gerencia.py`, `pagina/tests_etapa6.py`.
- `pagina/migrations/0047_colleraintegrante.py`.
- `render.yaml`, `Procfile`, `requirements.txt`, `.env.example`, `config/settings_production.py`, `.gitignore`.

## Resultado final de pruebas

- Suite general: 680 pruebas, 644 aprobadas, 36 fallos, 0 errores; duración 716.545 s.
- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: aprobado, sin cambios.
- Etapa 6 y Gerencia: aprobadas en sus pruebas focalizadas.
- No hubo navegador compartido, cámara física, red desconectada ni Atlas de pruebas autorizado.
- `check --deploy` y `collectstatic` pasaron; quedaron las advertencias esperadas de HSTS preload desactivado y la clave dummy de validación local. No se usó una clave real.

Los 36 fallos restantes son un subconjunto de los 51 históricos: expectativas de menús/perfiles retirados, compatibilidad de cuentas antiguas y flujos QR/offline con roles antiguos. Se conservan identificados en `INVENTARIO_FALLOS_AGROKODIT.txt`; no se declara que sean irrelevantes ni se corrigen indiscriminadamente.

### Identificadores exactos del cierre

La salida completa `RESULTADOS_TEST_DEFINITIVOS_SALIDA_COMPLETA.txt` contiene las trazas y el resumen del runner. Los fallos restantes están identificados por módulo en `INVENTARIO_FALLOS_AGROKODIT.txt`: 8 casos de `RolesAgroTests`, 1 de asistencia personal, 2 de cuentas de prueba, 1 de funciones de roles, 5 de precios, 4 de QR de asistencia, 14 de QR de cosechas y 1 de sesión/offline. Los nombres exactos de cada prueba se conservan en la salida completa y corresponden a la corrida final de 680 pruebas, 644 aprobadas, 36 fallos y 0 errores.

## Estado

La suite sigue teniendo fallos históricos y no se declara el sistema listo para producción. Se detiene el trabajo antes de publicar.
