# AgroKODIT en el celular sin conexión

El acceso está en **Usar sin conexión**, al pie de las páginas, o en `/sin-conexion/`.

La cuenta `22222222-2` utiliza su panel con conexión: no muestra ese enlace, el login no la devuelve al documento offline y `/sin-conexion/` la redirige a `/panel/`. Su navegador conserva esta preferencia para no sustituir su panel por la pantalla pública sin conexión. No se modifican sus roles ni se borra la cola local existente.

## Primera preparación

1. Publicar Django en una dirección **HTTPS** accesible desde el celular. El proyecto actualmente corre en `127.0.0.1:8000`: esa dirección solo sirve en el computador que ejecuta Django. El código no publica el servidor ni cambia su acceso a la red.
2. En el celular, abrir esa dirección e iniciar sesión con la cuenta habitual.
3. Entrar en **Usar sin conexión** y pulsar **Preparar / actualizar este dispositivo**. Esperar la confirmación: guarda los recursos de la aplicación y descarga los registros que esa cuenta puede consultar.
4. Instalar AgroKODIT desde el navegador. En Android: **Instalar AgroKODIT** o **Instalar aplicación**. En iPhone, usar Safari: **Compartir → Añadir a pantalla de inicio**. Preparar también la aplicación instalada antes de desconectarse, porque el almacenamiento puede variar entre el navegador y la aplicación instalada.
5. Probar en ese celular: cerrar la aplicación, activar modo avión y abrirla de nuevo. Verificar la consulta de registros y crear un registro de prueba acordado antes de usarla en una jornada real.

## Durante la jornada

- Se pueden consultar y buscar los trabajadores, asistencias, cosechas y planillas descargados, según los permisos de la cuenta.
- Se pueden crear registros nuevos en los módulos que la cuenta tiene autorizados. El rol laboral del trabajador solo lo puede asignar otro administrador autorizado y no concede permisos de acceso.
- Se pueden usar trabajadores y planillas creados en el mismo dispositivo para registrar asistencia y cosecha antes de sincronizar.
- Cada registro nuevo queda marcado **Pendiente de sincronizar**. Todavía no forma parte de la base de datos del servidor.
- Las ediciones de registros ya sincronizados, la validación de asistencia, las cuentas, los permisos y la recuperación de contraseñas mantienen su funcionamiento con conexión.

## Al recuperar conexión

1. El servidor debe estar disponible. Si sigue funcionando en el computador, ese equipo debe estar encendido y accesible; con alojamiento HTTPS independiente no se necesita mantener el computador encendido.
2. Abrir la aplicación y, si la sesión venció, iniciar sesión con **la misma cuenta**.
3. Pulsar **Sincronizar pendientes**. Se envían en orden y Django vuelve a comprobar permisos, RUT, fechas, duplicados y estado de las planillas.
4. Si un registro necesita cambios, queda guardado en la lista con el motivo y el botón **Corregir**. Los demás envíos válidos pueden continuar. Un fallo de red conserva los envíos aún no confirmados; repetir la sincronización no crea duplicados.
5. Usar **Preparar / actualizar** antes de otra jornada para descargar las novedades del servidor.

## Almacenamiento y sesiones

Los recursos públicos se guardan con un service worker; los registros y la cola se guardan en IndexedDB, dentro de ese navegador/dispositivo. No se guardan contraseñas ni tokens CSRF en la copia local. El HTML autenticado y las respuestas de la API no se guardan en Cache Storage.

Preparar únicamente un dispositivo de uso autorizado: la consulta desconectada utiliza el último perfil preparado porque no puede validar una sesión contra un servidor inaccesible. Cerrar sesión o abrir páginas con otra cuenta bloquea la copia local; la cola permanece para recuperarla con su cuenta original. Los permisos siempre se revalidan en el servidor al descargar o sincronizar. No se puede comenzar una sesión nueva sin conexión.

No borrar los datos del navegador, desinstalar la aplicación ni usar **Borrar datos del dispositivo** mientras haya pendientes. El navegador puede eliminar almacenamiento por falta de espacio; se solicita almacenamiento persistente cuando está disponible, pero conviene sincronizar al terminar la jornada.

## Cambios técnicos y comprobación

- Migración `0005_operacion_offline`: agrega comprobantes de sincronización con UUID y huella del envío. No altera registros agrícolas ni permisos existentes.
- API de descarga y sincronización: sesión y permisos de Django, protección CSRF, transacciones y formularios operativos existentes.
- El documento público y sus recursos tienen una versión de caché calculada a partir de su contenido. El service worker actualizado se activa después de completar la descarga anónima de los recursos públicos; la cola de IndexedDB se conserva. Las navegaciones consultan primero al servidor, también en `/sin-conexion/`, para respetar las redirecciones de cada cuenta. Una respuesta lenta no se corta a los cinco segundos y los errores HTTP reales no se reemplazan por el documento offline.
- Para probar en el computador se admite `http://127.0.0.1:8000/sin-conexion/`, porque el navegador considera seguro su propio localhost. En un celular, `http://IP-del-computador:8000` no cumple el requisito para instalar el service worker; se necesita HTTPS.

Validaciones automatizadas:

```text
python manage.py test pagina
node --test tests/offline-worker.test.cjs tests/offline-store.test.cjs
python manage.py check
```

Antes de publicarlo, realizar la configuración habitual de despliegue de Django para el proveedor y dominio elegidos. Esta entrega no contrata alojamiento, no publica datos y no modifica roles ni contraseñas.
