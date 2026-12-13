"""Entorno de pruebas local: nunca ejecutar flush sobre el Atlas de producción."""
import os
os.environ['AGROKODIT_DATABASE_ENGINE'] = 'sqlite'
from .settings import *

# Permite exportar un respaldo consistente sin consultar la base en uso.
if os.environ.get('AGROKODIT_SQLITE_PATH'):
    DATABASES['default']['NAME'] = os.environ['AGROKODIT_SQLITE_PATH']
