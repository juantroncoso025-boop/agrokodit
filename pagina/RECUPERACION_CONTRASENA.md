# Recuperación de contraseña de AgroKODIT

La recuperación usa las vistas, formularios y tokens nativos de Django. No requiere migraciones ni modifica la autenticación con RUT.

## Estado de la configuración

En la revisión inicial no había cuentas con correo electrónico registrado ni un servidor SMTP configurado. No se modificaron usuarios, correos, contraseñas o permisos y no se enviaron mensajes reales.

Sin servidor y remitente configurados, la página muestra que la recuperación no está disponible y deshabilita «Enviar solicitud». El servidor también bloquea las solicitudes manuales: no genera correos de prueba ni muestra enlaces de recuperación en pantalla o en consola.

## Habilitar el envío real

1. En **Usuarios y roles**, editar la cuenta y registrar su correo electrónico real en el campo **Correo electrónico** del usuario de Django. Confirmar que pertenece a esa persona. El campo `Trabajador.email` es independiente y no se copia automáticamente a la cuenta.
2. Obtener del proveedor el servidor SMTP, puerto, credenciales y remitente autorizado.
3. Configurar estas variables de entorno en el mismo proceso que inicia Django y reiniciar el servidor:

| Variable | Valor que debe configurar el responsable |
| --- | --- |
| `AGROKODIT_EMAIL_HOST` | Servidor SMTP del proveedor. |
| `AGROKODIT_EMAIL_PORT` | Puerto SMTP, por defecto `587`. |
| `AGROKODIT_EMAIL_USER` | Usuario de autenticación SMTP. |
| `AGROKODIT_EMAIL_PASSWORD` | Contraseña SMTP o credencial de aplicación del proveedor. |
| `AGROKODIT_FROM_EMAIL` | Correo remitente autorizado. Si se omite, se utiliza el usuario SMTP. |
| `AGROKODIT_EMAIL_USE_TLS` | `1` para STARTTLS; por defecto `1` salvo que se habilite SSL. |
| `AGROKODIT_EMAIL_USE_SSL` | `1` para TLS implícito; por defecto `0`. |

No habilitar TLS y SSL simultáneamente. Para un proveedor que indique el puerto 465 con TLS implícito, configurar el puerto `465`, SSL `1` y TLS `0`.

Ejemplo en PowerShell, reemplazando los marcadores con los datos del proveedor:

```powershell
$env:AGROKODIT_EMAIL_HOST = '<servidor SMTP>'
$env:AGROKODIT_EMAIL_PORT = '587'
$env:AGROKODIT_EMAIL_USER = '<usuario SMTP>'
$env:AGROKODIT_FROM_EMAIL = '<correo remitente autorizado>'
$env:AGROKODIT_EMAIL_USE_TLS = '1'
$env:AGROKODIT_EMAIL_USE_SSL = '0'
$claveSmtpAgrokodit = Read-Host 'Contraseña SMTP' -AsSecureString
$env:AGROKODIT_EMAIL_PASSWORD = [System.Net.NetworkCredential]::new('', $claveSmtpAgrokodit).Password
python manage.py runserver
```

Las variables se leen del entorno del proceso; crear un archivo `.env` por sí solo no las carga. No guardar credenciales en el código, en este documento ni en el repositorio.

## Funcionamiento

- Solicitud: `/recuperar-contrasena/`.
- Si el correo corresponde a una cuenta activa con contraseña utilizable, Django envía un enlace firmado al correo registrado del usuario.
- La página de confirmación muestra el mismo mensaje para correos registrados y no registrados. Tampoco informa si una cuenta está inactiva.
- Los enlaces vencen en **una hora** (`PASSWORD_RESET_TIMEOUT = 3600`) y dejan de ser válidos al cambiar la contraseña. La vista de confirmación retira el token de la URL antes de mostrar el formulario.
- La contraseña nueva debe confirmarse y superar los validadores existentes de Django. Se guarda mediante el sistema de hashes de Django.
- No se inicia sesión automáticamente después del cambio. El usuario vuelve a ingresar con su RUT y contraseña nueva.
- Un error de transporte SMTP registra un aviso genérico en el servidor, sin correos, contraseñas ni tokens, y conserva la misma respuesta pública para no revelar cuentas existentes. Ese aviso requiere revisar la configuración y los registros del proveedor.

En un despliegue público, servir el sitio por HTTPS y configurar los hosts permitidos y el proxy HTTPS correctamente. El dominio y el protocolo del enlace provienen de la solicitud validada por Django. No se cambió la configuración existente de despliegue.

## Verificación sin envíos externos

```powershell
python manage.py test pagina.tests_recuperacion
```

Las pruebas usan una base de datos temporal y el backend de correo en memoria de Django. Verifican el cambio completo de contraseña, ingreso posterior con RUT, vencimiento, reutilización, validación, CSRF, respuestas genéricas y bloqueo cuando falta configurar el correo. No envían mensajes ni cambian contraseñas de las cuentas reales.

Referencias: [autenticación y recuperación de Django 3.2](https://docs.djangoproject.com/en/3.2/topics/auth/default/), [configuración de correo](https://docs.djangoproject.com/en/3.2/topics/email/), [PASSWORD_RESET_TIMEOUT](https://docs.djangoproject.com/en/3.2/ref/settings/#password-reset-timeout).
