from django.core.management.base import BaseCommand, CommandError
from pagina.asistencias_atlas import sincronizar_pendientes


class Command(BaseCommand):
    help = 'Reintenta las asistencias pendientes de guardar en Atlas sin duplicarlas.'

    def handle(self, *args, **options):
        confirmados, fallidos = sincronizar_pendientes()
        self.stdout.write(f'Confirmadas en Atlas: {confirmados}. Pendientes: {fallidos}.')
        if fallidos:
            raise CommandError('Hay asistencias pendientes. Se conservaron en la base local para reintentar.')
