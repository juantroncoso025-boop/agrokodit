from django.db import migrations


def actualizar_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    alias = schema_editor.connection.alias
    for anterior, nuevo in (('Jefe de cuadrilla', 'Supervisor'), ('Trabajador', 'Cosechero')):
        grupo_anterior = Group.objects.using(alias).filter(name=anterior).first()
        grupo_nuevo, _ = Group.objects.using(alias).get_or_create(name=nuevo)
        if grupo_anterior:
            for usuario in grupo_anterior.user_set.using(alias).all():
                usuario.groups.add(grupo_nuevo)
            grupo_anterior.delete()
    for nombre in ('Administrador', 'Planillero', 'Recursos Humanos'):
        Group.objects.using(alias).get_or_create(name=nombre)


class Migration(migrations.Migration):
    dependencies = [('pagina', '0002_registros_agricolas')]
    operations = [migrations.RunPython(actualizar_roles, migrations.RunPython.noop)]
