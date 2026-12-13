from django.db import migrations


def eliminar_roles_heredados(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    alias = schema_editor.connection.alias
    Group.objects.using(alias).filter(name__in=('Docente', 'Estudiante')).delete()


class Migration(migrations.Migration):
    dependencies = [('pagina', '0016_integracion_recepciones_finanzas')]

    operations = [
        migrations.RunPython(eliminar_roles_heredados, migrations.RunPython.noop),
    ]
