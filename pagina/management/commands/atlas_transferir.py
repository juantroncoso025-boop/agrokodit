"""Copiar una base local a un Atlas vacío; nunca sobrescribir datos existentes."""
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from pagina.transferencia_atlas import convertir_fixture, documentos_fixture, verificar_fixture


class Command(BaseCommand):
    help = 'Previsualiza o transfiere SQLite a un Atlas vacío, con respaldo y verificación.'
    requires_migrations_checks = False

    def add_arguments(self, parser):
        parser.add_argument('--origen', type=Path, default=settings.BASE_DIR / 'db.sqlite3')
        parser.add_argument('--aplicar', action='store_true', help='Crear esquema y copiar los datos.')
        parser.add_argument('--verificar', action='store_true', help='Comparar Atlas con el origen sin modificar Atlas.')

    def handle(self, *args, **opciones):
        if not settings.MONGODB_ACTIVO:
            raise CommandError('Ejecuta con --settings=config.settings_atlas.')
        if opciones['aplicar'] and opciones['verificar']:
            raise CommandError('Elige --aplicar o --verificar.')
        try:
            self.transferir(opciones)
        except CommandError:
            raise
        except Exception as error:
            # Ni las excepciones del driver ni las de deserialización son públicas.
            raise CommandError(f'La transferencia no se completó ({type(error).__name__}). '
                               'Conserva SQLite y el respaldo; no actives Atlas sin verificar.') from None

    def transferir(self, opciones):
        origen = opciones['origen'].resolve()
        if not origen.is_file():
            raise CommandError('No se encuentra la base SQLite de origen.')
        base = connection.database
        colecciones = base.list_collection_names()
        if not opciones['verificar']:
            ocupadas = [nombre for nombre in colecciones if nombre != 'django_migrations'
                        if base[nombre].count_documents({}, limit=1)]
            if ocupadas:
                raise CommandError('Atlas ya contiene datos. No se sobrescribió nada. '
                                   'Para comprobar una transferencia anterior usa --verificar y su respaldo.')

        with TemporaryDirectory(prefix='agrokodit_transferencia_') as temporal:
            if opciones['aplicar']:
                carpeta = settings.BASE_DIR / 'backups'
                carpeta.mkdir(exist_ok=True)
                marca = timezone.now().strftime('%Y%m%d_%H%M%S_%f')
                respaldo = carpeta / f'db_antes_atlas_{marca}.sqlite3'
            else:
                respaldo = Path(temporal) / 'origen.sqlite3'
            with closing(sqlite3.connect(origen.as_uri() + '?mode=ro', uri=True)) as local:
                with closing(sqlite3.connect(respaldo)) as copia:
                    local.backup(copia)
                    if copia.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise CommandError('La base SQLite no superó la comprobación de integridad.')
                    if copia.execute('PRAGMA foreign_key_check').fetchone() is not None:
                        raise CommandError('SQLite contiene relaciones inválidas; corrígelas antes de transferir.')

            fixture = Path(temporal) / 'datos.json'
            entorno = dict(os.environ, PYTHONUTF8='1', AGROKODIT_DATABASE_ENGINE='sqlite',
                           AGROKODIT_SQLITE_PATH=str(respaldo))
            exportacion = subprocess.run([
                sys.executable, str(settings.BASE_DIR / 'manage.py'), 'dumpdata',
                'contenttypes', 'auth', 'pagina', 'admin', '--all',
                '--settings=config.settings_sqlite', '--output', str(fixture),
            ], env=entorno, cwd=settings.BASE_DIR, capture_output=True)
            if exportacion.returncode:
                raise CommandError('No se pudo exportar el respaldo de SQLite. No se copiaron registros.')
            registros = convertir_fixture(json.loads(fixture.read_text(encoding='utf-8')))
            for modelo, cantidad in sorted(Counter(r['model'] for r in registros).items()):
                self.stdout.write(f'{modelo}: {cantidad}')
            if opciones['verificar']:
                verificar_fixture(registros)
                self.stdout.write(self.style.SUCCESS('Atlas coincide con el origen: datos, cuentas y relaciones verificados.'))
                return
            if not opciones['aplicar']:
                self.stdout.write('Previsualización: no se modificó Atlas. Usa --aplicar para transferir.')
                return

            self.stdout.write(f'Respaldo: {respaldo}')
            # Conservar la colección de la antigua copia, sin mezclar su formato
            # con los documentos del ORM que pasarán a ser la base principal.
            existentes = base.list_collection_names()
            if 'pagina_asistencia' in existentes and 'asistencias' in existentes:
                if base['asistencias'].count_documents({}, limit=1):
                    raise CommandError('La copia anterior de asistencias tiene datos; hay que conciliarlos antes de continuar.')
                base['asistencias'].rename('asistencias_antes_unificacion_' + timezone.now().strftime('%Y%m%d_%H%M%S_%f'))
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
            documentos = documentos_fixture(registros, connection)
            # Crear la colección de control antes de iniciar la transacción.
            control = '_agrokodit_transferencias'
            if control not in base.list_collection_names():
                base.create_collection(control)
            from django_mongodb_backend import transaction
            with transaction.atomic():
                for nombre, lote in documentos.items():
                    if base[nombre].count_documents({}, limit=1, session=connection.session):
                        raise CommandError('Aparecieron datos en Atlas durante la preparación; se canceló la copia.')
                    base[nombre].insert_many(lote, session=connection.session)
                verificar_fixture(registros)
                base[control].insert_one({
                    'respaldo': str(respaldo), 'sha256': hashlib.sha256(respaldo.read_bytes()).hexdigest(),
                    'fecha': timezone.now(), 'registros': len(registros), 'verificada': True,
                }, session=connection.session)
            verificar_fixture(registros)
            self.stdout.write(self.style.SUCCESS('Transferencia confirmada y verificada. SQLite se conserva intacto.'))
            self.stdout.write('Las sesiones anteriores no se copiaron: vuelve a iniciar sesión con tu cuenta habitual.')
