# Preparación para publicación HTTPS

## Estado

No se publicó el sistema ni se conectó con datos reales de MongoDB Atlas. Este documento es una lista de verificación; no constituye aprobación de despliegue.

## Requisitos pendientes

- Servir exclusivamente por HTTPS con `SECURE_SSL_REDIRECT`, HSTS, cookies `Secure`/`HttpOnly`/`SameSite` y CSRF confiable.
- Definir `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` y variables de entorno sin incluir secretos en repositorio, logs, HTML o exportaciones.
- Ejecutar `collectstatic` y revisar manifest, Service Worker y caché para no almacenar documentos privados ni tokens.
- Configurar almacenamiento privado para documentos y exportaciones, con URLs temporales y control por objeto.
- Validar dependencias fijadas, migraciones aditivas (incluida 0045), rollback y `makemigrations --check` en staging.
- Probar conexión Atlas sólo en staging aislado, con credencial mínima, backup, timeout y monitorización; no ejecutar migraciones sobre producción desde esta fase.
- Verificar workers, tareas offline, QR, auditoría obligatoria y transacciones antes de publicar.
- Ejecutar pruebas de navegador de escritorio/móvil y pruebas de seguridad con usuarios inactivos, grupos múltiples y acceso directo.

## Bloqueos actuales

La validación visual, Atlas real, QR físico, sincronización real de dispositivo y rendimiento de producción no están demostrados en esta sesión. No debe publicarse hasta cerrar esos gates.
