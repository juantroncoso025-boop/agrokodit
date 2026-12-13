"""Utilidades para consultar fechas locales sin truncarlas en la base de datos."""
from datetime import datetime, time, timedelta

from django.utils import timezone


def limites_dia_local(fecha):
    """Devuelve el intervalo consciente del día en la zona horaria activa."""
    inicio = timezone.make_aware(datetime.combine(fecha, time.min), timezone.get_current_timezone())
    return inicio, inicio + timedelta(days=1)


def filtrar_datetime_por_fechas(registros, campo, desde=None, hasta=None):
    """Filtra un DateTimeField por fechas locales, sin truncarlo en la consulta."""
    filtros = {}
    if desde:
        filtros[f'{campo}__gte'] = limites_dia_local(desde)[0]
    if hasta:
        filtros[f'{campo}__lt'] = limites_dia_local(hasta)[1]
    return registros.filter(**filtros)
