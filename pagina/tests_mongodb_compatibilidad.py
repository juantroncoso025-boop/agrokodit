"""Regresiones locales para consultas que deben funcionar con SQLite y MongoDB."""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from .administrador_produccion import _suma_mongodb_compatible


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False)
class AgregacionesMongoCompatibilidadTests(TestCase):
    def test_no_depende_del_alias_ausente_que_provocaba_keyerror(self):
        usuario = User.objects.create_user('compat-keyerror')
        queryset = User.objects.filter(pk=usuario.pk)
        # Reproduce el resultado defectuoso de MongoDB: aggregate() devuelve
        # un diccionario sin el alias y el acceso directo lanza KeyError.
        with patch.object(queryset, 'aggregate', return_value={}):
            with self.assertRaises(KeyError):
                queryset.aggregate(valor=None)['valor']
            self.assertEqual(_suma_mongodb_compatible(queryset, 'id', 0), usuario.pk)

    def test_suma_vacia_devuelve_el_valor_neutro(self):
        self.assertEqual(_suma_mongodb_compatible(User.objects.none(), 'id', 0), 0)

    def test_suma_con_datos_preserva_el_valor(self):
        User.objects.create_user('compat-1')
        User.objects.create_user('compat-2')
        self.assertEqual(_suma_mongodb_compatible(User.objects.all(), 'id', 0), 3)

    def test_suma_decimal_preserva_precision_en_sqlite(self):
        usuario = User.objects.create_user('compat-decimal')
        self.assertEqual(_suma_mongodb_compatible(User.objects.filter(pk=usuario.pk), 'id', Decimal('0.00')), usuario.pk)

    def test_suma_ignora_nulos_sin_ocultar_datos_numericos(self):
        usuario = User.objects.create_user('compat-null')
        queryset = User.objects.filter(pk=usuario.pk)
        with patch.object(queryset, 'values_list', return_value=[None, 2, 0]):
            self.assertEqual(_suma_mongodb_compatible(queryset, 'id', 0), 2)
