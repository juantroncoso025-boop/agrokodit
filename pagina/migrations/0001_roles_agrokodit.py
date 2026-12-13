from django.db import migrations


def crear_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Permission = apps.get_model('auth', 'Permission')
    ContentType = apps.get_model('contenttypes', 'ContentType')
    alias = schema_editor.connection.alias
    administrador, _ = Group.objects.using(alias).get_or_create(name='Administrador')
    for nombre in ('Jefe de cuadrilla', 'Trabajador'):
        Group.objects.using(alias).get_or_create(name=nombre)
    # post_migrate aún no generó los permisos al instalar en una BD nueva.
    for modelo, nombre in (('user', 'usuario'), ('group', 'grupo')):
        tipo, _ = ContentType.objects.using(alias).get_or_create(app_label='auth', model=modelo)
        for accion in ('add', 'change', 'delete', 'view'):
            permiso, _ = Permission.objects.using(alias).get_or_create(
                content_type=tipo, codename=f'{accion}_{modelo}',
                defaults={'name': f'Can {accion} {nombre}'},
            )
            administrador.permissions.add(permiso)


class Migration(migrations.Migration):
    initial = True
    dependencies = [('auth', '0012_alter_user_first_name_max_length')]
    operations = [migrations.RunPython(crear_roles, migrations.RunPython.noop)]
