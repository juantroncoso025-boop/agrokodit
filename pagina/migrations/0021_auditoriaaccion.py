from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [('pagina', '0020_huerto_planillera_planilla')]

    operations = [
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
    ]
