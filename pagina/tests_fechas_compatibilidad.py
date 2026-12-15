"""Regresiones de filtros temporales para SQLite y la forma de consulta MongoDB.

La clase SQLite ejecuta una consulta real contra la base de pruebas. La clase
de forma de consulta es deliberadamente simulada: no afirma conectividad ni
escrituras contra MongoDB Atlas.
"""
from datetime import date
from unittest import TestCase
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase as DjangoTestCase, override_settings
from django.utils import timezone

from .fechas import filtrar_datetime_por_fechas, limites_dia_local
from .models import AuditoriaAccion


class _QuerySetSimulado:
    def __init__(self):
        self.filtros = None

    def filter(self, **filtros):
        self.filtros = filtros
        return self


class FormaConsultaMongoDBTest(TestCase):
    """Prueba simulada: verifica que no se genere el lookup ``__date``."""

    def test_usa_intervalo_inclusivo_exclusivo_sin_truncacion(self):
        consulta = _QuerySetSimulado()
        resultado = filtrar_datetime_por_fechas(consulta, 'fecha', date(2026, 1, 1), date(2026, 1, 1))

        self.assertIs(resultado, consulta)
        self.assertEqual(set(consulta.filtros), {'fecha__gte', 'fecha__lt'})
        self.assertTrue(all('__date' not in clave for clave in consulta.filtros))

    def test_limites_respetan_cambio_dst_de_santiago(self):
        with timezone.override(ZoneInfo('America/Santiago')):
            inicio, fin = limites_dia_local(date(2026, 4, 4))
        self.assertEqual(inicio.tzinfo.key, 'America/Santiago')
        self.assertEqual((fin - inicio).total_seconds(), 24 * 60 * 60)


@override_settings(USE_TZ=True, TIME_ZONE='America/Santiago')
class FiltroFechaSQLiteTest(DjangoTestCase):
    """Prueba real con SQLite aislado; no usa Atlas ni MongoDB."""

    def test_filtra_datetimefield_con_intervalo_local(self):
        usuario = get_user_model().objects.create_user(username='fecha-regresion')
        with timezone.override(ZoneInfo('America/Santiago')):
            inicio, fin = limites_dia_local(date(2026, 1, 15))
            AuditoriaAccion.objects.create(
                usuario=usuario,
                rol='administrador',
                accion='prueba',
                modulo='regresion',
                valores_anteriores={},
                valores_nuevos={},
                fecha=inicio,
            )
            encontrada = filtrar_datetime_por_fechas(
                AuditoriaAccion.objects.all(), 'fecha', date(2026, 1, 15), date(2026, 1, 15),
            ).count()
        self.assertEqual(encontrada, 1)
