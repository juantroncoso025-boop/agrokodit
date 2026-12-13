"""Cuentas ficticias en una base separada, sin acceso a servicios externos."""
from .settings_sqlite import *

DEBUG = True
RAIZ_CUENTAS_PRUEBA = BASE_DIR / 'pruebas'
RAIZ_CUENTAS_PRUEBA.mkdir(exist_ok=True)
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                         'NAME': RAIZ_CUENTAS_PRUEBA / 'cuentas_prueba.sqlite3'}}
CUENTAS_PRUEBA_PERMITIDAS = True
ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]', 'testserver']
SESSION_COOKIE_NAME = 'agrokodit_demo_session'
CSRF_COOKIE_NAME = 'agrokodit_demo_csrf'
ATLAS_DESHABILITADO = True
SINCRONIZAR_ASISTENCIAS_ATLAS = False
EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
PASSWORD_RESET_EMAIL_ENABLED = False
