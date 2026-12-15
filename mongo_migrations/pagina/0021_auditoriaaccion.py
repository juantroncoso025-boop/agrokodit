from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def ensure_auditoriaaccion_collection(apps, schema_editor):
    """Create or complete the physical collection after state is available."""
    model = apps.get_model('pagina', 'AuditoriaAccion')
    database = schema_editor.get_database()
    collection_name = model._meta.db_table
    if collection_name not in database.list_collection_names():
        schema_editor.create_model(model)
        return

    collection = schema_editor.get_collection(collection_name)
    existing_keys = {
        tuple(index.get('key', []))
        for index in collection.index_information().values()
    }
    usuario = model._meta.get_field('usuario')
    usuario_key = ((usuario.column, 1),)
    if schema_editor._field_should_be_indexed(model, usuario) and usuario_key not in existing_keys:
        schema_editor._add_field_index(model, usuario)


class Migration(migrations.Migration):
    dependencies = [('pagina', '0020_huerto_planillera_planilla')]
    # El estado historico debe declarar el modelo aunque la coleccion ya exista.
    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.CreateModel(
                    name='AuditoriaAccion',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('rol', models.CharField(max_length=80)),
                        ('trabajador_nombre', models.CharField(blank=True, default='', max_length=240)),
                        ('rut', models.CharField(blank=True, default='', max_length=20)),
                        ('accion', models.CharField(max_length=80)),
                        ('modulo', models.CharField(max_length=80)),
                        ('registro_id', models.CharField(blank=True, default='', max_length=80)),
                        ('huerto', models.CharField(blank=True, default='', max_length=120)),
                        ('cuadrilla', models.CharField(blank=True, default='', max_length=240)),
                        ('valores_anteriores', models.JSONField(default=dict)),
                        ('valores_nuevos', models.JSONField(default=dict)),
                        ('fecha', models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                        ('usuario', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                    ],
                    options={
                        'ordering': ('-fecha', '-pk'),
                        'default_permissions': (),
                        'permissions': [('view_auditoriaaccion', 'Consultar auditoria de acciones')],
                    },
                ),
            ],
        ),
        migrations.RunPython(ensure_auditoriaaccion_collection, migrations.RunPython.noop),
    ]
