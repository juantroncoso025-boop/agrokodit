"""Nombres de trabajadores y compatibilidad con dispositivos ya preparados."""
from django.core.exceptions import ValidationError
from django.db.models import Q


CAMPOS_NOMBRE = ('primer_nombre', 'segundo_nombre', 'primer_apellido', 'segundo_apellido')


def adaptar_nombres_anteriores(datos):
    resultado = datos.copy()
    for antiguo, primero, segundo in (
        ('nombres', 'primer_nombre', 'segundo_nombre'),
        ('apellidos', 'primer_apellido', 'segundo_apellido'),
    ):
        if antiguo in resultado:
            if primero in resultado or segundo in resultado:
                raise ValidationError('Envía los nombres separados o el formato anterior, sin mezclarlos.')
            resultado[primero] = resultado.pop(antiguo)
            resultado[segundo] = ''
    return resultado


def buscar_trabajadores(queryset, consulta):
    # Cada palabra puede aparecer en cualquiera de los cuatro campos.
    for palabra in consulta.split():
        condicion = Q(rut__icontains=palabra)
        for campo in CAMPOS_NOMBRE:
            condicion |= Q(**{f'{campo}__icontains': palabra})
        queryset = queryset.filter(condicion)
    return queryset
