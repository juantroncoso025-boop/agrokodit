from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from pagina.unificacion import combinar_fixtures


class Command(BaseCommand):
    help = 'Prepara una copia unificada local, conservando intactas las dos bases originales.'

    def handle(self, *args, **options):
        carpeta = settings.BASE_DIR / 'backups'
        carpeta.mkdir(exist_ok=True)
        marca = timezone.localtime().strftime('%Y%m%d_%H%M%S_%f')
        copias = []
        for nombre, origen in (('oficial', settings.BASE_DIR / 'db.sqlite3'),
                                ('pruebas', settings.BASE_DIR / 'pruebas' / 'cuentas_prueba.sqlite3')):
            destino = carpeta / f'{nombre}_antes_unificar_{marca}.sqlite3'
            if not origen.is_file():
                raise CommandError('No se encuentra una base de origen.')
            with closing(sqlite3.connect(origen.resolve().as_uri() + '?mode=ro', uri=True)) as base:
                with closing(sqlite3.connect(destino)) as copia:
                    base.backup(copia)
                    if copia.execute('PRAGMA quick_check').fetchone()[0] != 'ok' or copia.execute('PRAGMA foreign_key_check').fetchone():
                        raise CommandError('Una base no superó la comprobación de integridad.')
            copias.append(destino)
        unificada = carpeta / f'oficial_unificada_{marca}.sqlite3'
        with closing(sqlite3.connect(copias[0])) as origen:
            with closing(sqlite3.connect(unificada)) as destino:
                origen.backup(destino)

        def ejecutar(argumentos, base):
            entorno = dict(os.environ, PYTHONUTF8='1', AGROKODIT_DATABASE_ENGINE='sqlite', AGROKODIT_SQLITE_PATH=str(base))
            proceso = subprocess.run([sys.executable, str(settings.BASE_DIR / 'manage.py'), *argumentos,
                                       '--settings=config.settings_sqlite'], env=entorno, cwd=settings.BASE_DIR, capture_output=True)
            if proceso.returncode:
                raise CommandError('No se pudo preparar la copia unificada. Las bases de origen se conservaron.')

        with TemporaryDirectory(prefix='agrokodit_union_') as temporal:
            archivos = []
            for indice, copia in enumerate(copias):
                archivo = Path(temporal) / f'origen_{indice}.json'
                ejecutar(['dumpdata', 'contenttypes', 'auth', 'pagina', 'admin', '--all', '--output', str(archivo)], copia)
                archivos.append(json.loads(archivo.read_text(encoding='utf-8')))
            datos = combinar_fixtures(*archivos)
            archivo = Path(temporal) / 'union.json'
            archivo.write_text(json.dumps(datos, ensure_ascii=False), encoding='utf-8')
            ejecutar(['loaddata', str(archivo)], unificada)
        self.stdout.write(f'Copia unificada preparada: {unificada}')
        self.stdout.write('Se conservaron las dos bases originales y sus respaldos. Todavía no se activó Atlas.')
