"""Configuración de producción; exige secretos y hosts explícitos."""
from django.core.exceptions import ImproperlyConfigured

from .settings import *


def _lista(nombre):
    return [item.strip() for item in os.environ.get(nombre, '').split(',') if item.strip()]


SECRET_KEY = os.environ.get('AGROKODIT_SECRET_KEY', '').strip()
if not SECRET_KEY or SECRET_KEY.startswith('django-insecure-'):
    raise ImproperlyConfigured('AGROKODIT_SECRET_KEY debe configurarse fuera del repositorio.')
DEBUG = os.environ.get('AGROKODIT_DEBUG', 'false').lower() in {'1', 'true', 'yes'}
ALLOWED_HOSTS = _lista('AGROKODIT_ALLOWED_HOSTS')
CSRF_TRUSTED_ORIGINS = _lista('AGROKODIT_CSRF_TRUSTED_ORIGINS')
if not ALLOWED_HOSTS or not CSRF_TRUSTED_ORIGINS:
    raise ImproperlyConfigured('Configura AGROKODIT_ALLOWED_HOSTS y AGROKODIT_CSRF_TRUSTED_ORIGINS.')

STATIC_ROOT = BASE_DIR / 'staticfiles'
MIDDLEWARE = [MIDDLEWARE[0], 'whitenoise.middleware.WhiteNoiseMiddleware', *MIDDLEWARE[1:]]
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False
