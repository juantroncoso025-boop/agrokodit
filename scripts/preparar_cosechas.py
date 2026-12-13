"""Aplica migraciones aditivas con respaldo y comprueba los datos anteriores."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import sys

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def ejecutar():
    import django
    django.setup()
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connection

    destino = RAIZ / 'backups'
    destino.mkdir(exist_ok=True)
    marca = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
    anteriores = {}
    if connection.vendor == 'mongodb':
        from bson import json_util
        from pagina.models import Cosecha, Planilla
        for modelo in (Cosecha, Planilla):
            nombre = modelo._meta.db_table
            anteriores[nombre] = list(connection.get_collection(nombre).find({}))
        ruta = destino / f'antes_cosechas_qr_{marca}.json'
        ruta.write_text(json_util.dumps({'base': connection.settings_dict['NAME'], 'colecciones': anteriores}), encoding='utf-8')
    elif connection.vendor == 'sqlite':
        ruta = destino / f'antes_cosechas_qr_{marca}.sqlite3'
        with sqlite3.connect(settings.DATABASES['default']['NAME']) as origen, sqlite3.connect(ruta) as respaldo:
            origen.backup(respaldo)
    else:
        raise RuntimeError('Motor no contemplado; no se aplicaron cambios.')
    print('Respaldo creado:', ruta.name, flush=True)
    call_command('migrate', interactive=False)
    for nombre, documentos in anteriores.items():
        coleccion = connection.get_collection(nombre)
        for documento in documentos:
            actual = coleccion.find_one({'_id': documento['_id']})
            if actual is None or any(actual.get(campo) != valor for campo, valor in documento.items()):
                raise RuntimeError('Un valor anterior cambió; revisar el respaldo antes de continuar.')
    print('Migraciones aplicadas; registros y valores anteriores conservados.', flush=True)


if __name__ == '__main__':
    ejecutar()
