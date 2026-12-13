from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from config.atlas import base_de_datos


class Command(BaseCommand):
    help = 'Comprueba la conexión privada a Atlas sin copiar ni modificar registros.'

    def handle(self, *args, **options):
        try:
            base = base_de_datos()
            base.command('ping')
            base.list_collection_names()
        except ImproperlyConfigured as error:
            raise CommandError(str(error)) from None
        except Exception:
            # No imprimir excepciones del driver: pueden contener la URI.
            raise CommandError('No se pudo comprobar Atlas. Revisa el usuario, la contraseña, la dirección, el acceso de red y los permisos de lectura de la base indicada.') from None
        self.stdout.write(self.style.SUCCESS('Conexión a Atlas comprobada. No se modificaron datos.'))
        self.stdout.write('Esta comprobación no migra ni cambia la base de datos actual de Django.')
