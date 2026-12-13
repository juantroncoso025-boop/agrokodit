from decimal import Decimal


def pesos(valor):
    if valor is None:
        return 'Sin tarifa'
    texto = format(Decimal(valor), ',.2f').translate(str.maketrans(',.', '.,'))
    return '$ ' + texto.removesuffix(',00')
