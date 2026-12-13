# Informe — Etapa 3 de reestructuración

## Alcance

Se integraron Cosechero, Planillera, Recursos Humanos y Jefe de cuadrilla con la centralización de seis perfiles. No se desarrollaron Administrador ni Gerencia, no se migraron cuentas y no se inició la Etapa 4.

## Implementación

- Planillera conserva el flujo de asistencia de trabajadores, cosechas, mi asistencia, capachos, kilos, bines, planillas, inicio/cierre y offline.
- `trabajadores_visibles()` y `registros_visibles()` limitan ahora la consulta genérica de Planillera al padrón autorizado de su huerto y asignaciones. Se añadió `view_asistencia` al perfil para consulta, sin añadir validación ni edición de asistencia.
- Cosechero mantiene sólo superficies personales y no recibe permisos de registro.
- RR. HH. mantiene sus ocho módulos y sus documentos/historiales privados.
- Jefe mantiene alcance por cuadrilla formal, responsable activo y evidencia existente; sus escrituras se limitan a tareas/incidencias ya desarrolladas.
- Los roles antiguos y rutas históricas se conservan por compatibilidad, pero no funcionan como bypass de autorización.

## Asistencia automática protegida

La prueba integral confirmó que iniciar sesión, iniciar jornada o identificar un QR no crea asistencia. La asistencia se genera sólo después de una entrega de producción confirmada; se conservaron estados, origen, auditoría, idempotencia y rollback. No se modificaron QR permanentes, horas offline ni salidas automáticas.

## Pruebas nuevas

Se creó [`pagina/tests_reestructuracion_etapa3.py`](./pagina/tests_reestructuracion_etapa3.py) con 10 pruebas de aislamiento, perfiles, rutas antiguas, producción, asistencia automática, QR, offline, auditoría y privacidad. Resultado: **10/10 aprobadas**.

## Resultados de regresión

- `manage.py check`: aprobado.
- `makemigrations --check --dry-run`: aprobado antes de la suite final; no se añadieron modelos.
- RR. HH., Cosechero, Planillera, offline e integración Fase 9: **213/213**.
- Bodega: **5/5**.
- Fases 1–8: **56/56**; con `tests_roles_acceso`: **59/59**.
- Todas las fases disponibles del Jefe incluida Fase 9: **64/64**.
- Etapa 2: **7/7**.
- Suite final: **507 descubiertas, 456 aprobadas, 51 fallos y 0 errores**.

La referencia anterior 497/447/50/0 no incluía las 10 pruebas nuevas. El inventario actual contiene 51 fallos; los informes anteriores no contienen el inventario completo de los 50 IDs, por lo que no se afirma coincidencia individual. El incremento neto de un fallo requiere análisis posterior; no se corrigió de forma indiscriminada.

La causa funcional confirmada de Etapa 3 fue el alcance genérico de `trabajadores_visibles()` para Planillera: devolvía el padrón completo y `registros_visibles()` no aplicaba su padrón a Asistencia. Se corrigió únicamente ese alcance, sin ampliar el padrón autorizado. La corrección está cubierta por las 10 pruebas de integración y no produjo fallos en las 213 pruebas de RR. HH. e integraciones. Al no existir el inventario histórico completo, no puede demostrarse cuál identificador concreto es el fallo adicional; no se declara una corrección inexistente ni se modifican expectativas históricas.

## Estado de los perfiles

- **Cosechero: aprobado con observaciones.** Las pruebas específicas pasan; quedan fallos históricos de paneles/QR/precios.
- **Planillera: aprobado con observaciones.** El padrón está acotado y las reglas de producción pasan; permanecen expectativas históricas de permisos y nomenclatura.
- **Recursos Humanos: aprobado.** El lote de 213 pruebas pasa completo.
- **Jefe de cuadrilla: aprobado con observaciones.** Las fases disponibles y las pruebas integrales pasan; la suite general conserva fallos históricos.

## Restricciones y pendientes

- No se modificaron datos reales, Atlas, QR permanentes, asistencia automática, producción, planillas, inventario, precios históricos, precisión Decimal ni sincronización offline.
- No se eliminaron perfiles, grupos, usuarios ni historiales.
- No se implementó transferencia administrativa de tareas/incidencias abiertas.
- Quedan pendientes revisión individual de los 51 fallos, pruebas visuales de navegador, QR físico y Atlas real.

Archivos y resultados completos: [`RESULTADOS_TEST_REESTRUCTURACION_ETAPA_3.txt`](./RESULTADOS_TEST_REESTRUCTURACION_ETAPA_3.txt) e [`INVENTARIO_FALLOS_REESTRUCTURACION.txt`](./INVENTARIO_FALLOS_REESTRUCTURACION.txt).

## Inventario consolidado de Etapas 2 y 3

Etapa 2 centralizó roles y rutas en `pagina/roles.py`, `pagina/views.py`, `pagina/urls.py`, `pagina/acceso.py`, `pagina/operaciones.py` y `pagina/admin.py`; añadió la configuración CSRF en `config/settings.py` y la suite `pagina/tests_reestructuracion_etapa2.py`. La corrección final de Etapa 2 también actualizó `pagina/tests_eliminar_trabajador.py` y `pagina/tests_qr_asistencia.py` para usar la cookie CSRF configurada y el entorno de sincronización QR aislado.

Etapa 3 modificó `pagina/roles.py`, `pagina/acceso.py` y añadió `pagina/tests_reestructuracion_etapa3.py`; actualizó matrices, plan, inventario e informes. No se modificaron migraciones, datos, Atlas, QR permanentes, asistencia automática, producción, planillas, inventario ni sincronización offline.
