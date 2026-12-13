# Resultados reales de AgroKODIT — 17 de noviembre de 2026

Se trabajó en el proyecto existente. Las diez cuentas locales ya existían: el generador confirmó **0 cuentas nuevas**, sin duplicarlas ni restablecer contraseñas. Se conservaron los cinco roles de acceso y su relación con los diez cargos laborales.

Se añadió la función básica que faltaba: **Bodega**, con registro y consulta de recepciones, producto, kilos, cajas, ubicación, responsable y observaciones. El acceso exige el permiso específico y una ficha activa de Encargado de bodega, o acceso Administrador. Los demás trabajadores reciben HTTP 403.

| Rol | Inicio de sesión | Panel | Permisos | Funciones |
|---|---|---|---|---|
| Cosechador | OK | OK | OK | OK: QR propio, historial, producción diaria/acumulada y asistencia; no edita kilos ni datos ajenos |
| Jefe de cuadrilla | OK | OK | OK | OK: equipo asignado, asistencia y producción; otra cuadrilla queda fuera de su alcance |
| Supervisor de campo | OK | OK | OK | OK: trabajadores supervisados, asistencia y producción filtrada por huerto y cuartel |
| Encargado de asistencia | OK | OK | OK | OK: identificación QR, entrada/salida, historial y rechazo de duplicados |
| Encargado de cosecha | OK | OK | OK | OK: registro, asociación al trabajador y consulta de kilos |
| Encargado de producción | OK | OK | OK | OK: escáner, identificación, registro de 120 kg de manzanas y consulta filtrada |
| Planillero | OK | OK | OK | OK: crea y revisa su planilla; no edita la planilla ajena |
| Encargado de bodega | OK | OK | OK | OK: registra y consulta recepciones; reenviar el mismo formulario no duplica |
| Operario agrícola | OK | OK | OK | OK: panel, ficha laboral y asistencia propia; funciones de gestión bloqueadas |
| Administrador | OK | OK | OK | OK: trabajadores, usuarios, roles, asistencia, cosechas, planillas, producción y bodega |

Los diez cierres de sesión HTTP también pasaron. Se utilizaron el formulario existente de RUT/contraseña, hashes de Django, middleware y CSRF; no se sustituyó el inicio de sesión. Se comprobaron menús y rechazos de paneles ajenos.

**Validación automatizada:** 177 pruebas Django aprobadas y 24 pruebas JavaScript aprobadas. Los controles de configuración y de migraciones no detectaron cambios pendientes en los modelos. Los códigos HTTP 400, 403, 404 y 409 de las pruebas negativas son resultados esperados, no errores de la ejecución.

**Atlas real: 12 comprobaciones aprobadas.** Se utilizó la conexión existente a `agrokodit`. La ejecución:

1. Creó usuarios sintéticos marcados con contraseña inutilizable; no copió las contraseñas locales a Atlas.
2. Generó el SVG por la ruta autenticada y lo decodificó con ZXing.
3. Registró y confirmó **120 kg de manzanas** mediante los endpoints de cosecha.
4. Reenvió la misma solicitud y comprobó que continuaba habiendo una sola cosecha.
5. Registró entrada y salida por QR, con historial y rechazo de una segunda entrada.
6. Rechazó QR falsos, revocados, trabajadores inactivos y usuarios sin permisos.
7. Guardó una recepción de bodega, también sin duplicados.
8. Finalizó el proceso Django que escribió los datos. Un proceso Django nuevo leyó los registros y consultó los 120 kg desde el historial del cosechador.
9. Retiró únicamente los IDs sintéticos creados en esa ejecución, tras comprobar sus marcas y que no pertenecían a los datos originales.
10. Comparó las huellas de los documentos anteriores: se conservaron sus valores y contraseñas.

Las colecciones utilizadas fueron `pagina_trabajador`, `pagina_cosecha`, `pagina_planilla`, `pagina_recepcionbodega` y sus historiales/comprobantes. La colección vigente de asistencia es **`asistencias`**, según el modelo existente; no se creó una colección duplicada con otro nombre.

Las pruebas funcionales locales se revirtieron al terminar; la demostración persistida en Atlas se limpió después de verificarla en el proceso nuevo. Las cuentas de prueba locales permanecen disponibles para uso manual. Se respetaron las cuentas que ya existían en Atlas, incluidas las copias ficticias de entregas anteriores; esta ejecución no cambió sus contraseñas.

**Fallidas:** ninguna al terminar. **Sin ejecutar:** prueba de cámara física y revisión visual en navegador, porque el entorno no dispone de apps ni navegadores conectados. La lectura automatizada del QR sí se ejecutó realmente y no depende de una cámara.

Para abrir las cuentas locales, ejecutar [iniciar_pruebas.cmd](iniciar_pruebas.cmd) y visitar `http://127.0.0.1:8001/`. Los RUT, contraseñas y comandos están en [CUENTAS_PRUEBA.md](CUENTAS_PRUEBA.md). No usar esas contraseñas en producción.

Para repetir las pruebas:

```powershell
.\.venv\Scripts\python.exe manage.py cuentas_prueba probar --settings=config.settings_demo
.\.venv\Scripts\python.exe manage.py test pagina --settings=config.settings_sqlite --noinput
node --test tests/*.test.cjs
.\.venv\Scripts\python.exe scripts/verificar_roles_atlas.py
```

Evidencias: [resultados de los diez perfiles](pruebas/informe_roles_local.json), [resultados y manifiesto de Atlas](pruebas/informe_atlas_roles.json) y [salida de las 177 pruebas Django](pruebas/pruebas_django_roles.log).
