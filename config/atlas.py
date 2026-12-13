"""Conexión privada a Atlas para la capa de datos de la API.

Crear el cliente no cambia la base de datos de Django ni migra registros.
"""
import os
import re
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from .variables import variable


def configuracion(raiz=None):
    raiz = raiz if raiz is not None else settings.BASE_DIR
    uri = variable(raiz, 'AGROKODIT_MONGODB_URI')
    nombre = variable(raiz, 'AGROKODIT_MONGODB_DATABASE')
    if not uri or not nombre:
        raise ImproperlyConfigured('Configura AGROKODIT_MONGODB_URI y AGROKODIT_MONGODB_DATABASE en el servidor o en .env.')
    if not uri.startswith(('mongodb+srv://', 'mongodb://')):
        raise ImproperlyConfigured('La conexión de Atlas debe usar mongodb+srv:// o mongodb://.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,63}', nombre):
        raise ImproperlyConfigured('Usa un nombre de base de datos de 1 a 63 letras, números, guiones o guiones bajos.')
    return uri, nombre


@lru_cache(maxsize=1)
def cliente(uri):
    try:
        from pymongo import MongoClient
    except ImportError:
        raise ImproperlyConfigured('Instala el controlador oficial con pip install -r requirements-atlas.txt.') from None
    return MongoClient(
        uri, appname='AgroKODIT API', connect=False,
        serverSelectionTimeoutMS=5000, connectTimeoutMS=5000, timeoutMS=10000,
        tls=True, tlsAllowInvalidCertificates=False, tlsAllowInvalidHostnames=False,
    )


def base_de_datos():
    if getattr(settings, 'ATLAS_DESHABILITADO', False):
        raise ImproperlyConfigured('Atlas está deshabilitado en el entorno aislado de cuentas de prueba.')
    uri, nombre = configuracion()
    return cliente(uri).get_database(nombre)
