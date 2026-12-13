import uuid
from django.db.models import F


def completar_identificadores(apps, schema_editor):
    alias = schema_editor.connection.alias
    for etiqueta, campo in (('Trabajador', 'qr_uuid'), ('Asistencia', 'atlas_id')):
        modelo = apps.get_model('pagina', etiqueta)
        for objeto in modelo.objects.using(alias).order_by('pk').iterator():
            if getattr(objeto, campo) is None:
                setattr(objeto, campo, uuid.uuid4())
                objeto.save(using=alias, update_fields=[campo])
    Asistencia = apps.get_model('pagina', 'Asistencia')
    Asistencia.objects.using(alias).filter(actualizada_por__isnull=True).update(actualizada_por=F('registrada_por'))
