#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    """Run administrative tasks."""
    # Usar las dependencias del proyecto incluso al escribir "python manage.py".
    # No instalar ni actualizar paquetes en el Python global del computador.
    raiz = Path(__file__).resolve().parent
    entorno = raiz / '.venv'
    ejecutable = entorno / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if ejecutable.is_file() and Path(sys.prefix).resolve() != entorno.resolve():
        try:
            resultado = subprocess.run([str(ejecutable), str(raiz / 'manage.py'), *sys.argv[1:]])
        except KeyboardInterrupt:
            raise SystemExit(130) from None
        raise SystemExit(resultado.returncode)
    configuracion = 'config.settings_sqlite' if len(sys.argv) > 1 and sys.argv[1] == 'test' else 'config.settings'
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', configuracion)
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
