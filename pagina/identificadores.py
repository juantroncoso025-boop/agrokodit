"""Identificadores públicos estables al transferir los enteros de SQLite."""
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.http import JsonResponse as RespuestaJSON


def publico(valor):
    if valor.__class__.__name__ == 'ObjectId' and valor.__class__.__module__.startswith('bson'):
        numero = int(str(valor), 16)
        return numero if numero < 2 ** 63 else str(valor)
    return valor


def de_base(valor):
    if not getattr(settings, 'MONGODB_ACTIVO', False) or valor in (None, ''):
        return valor
    from bson import ObjectId
    from bson.errors import InvalidId
    if isinstance(valor, int) or (isinstance(valor, str) and valor.isdigit() and len(valor) < 24):
        numero = int(valor)
        if not 0 < numero < 2 ** 63:
            raise ValueError('Identificador no válido.')
        return ObjectId(f'{numero:024x}')
    try:
        return ObjectId(valor)
    except InvalidId:
        raise ValueError('Identificador no válido.') from None


class Encoder(DjangoJSONEncoder):
    def default(self, objeto):
        resultado = publico(objeto)
        return super().default(objeto) if resultado is objeto else resultado


class JsonResponse(RespuestaJSON):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('encoder', Encoder)
        super().__init__(*args, **kwargs)


class ConvertidorRegistro:
    regex = r'(?:[0-9]+|[0-9a-f]{24})'

    def to_python(self, valor):
        try:
            return de_base(valor)
        except (ValueError, TypeError):
            raise ValueError from None

    def to_url(self, valor):
        return str(publico(valor))
