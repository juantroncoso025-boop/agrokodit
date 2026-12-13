# Ingreso con RUT

Las cuentas nuevas se crean desde la administración con su RUT en lugar de un nombre de usuario. El RUT se almacena en el campo de identificación existente, sin puntos, con guion y con la letra K en mayúscula. No se cambió el modelo de usuarios ni se necesitan migraciones.

Se aceptan valores con puntos, sin puntos o sin guion, y se valida el dígito verificador mediante módulo 11. La normalización permite iniciar sesión con las distintas representaciones del mismo RUT y evita crear cuentas duplicadas desde la administración.

El formulario público, el login de la administración y los formularios de alta y edición utilizan la misma validación. Las cuentas conservan sus roles, permisos y contraseñas.

`pagina/static/cartelera/js/rut.js` da formato al escribir o pegar: `123456785` se muestra como `12345678-5`, elimina los puntos y convierte la letra K a mayúscula. Está conectado al login de la página, su modal y los formularios de administración. La validación definitiva continúa en Django.

Por solicitud del usuario, la cuenta existente `admin` mantiene ese identificador y su contraseña. Puede iniciar sesión escribiendo `admin` en el campo RUT. Para las demás cuentas nuevas se exige un RUT válido.

La validación es local y comprueba formato y dígito verificador. No verifica la identidad ni consulta la existencia del RUT en un registro externo. Los identificadores de las pruebas son datos de prueba.

Referencia del criterio de módulo 11: [validaciones del SII](https://www.sii.cl/declaraciones_juradas/ingreso_upload_f3500.html).
