# Guía de despliegue AgroKODIT

## Preparación

1. Crear un entorno Python 3.11 compatible.
2. Instalar `requirements.txt`.
3. Configurar variables desde `.env.example` en el proveedor; no subir `.env`.
4. Usar `DJANGO_SETTINGS_MODULE=config.settings_production`.
5. Definir `AGROKODIT_SECRET_KEY`, `AGROKODIT_ALLOWED_HOSTS` y `AGROKODIT_CSRF_TRUSTED_ORIGINS` con HTTPS.
6. Configurar almacenamiento privado persistente para documentos.
7. Verificar una base Atlas de pruebas aislada antes de cualquier migración autorizada.
8. Ejecutar `python manage.py check --deploy` y las pruebas completas.

## Render

`render.yaml` y `Procfile` preparan Gunicorn y archivos estáticos. El servicio no ejecuta migraciones automáticamente; deben revisarse y aprobarse por separado. Atlas exige URI y nombre de base como secretos del entorno.

## Controles

No publicar mientras existan fallos críticos sin resolver. Mantener HTTPS, cookies seguras, CSRF, backups, logs sin secretos y almacenamiento privado. La cámara QR requiere HTTPS y permisos del navegador; offline debe validarse en un dispositivo real.
