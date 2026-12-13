import os
from pathlib import Path


def variable(raiz, nombre, defecto=''):
    if nombre in os.environ:
        return os.environ[nombre]
    archivo = Path(raiz) / '.env'
    resultado = defecto
    if archivo.is_file():
        for linea in archivo.read_text(encoding='utf-8-sig').splitlines():
            clave, separador, valor = linea.partition('=')
            if separador and clave.strip() == nombre:
                resultado = valor.strip()
                if len(resultado) >= 2 and resultado[0] in ('"', "'") and resultado[-1] == resultado[0]:
                    resultado = resultado[1:-1]
    return resultado
