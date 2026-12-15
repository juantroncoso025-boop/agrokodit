"""Configuración de producción; exige secretos y hosts explícitos."""
import logging
import re
import traceback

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

class _RedactarSecretos(logging.Filter):
    """Evita que diagnÃ³sticos de terceros impriman credenciales o tokens."""

    _URI = re.compile(r'(mongodb(?:\+srv)?://)([^@\s]+)(@)', re.IGNORECASE)
    _PARAMETRO = re.compile(
        r'(?i)(\b(?:password|passwd|token|secret|api[_-]?key)\s*[=:]\s*)([^\s,;]+)',
    )

    def filter(self, record):
        mensaje = record.getMessage()
        mensaje = self._URI.sub(r'\1[REDACTED]\3', mensaje)
        mensaje = self._PARAMETRO.sub(r'\1[REDACTED]', mensaje)
        record.msg = mensaje
        record.args = ()
        if record.exc_info:
            traceback_text = ''.join(traceback.format_exception(*record.exc_info))
            record.exc_info = None
            record.exc_text = self._URI.sub(r'\1[REDACTED]\3', traceback_text)
            record.exc_text = self._PARAMETRO.sub(r'\1[REDACTED]', record.exc_text)
        return True


# Render recoge stderr del proceso web. Registrar únicamente la excepción y
# su contexto técnico permite diagnosticar errores 500 sin incluir POST,
# contraseñas, URI de MongoDB, cookies ni tokens.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'render_console': {
            'format': '{asctime} {levelname} {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'render_stderr': {
            'class': 'logging.StreamHandler',
            'stream': 'ext://sys.stderr',
            'formatter': 'render_console',
            'filters': ['redactar_secretos'],
        },
    },
    'filters': {
        'redactar_secretos': {
            '()': _RedactarSecretos,
        },
    },
    'loggers': {
        'django.request': {
            'handlers': ['render_stderr'],
            'level': 'ERROR',
            'propagate': False,
        },
        'django.server': {
            'handlers': ['render_stderr'],
            'level': 'ERROR',
            'propagate': False,
        },
        'pagina': {
            'handlers': ['render_stderr'],
            'level': 'ERROR',
            'propagate': False,
        },
        'pagina.auth': {
            'handlers': ['render_stderr'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
