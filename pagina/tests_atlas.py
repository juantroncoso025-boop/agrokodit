import os
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from config.atlas import base_de_datos, cliente, configuracion


class ConfiguracionAtlasTests(SimpleTestCase):
    def test_exige_configuracion_explicita_sin_cambiar_sqlite(self):
        with TemporaryDirectory() as temporal, override_settings(BASE_DIR=Path(temporal)), patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ImproperlyConfigured):
                configuracion()

    def test_env_local_admite_igual_y_comillas_sin_interpretar_codigo(self):
        with TemporaryDirectory() as temporal, override_settings(BASE_DIR=Path(temporal)), patch.dict(os.environ, {}, clear=True):
            ruta = Path(temporal) / '.env'
            uri = 'mongodb+srv://usuario:clave%23%3D@cluster.example/?retryWrites=true&w=majority'
            ruta.write_text(f'# Archivo privado\nAGROKODIT_MONGODB_URI="{uri}"\nAGROKODIT_MONGODB_DATABASE=agrokodit\nOTRA_CLAVE=$(no_ejecutar)\n', encoding='utf-8')
            self.assertEqual(configuracion(), (uri, 'agrokodit'))
            self.assertNotIn('OTRA_CLAVE', os.environ)
            with patch.dict(os.environ, {'AGROKODIT_MONGODB_DATABASE': 'otra_base'}):
                self.assertEqual(configuracion(), (uri, 'otra_base'))

    def test_rechaza_uri_y_base_invalidas_sin_exponer_secretos(self):
        for uri, nombre in (('https://clave_privada@cluster.example', 'agrokodit'), ('mongodb://usuario:clave_privada@cluster.example', '../otra')):
            with TemporaryDirectory() as temporal, override_settings(BASE_DIR=Path(temporal)), patch.dict(os.environ, {'AGROKODIT_MONGODB_URI': uri, 'AGROKODIT_MONGODB_DATABASE': nombre}, clear=True):
                with self.assertRaises(ImproperlyConfigured) as contexto:
                    configuracion()
                self.assertNotIn('clave_privada', str(contexto.exception))

    def test_cliente_tls_se_reutiliza_y_no_conecta_al_importar(self):
        cliente.cache_clear()
        try:
            with patch('pymongo.MongoClient') as fabrica:
                uri = 'mongodb://usuario:clave@localhost'
                self.assertIs(cliente(uri), cliente(uri))
                fabrica.assert_called_once()
                opciones = fabrica.call_args.kwargs
                self.assertTrue(opciones['tls'])
                self.assertNotIn('tlsInsecure', opciones)
                self.assertFalse(opciones['tlsAllowInvalidCertificates'])
                self.assertFalse(opciones['tlsAllowInvalidHostnames'])
                self.assertFalse(opciones['connect'])
        finally:
            cliente.cache_clear()

    def test_cliente_real_acepta_las_opciones_tls_sin_conectar(self):
        cliente.cache_clear()
        instancia = None
        try:
            instancia = cliente('mongodb://127.0.0.1:27017/')
        finally:
            if instancia is not None:
                instancia.close()
            cliente.cache_clear()

    def test_comando_de_comprobacion_solo_lee_y_oculta_error_del_driver(self):
        base = Mock()
        salida = StringIO()
        with patch('pagina.management.commands.atlas_comprobar.base_de_datos', return_value=base):
            call_command('atlas_comprobar', stdout=salida)
        base.command.assert_called_once_with('ping')
        base.list_collection_names.assert_called_once_with()
        self.assertEqual([llamada[0] for llamada in base.mock_calls], ['command', 'list_collection_names'])
        with patch('pagina.management.commands.atlas_comprobar.base_de_datos', side_effect=RuntimeError('mongodb://usuario:clave_privada@servidor')):
            with self.assertRaises(CommandError) as contexto:
                call_command('atlas_comprobar', stdout=salida)
        self.assertNotIn('clave_privada', str(contexto.exception))
