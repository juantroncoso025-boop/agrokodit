from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.conf import settings
import logging
import json

from pagina.cuentas_prueba import (CUENTAS_SEIS, actualizar_datos_prueba, crear_cuentas,
                                   eliminar_cuentas, exigir_entorno_aislado, verificar_cuentas)


class Command(BaseCommand):
    help = 'Crea, verifica o elimina exclusivamente las cuentas ficticias del entorno aislado.'

    def add_arguments(self, parser):
        parser.add_argument('accion', choices=('crear', 'verificar', 'crear_seis', 'verificar_seis', 'probar', 'eliminar', 'actualizar_datos'))

    def handle(self, *args, **options):
        exigir_entorno_aislado()
        if options['accion'] == 'probar':
            from pagina.pruebas_funcionales import probar_funciones
            logger = logging.getLogger('django.request')
            nivel = logger.level
            logger.setLevel(logging.CRITICAL)
            try:
                informe = probar_funciones()
            finally:
                logger.setLevel(nivel)
            ruta = settings.BASE_DIR / 'pruebas' / 'informe_roles_local.json'
            ruta.parent.mkdir(exist_ok=True)
            ruta.write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding='utf-8')
            for fila in informe['roles']:
                self.stdout.write(f"{fila['rol']}: login={fila['inicio_sesion']}, panel={fila['panel']}, permisos={fila['permisos']}, funciones={fila['funciones']}, salida={fila['cierre_sesion']}. {fila['detalle']}")
            self.stdout.write('Informe: ' + str(ruta))
            if not informe['correcto']:
                raise CommandError('Hay funciones fallidas o sin ejecutar. Consulta el informe.')
            self.stdout.write(self.style.SUCCESS('Los diez perfiles completaron sus funciones. Todas las escrituras funcionales se revirtieron.'))
            return
        cuentas = CUENTAS_SEIS if options['accion'] in ('crear_seis', 'verificar_seis') else None
        if options['accion'] == 'eliminar':
            cantidad = eliminar_cuentas()
            self.stdout.write(self.style.SUCCESS(f'Cuentas de prueba eliminadas: {cantidad}. Datos ajenos conservados.'))
            return
        if options['accion'] in ('crear', 'crear_seis'):
            cantidad = crear_cuentas(cuentas) if cuentas else crear_cuentas()
            self.stdout.write(f'Cuentas nuevas: {cantidad}. No se sobrescribieron cuentas existentes.')
        if options['accion'] == 'actualizar_datos':
            cantidad = actualizar_datos_prueba()
            self.stdout.write(f'Nombres, correos y teléfonos actualizados en {cantidad} cuentas y sus fichas de prueba.')
        logger = logging.getLogger('django.request')
        nivel = logger.level
        logger.setLevel(logging.ERROR)
        try:
            comprobadas = verificar_cuentas(cuentas) if cuentas else verificar_cuentas()
        finally:
            logger.setLevel(nivel)
        for rut, cargo, acceso in comprobadas:
            self.stdout.write(f'{rut}: {cargo} | Acceso: {acceso}. Inicio de sesión, panel y permisos: OK.')
        cantidad_cuentas = 6 if cuentas is CUENTAS_SEIS else 10
        self.stdout.write(self.style.SUCCESS(f'Las {cantidad_cuentas} cuentas funcionan en la base aislada. Atlas está deshabilitado en este entorno.'))
