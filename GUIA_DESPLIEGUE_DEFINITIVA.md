# Guía de despliegue definitiva (sin publicar)

## 1. Preparación local

```powershell
git status
& .venv\Scripts\python.exe manage.py check --deploy --settings=config.settings_production
& .venv\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.settings_sqlite
& .venv\Scripts\python.exe manage.py collectstatic --noinput --settings=config.settings_production
```

Configurar primero una base Atlas aislada de pruebas. No ejecutar `migrate` contra la base real ni copiar documentos privados.

## 2. Publicar el repositorio en GitHub

Reemplazar únicamente la URL del repositorio por una URL propia; nunca incluir secretos:

```powershell
git init
git branch -M main
git remote add origin https://github.com/ORGANIZACION/REPOSITORIO.git
git add .
git commit -m "Preparar AgroKODIT para despliegue"
git push -u origin main
```

Verificar antes de `git add` que `.env`, `media/`, `staticfiles/`, SQLite y credenciales no estén incluidos.

## 3. Render

Crear un Web Service desde el repositorio y conservar el `render.yaml`. Usar:

```text
Build command: pip install -r requirements.txt && python manage.py collectstatic --noinput --settings=config.settings_production
Start command: gunicorn config.wsgi:application --workers 2 --timeout 120
```

Variables obligatorias:

```text
DJANGO_SETTINGS_MODULE=config.settings_production
AGROKODIT_SECRET_KEY=<secreto largo aleatorio generado en Render>
AGROKODIT_DEBUG=false
AGROKODIT_ALLOWED_HOSTS=<host.onrender.com,dominio propio si existe>
AGROKODIT_CSRF_TRUSTED_ORIGINS=https://<host.onrender.com>,https://<dominio propio si existe>
AGROKODIT_DATABASE_ENGINE=atlas
AGROKODIT_MONGODB_URI=<URI privada de la base Atlas aislada autorizada>
AGROKODIT_MONGODB_DATABASE=<base aislada>
```

## 4. Verificación posterior

Validar HTTPS, cookies seguras, CSRF, archivos estáticos, almacenamiento privado de documentos, permisos de cámara QR y sincronización offline en un entorno de prueba. El despliegue no debe ejecutar migraciones automáticamente ni modificar Atlas real. Resolver primero los fallos críticos y repetir la suite completa.

## 5. Base demo aislada y seis cuentas

El comando está bloqueado a `config.settings_demo`, SQLite, `DEBUG=True`, Atlas deshabilitado y una ruta fija bajo `pruebas/`. No adopta cuentas ni fichas existentes y usa un grupo marcador sin permisos.

```powershell
& .venv\Scripts\python.exe manage.py migrate --noinput --settings=config.settings_demo
& .venv\Scripts\python.exe manage.py cuentas_prueba crear_seis --settings=config.settings_demo
& .venv\Scripts\python.exe manage.py cuentas_prueba verificar_seis --settings=config.settings_demo
```

Las credenciales demo sólo están definidas en el entorno local de pruebas; no se copian a Render ni a GitHub. Para eliminar únicamente las cuentas ficticias creadas por el comando, usar la operación existente `eliminar` después de verificar que la base sea la demo aislada.
