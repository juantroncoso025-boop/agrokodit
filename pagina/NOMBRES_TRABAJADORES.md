# Nombres separados de trabajadores

El registro y la edición muestran RUT, primer nombre, segundo nombre, primer apellido, segundo apellido, teléfono y rol del trabajador, seguidos del correo y los demás campos existentes. El primer nombre y el primer apellido son obligatorios; los segundos son opcionales. Cada campo admite hasta 100 caracteres.

La lista, el historial, los selectores de asistencia y cosecha, la API y el modo sin conexión muestran el nombre completo, omitiendo los campos opcionales vacíos. La búsqueda de Trabajadores admite nombres, apellidos y RUT; varias palabras pueden coincidir con campos distintos. Conserva el filtro de rol, la paginación y la visibilidad de cada cuenta. La API admite `buscar` en `/api/v1/trabajadores/`.

## Conservación de datos

La migración `0006_nombres_separados` renombra `nombres` a `primer_nombre` y `apellidos` a `primer_apellido`, conservando su texto exacto, identificadores y relaciones. Los segundos campos empiezan vacíos. No divide automáticamente nombres compuestos como «María del Carmen» o apellidos como «De la Cruz»: pueden distribuirse manualmente al editar la ficha. La reversión reúne los segundos campos para no perder información.

Los pendientes y copias del modo sin conexión de la versión anterior siguen siendo compatibles. El servidor admite los nombres antiguos como formato de entrada para esos envíos y conserva su comprobación de duplicados. Los registros nuevos usan los cuatro campos. Cerrar las pestañas antiguas y volver a abrir permite instalar la actualización del service worker sin borrar pendientes.

El cambio no modifica la configuración de base de datos, el inicio de sesión ni los roles y permisos. Hay una migración equivalente en `mongo_migrations/pagina/0002_nombres_separados.py` para la configuración de Atlas existente; esta tarea solo aplicó la migración en la base local activa.

## Comprobación

```text
.venv/Scripts/python.exe manage.py test pagina --noinput
node --test tests/offline-worker.test.cjs tests/offline-store.test.cjs tests/nombres-trabajador.test.cjs
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=config.settings_sqlite
.venv/Scripts/python.exe manage.py check
```
