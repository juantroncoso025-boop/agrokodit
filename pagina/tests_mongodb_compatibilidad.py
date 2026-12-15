"""Regresiones locales para consultas que deben funcionar con SQLite y MongoDB."""
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from .administrador_produccion import _suma_mongodb_compatible


@override_settings(DEBUG=True, ATLAS_DESHABILITADO=True, MONGODB_ACTIVO=False)
class AgregacionesMongoCompatibilidadTests(TestCase):
    def test_suma_vacia_devuelve_el_valor_neutro(self):
        self.assertEqual(_suma_mongodb_compatible(User.objects.none(), 'id', 0), 0)

    def test_suma_con_datos_preserva_el_valor(self):
        User.objects.create_user('compat-1')
        User.objects.create_user('compat-2')
        self.assertEqual(_suma_mongodb_compatible(User.objects.all(), 'id', 0), 3)

    def test_suma_decimal_preserva_precision_en_sqlite(self):
        usuario = User.objects.create_user('compat-decimal')
        self.assertEqual(_suma_mongodb_compatible(User.objects.filter(pk=usuario.pk), 'id', Decimal('0.00')), usuario.pk)
