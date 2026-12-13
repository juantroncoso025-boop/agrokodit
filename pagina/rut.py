import re

from django.core.exceptions import ValidationError


def normalizar_rut(valor):
    """Valida formato y modulo 11; devuelve el RUT sin puntos y con guion."""
    valor = str(valor).strip().upper()
    patron = r'(?:[0-9]{1,8}|[0-9]{1,2}(?:\.[0-9]{3}){1,2})-?[0-9K]'
    if not re.fullmatch(patron, valor):
        raise ValidationError('Ingresa un RUT válido sin puntos y con guion, por ejemplo 12345678-5.', code='rut_invalido')
    compacto = valor.replace('.', '').replace('-', '')
    numero, digito = compacto[:-1], compacto[-1]
    if int(numero) == 0:
        raise ValidationError('Ingresa un RUT válido.', code='rut_invalido')
    numero = str(int(numero))
    suma = sum(int(cifra) * (2 + indice % 6) for indice, cifra in enumerate(reversed(numero)))
    resultado = 11 - suma % 11
    esperado = '0' if resultado == 11 else 'K' if resultado == 10 else str(resultado)
    if digito != esperado:
        raise ValidationError('El dígito verificador del RUT no es correcto.', code='rut_invalido')
    return f'{numero}-{digito}'
