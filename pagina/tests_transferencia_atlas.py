from copy import deepcopy
from datetime import date
from unittest.mock import patch

from bson import ObjectId
from django.test import SimpleTestCase, override_settings

from .identificadores import de_base, publico
from .models import Asistencia
from .offline import serializar
from .transferencia_atlas import clave_atlas, convertir_fixture, huella_fixture


class TransferenciaAtlasTests(SimpleTestCase):
    def test_claves_conservan_identificadores_publicos_sin_colisiones(self):
        for numero in (1, 19, 123456789, 2 ** 63 - 1):
            convertido = ObjectId(clave_atlas(numero))
            self.assertEqual(publico(convertido), numero)
            with override_settings(MONGODB_ACTIVO=True):
                self.assertEqual(de_base(numero), convertido)
                self.assertEqual(de_base(str(numero)), convertido)
        for valor in (0, -1, 2 ** 63, True):
            with self.assertRaises(ValueError):
                clave_atlas(valor)

    @override_settings(MONGODB_ACTIVO=True)
    def test_id_invalido_se_rechaza_como_error_de_validacion(self):
        with self.assertRaises(ValueError):
            de_base('no-es-un-id')
        self.assertEqual(str(de_base('abcdefabcdefabcdefabcdef')), 'abcdefabcdefabcdefabcdef')

    def test_conversion_conserva_relaciones_permisos_uuid_y_datos_originales(self):
        uuid = '004dc63f-20f7-45b1-8370-dfb7e875c7e4'
        registros = [
            {'model': 'auth.user', 'pk': 4, 'fields': {'groups': [2], 'user_permissions': [8], 'password': 'hash_original'}},
            {'model': 'pagina.trabajador', 'pk': 9, 'fields': {'usuario': 4, 'supervisor': None, 'rut': '6-K'}},
            {'model': 'pagina.asistencia', 'pk': 10, 'fields': {'trabajador': 9, 'registrada_por': 4}},
            {'model': 'pagina.operacionoffline', 'pk': uuid, 'fields': {'usuario': 4, 'resultado': {'registro': {'id': 9}}}},
        ]
        original = deepcopy(registros)
        convertidos = convertir_fixture(registros)
        self.assertEqual(registros, original)
        self.assertEqual(convertidos[0]['fields']['groups'], [clave_atlas(2)])
        self.assertEqual(convertidos[0]['fields']['password'], 'hash_original')
        self.assertEqual(convertidos[1]['fields']['usuario'], clave_atlas(4))
        self.assertIsNone(convertidos[1]['fields']['supervisor'])
        self.assertEqual(convertidos[2]['fields']['trabajador'], clave_atlas(9))
        self.assertEqual(convertidos[3]['pk'], uuid)
        self.assertEqual(convertidos[3]['fields']['resultado']['registro']['id'], 9)

    def test_huella_no_depende_del_orden_pero_detecta_cambios_de_permisos(self):
        datos = [{'model': 'auth.user', 'pk': '1', 'fields': {'groups': ['2', '3'], 'user_permissions': []}}]
        otros = deepcopy(datos)
        otros[0]['fields']['groups'].reverse()
        self.assertEqual(huella_fixture(datos), huella_fixture(otros))
        otros[0]['fields']['groups'].pop()
        self.assertNotEqual(huella_fixture(datos), huella_fixture(otros))

    def test_api_conserva_la_misma_clave_publica_en_las_relaciones(self):
        asistencia = Asistencia(id=ObjectId(clave_atlas(5)), trabajador_id=ObjectId(clave_atlas(9)),
                                registrada_por_id=ObjectId(clave_atlas(4)), fecha=date(2026, 11, 16))
        with patch('pagina.offline.valores', return_value=[]):
            datos = serializar(asistencia, 'asistencias')
        self.assertEqual(datos['id'], 5)
        self.assertEqual(datos['datos']['trabajador'], 9)
